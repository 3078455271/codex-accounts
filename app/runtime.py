from __future__ import annotations

import logging
import os
import sys
from dataclasses import dataclass
from pathlib import Path

from app.models import AppSettings
from app.storage import AppStorage
from app.services.account_importer import AccountImporter
from app.services.auth_sync import AuthSyncService
from app.services.codex_service import CodexService
from app.services.dpapi_crypto import DpapiCrypto
from app.services.token_service import TokenService


logger = logging.getLogger(__name__)


@dataclass
class RuntimePaths:
    project_root: Path
    data_dir: Path
    logs_dir: Path
    db_path: Path
    auth_backups_dir: Path
    login_jobs_dir: Path


class AppRuntime:
    def __init__(self) -> None:
        self.paths = self._build_paths()
        self._ready = False
        self.crypto = DpapiCrypto()
        self.storage = AppStorage(self.paths.db_path, self.crypto)
        self.token_service = TokenService()
        self.auth_sync = AuthSyncService(self.paths.auth_backups_dir, self.token_service)
        self.codex_service = CodexService(
            self.paths.login_jobs_dir,
            self.storage,
            self.token_service,
            self.auth_sync,
        )
        self.importer = AccountImporter(self.storage, self.token_service)
        self.codex_service.importer = self.importer

    def _build_paths(self) -> RuntimePaths:
        explicit_data_dir = os.environ.get("APP_DATA_DIR") or os.environ.get("CAM_DATA_DIR")
        if explicit_data_dir:
            root = Path(__file__).resolve().parents[1] if not getattr(sys, "frozen", False) else Path(sys.executable).resolve().parent
            data_dir = Path(explicit_data_dir).expanduser().resolve()
        elif getattr(sys, "frozen", False):
            exe_dir = Path(sys.executable).resolve().parent
            root = exe_dir

            workspace_root = None
            for candidate in (exe_dir, exe_dir.parent, exe_dir.parent.parent):
                if (candidate / "pyproject.toml").exists() and (candidate / "app").exists():
                    workspace_root = candidate
                    break

            if workspace_root is not None:
                data_dir = workspace_root / "data"
            else:
                local = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
                data_dir = local / "CodexAccountManagerDesktop"
        else:
            root = Path(__file__).resolve().parents[1]
            data_dir = root / "data"

        logs_dir = data_dir / "logs"
        auth_backups_dir = data_dir / "auth_backups"
        login_jobs_dir = data_dir / "login_jobs"
        db_path = data_dir / "accounts.sqlite3"
        return RuntimePaths(
            project_root=root,
            data_dir=data_dir,
            logs_dir=logs_dir,
            db_path=db_path,
            auth_backups_dir=auth_backups_dir,
            login_jobs_dir=login_jobs_dir,
        )

    def ensure_ready(self) -> None:
        if self._ready:
            return

        self.paths.data_dir.mkdir(parents=True, exist_ok=True)
        self.paths.logs_dir.mkdir(parents=True, exist_ok=True)
        self.paths.auth_backups_dir.mkdir(parents=True, exist_ok=True)
        self.paths.login_jobs_dir.mkdir(parents=True, exist_ok=True)

        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            handlers=[
                logging.StreamHandler(sys.stdout),
                logging.FileHandler(self.paths.logs_dir / "app.log", encoding="utf-8"),
            ],
        )
        self.storage.initialize()
        self.storage.save_settings(self.storage.get_settings() or AppSettings())
        self._ready = True
        logger.info("Runtime ready. DB=%s", self.paths.db_path)


_runtime: AppRuntime | None = None


def get_runtime() -> AppRuntime:
    global _runtime
    if _runtime is None:
        _runtime = AppRuntime()
    return _runtime
