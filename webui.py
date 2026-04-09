from __future__ import annotations

import logging
import os
from pathlib import Path

import uvicorn

from app.backend.app import create_app
from app.runtime import get_runtime


logger = logging.getLogger(__name__)


def create_uvicorn_config(host: str | None = None, port: int | None = None) -> dict:
    runtime = get_runtime()
    return {
        "app": create_app,
        "factory": True,
        "host": host or os.environ.get("APP_HOST", "127.0.0.1"),
        "port": int(port or os.environ.get("APP_PORT", "8123")),
        "reload": False,
        "log_level": "info",
        "access_log": False,
        "timeout_keep_alive": 120,
        "timeout_graceful_shutdown": 15,
    }


def setup_application() -> None:
    runtime = get_runtime()
    runtime.ensure_ready()
    logger.info("Application ready. Data dir=%s", runtime.paths.data_dir)


def main() -> None:
    setup_application()
    config = create_uvicorn_config()
    uvicorn.run(**config)


if __name__ == "__main__":
    main()
