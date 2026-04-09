from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
import shutil

from app.models import TokenBundle, utc_now_iso


class AuthSyncService:
    def __init__(self, backups_dir: Path, token_service, auth_path: Path | None = None) -> None:
        self.backups_dir = Path(backups_dir)
        self.token_service = token_service
        self.auth_path = Path(auth_path) if auth_path else (Path.home() / ".codex" / "auth.json")

    def read_auth_json(self) -> dict | None:
        if not self.auth_path.exists():
            return None
        try:
            return json.loads(self.auth_path.read_text(encoding="utf-8"))
        except Exception:
            return None

    def build_auth_payload(
        self,
        tokens: TokenBundle,
        auth_mode: str = "chatgpt",
        last_refresh: str | None = None,
    ) -> dict:
        return {
            "OPENAI_API_KEY": None,
            "auth_mode": auth_mode or "chatgpt",
            "last_refresh": last_refresh or utc_now_iso(),
            "tokens": {
                "access_token": tokens.access_token,
                "id_token": tokens.id_token,
                "refresh_token": tokens.refresh_token,
                "account_id": tokens.account_id,
            },
        }

    def backup_current_auth(self) -> Path | None:
        if not self.auth_path.exists():
            return None
        self.backups_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
        backup_path = self.backups_dir / f"auth_{stamp}.json"
        shutil.copy2(self.auth_path, backup_path)
        return backup_path

    def write_auth(
        self,
        tokens: TokenBundle,
        auth_mode: str = "chatgpt",
        last_refresh: str | None = None,
    ) -> Path:
        self.auth_path.parent.mkdir(parents=True, exist_ok=True)
        payload = self.build_auth_payload(tokens, auth_mode=auth_mode, last_refresh=last_refresh)
        self.auth_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return self.auth_path

    def restore_backup(self, backup_path: Path | None) -> None:
        if not backup_path:
            return
        self.auth_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(backup_path, self.auth_path)

    def infer_auth_email(self) -> str | None:
        payload = self.read_auth_json() or {}
        tokens = TokenBundle.model_validate(payload.get("tokens") or {})
        email = self.token_service.extract_profile(tokens).get("email")
        return email or None
