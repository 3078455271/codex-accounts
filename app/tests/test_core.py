from __future__ import annotations

import base64
import json
from pathlib import Path

from app.models import AccountRecord, AppSettings, TokenBundle
from app.services.account_importer import AccountImporter
from app.services.auth_sync import AuthSyncService
from app.services.codex_service import CodexService
from app.services.token_service import TokenService
from app.storage import AppStorage


class PlainCrypto:
    def encrypt_text(self, text: str) -> str:
        return "plain:" + base64.b64encode(text.encode("utf-8")).decode("ascii")

    def decrypt_text(self, value: str) -> str:
        if value.startswith("plain:"):
            return base64.b64decode(value[6:]).decode("utf-8")
        return value


def make_jwt(payload: dict) -> str:
    header = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').decode("ascii").rstrip("=")
    body = base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8")).decode("ascii").rstrip("=")
    return f"{header}.{body}.sig"


def make_tokens(email: str = "user@example.com", plan: str = "team", account_id: str = "acct_123") -> TokenBundle:
    token_service = TokenService()
    future = 4102444800
    access_token = make_jwt(
        {
            "exp": future,
            "client_id": token_service.DEFAULT_CLIENT_ID,
            "https://api.openai.com/auth": {
                "chatgpt_plan_type": plan,
                "chatgpt_account_id": account_id,
            },
            "https://api.openai.com/profile": {"email": email},
        }
    )
    id_token = make_jwt(
        {
            "exp": future,
            "aud": [token_service.DEFAULT_CLIENT_ID],
            "email": email,
            "https://api.openai.com/auth": {
                "chatgpt_plan_type": plan,
                "chatgpt_account_id": account_id,
            },
        }
    )
    return TokenBundle(
        access_token=access_token,
        id_token=id_token,
        refresh_token="rt_test",
        account_id=account_id,
    )


def create_storage(tmp_path: Path) -> AppStorage:
    storage = AppStorage(tmp_path / "accounts.sqlite3", PlainCrypto())
    storage.initialize()
    storage.save_settings(AppSettings())
    return storage


def test_importer_supports_manager_accounts_json(tmp_path: Path):
    storage = create_storage(tmp_path)
    importer = AccountImporter(storage, TokenService())

    payload = {
        "version": 1,
        "accounts": [
            {
                "label": "Primary",
                "email": "user@example.com",
                "planType": "team",
                "authJson": {
                    "auth_mode": "chatgpt",
                    "last_refresh": "2026-04-09T00:00:00Z",
                    "tokens": make_tokens().model_dump(),
                },
            }
        ],
    }

    result = importer.import_raw_json(json.dumps(payload), overwrite=True)
    accounts = storage.list_accounts()

    assert result.created == 1
    assert len(accounts) == 1
    assert accounts[0].email == "user@example.com"
    assert accounts[0].plan_type == "team"


def test_storage_keeps_tokens_encrypted(tmp_path: Path):
    storage = create_storage(tmp_path)
    account = AccountRecord(
        label="Primary",
        email="user@example.com",
        plan_type="team",
        auth_mode="chatgpt",
        tokens=make_tokens(),
        source="import",
    )
    storage.upsert_account(account)

    raw_db = (tmp_path / "accounts.sqlite3").read_bytes()
    assert b"user@example.com" in raw_db
    assert b"rt_test" not in raw_db
    assert b"access_token" not in raw_db


def test_auth_sync_write_backup_restore(tmp_path: Path):
    token_service = TokenService()
    auth_path = tmp_path / ".codex" / "auth.json"
    sync = AuthSyncService(tmp_path / "backups", token_service, auth_path=auth_path)

    first = make_tokens(email="one@example.com", account_id="acct_1")
    second = make_tokens(email="two@example.com", account_id="acct_2")
    sync.write_auth(first, auth_mode="chatgpt", last_refresh="2026-04-09T00:00:00Z")
    backup = sync.backup_current_auth()
    sync.write_auth(second, auth_mode="chatgpt", last_refresh="2026-04-09T01:00:00Z")
    sync.restore_backup(backup)

    restored = sync.read_auth_json()
    assert restored["tokens"]["account_id"] == "acct_1"
    assert sync.infer_auth_email() == "one@example.com"


def test_codex_switch_updates_auth_and_current_account(tmp_path: Path):
    storage = create_storage(tmp_path)
    token_service = TokenService()
    auth_sync = AuthSyncService(tmp_path / "backups", token_service, auth_path=tmp_path / ".codex" / "auth.json")
    service = CodexService(tmp_path / "jobs", storage, token_service, auth_sync)
    service.importer = AccountImporter(storage, token_service)

    saved_action, saved = storage.upsert_account(
        AccountRecord(
            label="Switch Target",
            email="switch@example.com",
            plan_type="plus",
            auth_mode="chatgpt",
            tokens=make_tokens(email="switch@example.com", plan="plus", account_id="acct_switch"),
            source="import",
        )
    )
    assert saved_action == "created"
    storage.save_settings(
        AppSettings(
            launch_codex_after_switch=False,
            restart_codex_on_switch=False,
            codex_launch_path=None,
            storage_encryption="dpapi",
            login_timeout_seconds=600,
        )
    )

    result = service.switch_account(saved.id)
    current = storage.get_current_account_id()
    auth_payload = auth_sync.read_auth_json()

    assert result["success"] is True
    assert current == saved.id
    assert auth_payload["tokens"]["account_id"] == "acct_switch"
    assert auth_sync.infer_auth_email() == "switch@example.com"
