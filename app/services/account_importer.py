from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from app.models import AccountRecord, ImportSummary, TokenBundle


DEFAULT_MANAGER_ACCOUNTS_PATH = Path(os.environ.get("APPDATA", "")) / "com.carry.codex-tools" / "accounts.json"


class AccountImporter:
    def __init__(self, storage, token_service) -> None:
        self.storage = storage
        self.token_service = token_service

    def _build_record(
        self,
        *,
        email: str,
        label: str | None,
        plan_type: str | None,
        auth_mode: str | None,
        tokens: dict[str, Any] | TokenBundle,
        last_refresh: str | None,
        source: str,
    ) -> AccountRecord:
        token_bundle = tokens if isinstance(tokens, TokenBundle) else TokenBundle.model_validate(tokens or {})
        profile = self.token_service.extract_profile(token_bundle)
        resolved_email = str(email or profile.get("email") or "").strip().lower()
        if not resolved_email or "@" not in resolved_email:
            raise ValueError("无法解析邮箱")

        resolved_plan = str(plan_type or profile.get("plan_type") or "free").strip().lower()
        resolved_label = str(label or resolved_email).strip() or resolved_email
        resolved_auth_mode = str(auth_mode or "chatgpt").strip() or "chatgpt"
        if not token_bundle.account_id:
            token_bundle.account_id = str(profile.get("account_id") or "").strip()

        return AccountRecord(
            label=resolved_label,
            email=resolved_email,
            plan_type=resolved_plan,
            auth_mode=resolved_auth_mode,
            tokens=token_bundle,
            last_refresh=last_refresh,
            source=source,
        )

    def _ingest_records(self, records: list[AccountRecord], overwrite: bool) -> ImportSummary:
        result = ImportSummary(total=len(records))
        for index, record in enumerate(records, start=1):
            try:
                action, _saved = self.storage.upsert_account(record, overwrite=overwrite)
                if action == "created":
                    result.created += 1
                elif action == "updated":
                    result.updated += 1
                else:
                    result.skipped += 1
            except Exception as exc:
                result.failed += 1
                result.errors.append({"index": index, "email": record.email, "error": str(exc)})
        return result

    def import_manager_accounts(self, path: Path | None = None, overwrite: bool = True) -> ImportSummary:
        source_path = Path(path or DEFAULT_MANAGER_ACCOUNTS_PATH)
        if not source_path.exists():
            raise FileNotFoundError(f"未找到账号文件: {source_path}")
        payload = json.loads(source_path.read_text(encoding="utf-8"))
        raw_accounts = payload.get("accounts") or []
        records: list[AccountRecord] = []
        for raw in raw_accounts:
            auth_json = raw.get("authJson") or {}
            tokens = auth_json.get("tokens") or {}
            records.append(
                self._build_record(
                    email=raw.get("email") or raw.get("principalId") or "",
                    label=raw.get("label"),
                    plan_type=raw.get("planType"),
                    auth_mode=auth_json.get("auth_mode"),
                    tokens=tokens,
                    last_refresh=auth_json.get("last_refresh"),
                    source="import",
                )
            )
        return self._ingest_records(records, overwrite=overwrite)

    def import_jsonl(self, text: str, overwrite: bool = True) -> ImportSummary:
        records: list[AccountRecord] = []
        for line in text.splitlines():
            row = line.strip()
            if not row:
                continue
            data = json.loads(row)
            records.append(self._record_from_any_json(data, source="import"))
        return self._ingest_records(records, overwrite=overwrite)

    def import_raw_json(self, text: str, overwrite: bool = True) -> ImportSummary:
        payload = json.loads(text)
        if isinstance(payload, dict) and isinstance(payload.get("accounts"), list):
            records = []
            for raw in payload.get("accounts") or []:
                auth_json = raw.get("authJson") or {}
                records.append(
                    self._build_record(
                        email=raw.get("email") or raw.get("principalId") or "",
                        label=raw.get("label"),
                        plan_type=raw.get("planType"),
                        auth_mode=auth_json.get("auth_mode"),
                        tokens=auth_json.get("tokens") or {},
                        last_refresh=auth_json.get("last_refresh"),
                        source="import",
                    )
                )
        elif isinstance(payload, list):
            records = [self._record_from_any_json(item, source="import") for item in payload]
        else:
            records = [self._record_from_any_json(payload, source="import")]
        return self._ingest_records(records, overwrite=overwrite)

    def import_auth_json_payload(self, payload: dict[str, Any], overwrite: bool = True, source: str = "login") -> AccountRecord:
        record = self._record_from_any_json(payload, source=source)
        _action, saved = self.storage.upsert_account(record, overwrite=overwrite)
        return saved

    def _record_from_any_json(self, payload: dict[str, Any], source: str) -> AccountRecord:
        if not isinstance(payload, dict):
            raise ValueError("导入数据必须是 JSON 对象")

        if "authJson" in payload and isinstance(payload["authJson"], dict):
            auth_json = payload["authJson"]
            return self._build_record(
                email=payload.get("email") or payload.get("principalId") or "",
                label=payload.get("label"),
                plan_type=payload.get("planType"),
                auth_mode=auth_json.get("auth_mode"),
                tokens=auth_json.get("tokens") or {},
                last_refresh=auth_json.get("last_refresh"),
                source=source,
            )

        if "tokens" in payload and ("auth_mode" in payload or "last_refresh" in payload):
            return self._build_record(
                email=payload.get("email") or payload.get("label") or "",
                label=payload.get("label") or payload.get("email"),
                plan_type=payload.get("plan_type") or payload.get("planType"),
                auth_mode=payload.get("auth_mode"),
                tokens=payload.get("tokens") or {},
                last_refresh=payload.get("last_refresh"),
                source=source,
            )

        tokens = {
            "access_token": payload.get("access_token") or payload.get("accessToken") or "",
            "id_token": payload.get("id_token") or payload.get("idToken") or "",
            "refresh_token": payload.get("refresh_token") or payload.get("refreshToken") or "",
            "account_id": payload.get("account_id") or payload.get("accountId") or "",
        }
        nested_tokens = payload.get("tokens")
        if isinstance(nested_tokens, dict):
            tokens = {
                "access_token": nested_tokens.get("access_token") or nested_tokens.get("accessToken") or tokens["access_token"],
                "id_token": nested_tokens.get("id_token") or nested_tokens.get("idToken") or tokens["id_token"],
                "refresh_token": nested_tokens.get("refresh_token") or nested_tokens.get("refreshToken") or tokens["refresh_token"],
                "account_id": nested_tokens.get("account_id") or nested_tokens.get("accountId") or tokens["account_id"],
            }

        return self._build_record(
            email=payload.get("email") or payload.get("principalId") or "",
            label=payload.get("label") or payload.get("email"),
            plan_type=payload.get("plan_type") or payload.get("planType"),
            auth_mode=payload.get("auth_mode") or payload.get("authMode") or "chatgpt",
            tokens=tokens,
            last_refresh=payload.get("last_refresh") or payload.get("lastRefresh"),
            source=source,
        )
