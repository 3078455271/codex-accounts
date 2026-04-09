from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.backend.routes.api import router as api_router
from app.backend.routes.pages import router as page_router
from app.runtime import get_runtime


def create_app() -> FastAPI:
    runtime = get_runtime()
    runtime.ensure_ready()

    app = FastAPI(title="Codex Account Manager Desktop", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    static_dir = Path(__file__).resolve().parent / "static"
    app.mount("/static", StaticFiles(directory=static_dir), name="static")
    app.include_router(page_router)
    app.include_router(api_router, prefix="/api")
    return app
