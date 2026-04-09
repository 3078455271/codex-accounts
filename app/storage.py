from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

from app.models import AccountRecord, AppSettings, TokenBundle, utc_now_iso


class AppStorage:
    def __init__(self, db_path: Path, crypto) -> None:
        self.db_path = Path(db_path)
        self.crypto = crypto
        self._lock = threading.RLock()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def initialize(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS accounts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    label TEXT NOT NULL,
                    email TEXT NOT NULL UNIQUE,
                    plan_type TEXT NOT NULL,
                    auth_mode TEXT NOT NULL,
                    tokens_encrypted TEXT NOT NULL,
                    last_refresh TEXT,
                    source TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def _serialize_tokens(self, tokens: TokenBundle) -> str:
        payload = json.dumps(tokens.model_dump(), ensure_ascii=False)
        return self.crypto.encrypt_text(payload)

    def _deserialize_tokens(self, value: str) -> TokenBundle:
        payload = self.crypto.decrypt_text(value)
        data = json.loads(payload or "{}")
        return TokenBundle.model_validate(data)

    def _row_to_account(self, row: sqlite3.Row) -> AccountRecord:
        return AccountRecord(
            id=row["id"],
            label=row["label"],
            email=row["email"],
            plan_type=row["plan_type"],
            auth_mode=row["auth_mode"],
            tokens=self._deserialize_tokens(row["tokens_encrypted"]),
            last_refresh=row["last_refresh"],
            source=row["source"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            current=(row["id"] == self.get_current_account_id()),
        )

    def list_accounts(self) -> list[AccountRecord]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM accounts ORDER BY updated_at DESC, id DESC").fetchall()
            return [self._row_to_account(row) for row in rows]

    def get_account(self, account_id: int) -> AccountRecord | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
            return self._row_to_account(row) if row else None

    def get_account_by_email(self, email: str) -> AccountRecord | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM accounts WHERE lower(email) = lower(?)", (email,)).fetchone()
            return self._row_to_account(row) if row else None

    def upsert_account(self, account: AccountRecord, overwrite: bool = True) -> tuple[str, AccountRecord]:
        now = utc_now_iso()
        existing = self.get_account_by_email(account.email)
        with self._lock, self._connect() as conn:
            if existing:
                if not overwrite:
                    return "skipped", existing
                created_at = existing.created_at or now
                conn.execute(
                    """
                    UPDATE accounts
                    SET label = ?, plan_type = ?, auth_mode = ?, tokens_encrypted = ?, last_refresh = ?,
                        source = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        account.label,
                        account.plan_type,
                        account.auth_mode,
                        self._serialize_tokens(account.tokens),
                        account.last_refresh,
                        account.source,
                        now,
                        existing.id,
                    ),
                )
                conn.commit()
                row = conn.execute("SELECT * FROM accounts WHERE id = ?", (existing.id,)).fetchone()
                updated = self._row_to_account(row)
                updated.created_at = created_at
                return "updated", updated

            conn.execute(
                """
                INSERT INTO accounts (
                    label, email, plan_type, auth_mode, tokens_encrypted, last_refresh, source, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    account.label,
                    account.email,
                    account.plan_type,
                    account.auth_mode,
                    self._serialize_tokens(account.tokens),
                    account.last_refresh,
                    account.source,
                    now,
                    now,
                ),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM accounts WHERE id = last_insert_rowid()").fetchone()
            return "created", self._row_to_account(row)

    def update_account_tokens(
        self,
        account_id: int,
        tokens: TokenBundle,
        plan_type: str | None = None,
        last_refresh: str | None = None,
    ) -> AccountRecord:
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            if plan_type is None:
                row = conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
                if not row:
                    raise KeyError(f"account {account_id} not found")
                plan_type = row["plan_type"]
            conn.execute(
                """
                UPDATE accounts
                SET tokens_encrypted = ?, plan_type = ?, last_refresh = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    self._serialize_tokens(tokens),
                    plan_type,
                    last_refresh,
                    now,
                    account_id,
                ),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
            if not row:
                raise KeyError(f"account {account_id} not found")
            return self._row_to_account(row)

    def delete_account(self, account_id: int) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM accounts WHERE id = ?", (account_id,))
            if self.get_current_account_id() == account_id:
                conn.execute("DELETE FROM settings WHERE key = 'current_account_id'")
            conn.commit()

    def get_current_account_id(self) -> int | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = 'current_account_id'").fetchone()
            if not row:
                return None
            try:
                return int(row["value"])
            except (TypeError, ValueError):
                return None

    def set_current_account_id(self, account_id: int | None) -> None:
        with self._lock, self._connect() as conn:
            if account_id is None:
                conn.execute("DELETE FROM settings WHERE key = 'current_account_id'")
            else:
                conn.execute(
                    "INSERT INTO settings(key, value) VALUES('current_account_id', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (str(account_id),),
                )
            conn.commit()

    def get_settings(self) -> AppSettings | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = 'app_settings'").fetchone()
            if not row:
                return None
            return AppSettings.model_validate_json(row["value"])

    def save_settings(self, settings: AppSettings) -> AppSettings:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO settings(key, value) VALUES('app_settings', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (settings.model_dump_json(),),
            )
            conn.commit()
        return settings
