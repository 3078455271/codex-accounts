from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class TokenBundle(BaseModel):
    access_token: str = ""
    id_token: str = ""
    refresh_token: str = ""
    account_id: str = ""


class AccountRecord(BaseModel):
    id: int | None = None
    label: str
    email: str
    plan_type: str = "free"
    auth_mode: str = "chatgpt"
    tokens: TokenBundle = Field(default_factory=TokenBundle)
    last_refresh: str | None = None
    source: Literal["import", "login"] = "import"
    created_at: str | None = None
    updated_at: str | None = None
    current: bool = False


class AppSettings(BaseModel):
    launch_codex_after_switch: bool = True
    codex_launch_path: str | None = None
    restart_codex_on_switch: bool = True
    storage_encryption: str = "dpapi"
    login_timeout_seconds: int = 600


class ImportSummary(BaseModel):
    success: bool = True
    total: int = 0
    created: int = 0
    updated: int = 0
    skipped: int = 0
    failed: int = 0
    errors: list[dict[str, Any]] = Field(default_factory=list)


class LoginJobState(BaseModel):
    id: str
    status: str
    message: str = ""
    started_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)
    auth_url: str | None = None
    login_home: str | None = None
    account: AccountRecord | None = None
    logs: list[str] = Field(default_factory=list)


class SystemStatus(BaseModel):
    running: bool
    pids: list[int] = Field(default_factory=list)
    cli_path: str | None = None
    desktop_path: str | None = None
    auth_path: str | None = None
    auth_exists: bool = False
    auth_email: str | None = None
    current_account_id: int | None = None
