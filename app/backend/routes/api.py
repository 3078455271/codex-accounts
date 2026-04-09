from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel

from app.models import AppSettings
from app.runtime import get_runtime


router = APIRouter()


class PasteImportRequest(BaseModel):
    content: str
    overwrite: bool = True


class SettingsUpdateRequest(AppSettings):
    pass


def _runtime():
    runtime = get_runtime()
    runtime.ensure_ready()
    return runtime


@router.get("/overview")
async def overview():
    runtime = _runtime()
    return {
        "accounts": [account.model_dump() for account in runtime.storage.list_accounts()],
        "settings": runtime.storage.get_settings().model_dump(),
        "status": runtime.codex_service.get_status().model_dump(),
    }


@router.get("/accounts")
async def list_accounts():
    runtime = _runtime()
    return {
        "accounts": [account.model_dump() for account in runtime.storage.list_accounts()],
        "current_account_id": runtime.storage.get_current_account_id(),
    }


@router.delete("/accounts/{account_id}")
async def delete_account(account_id: int):
    runtime = _runtime()
    account = runtime.storage.get_account(account_id)
    if not account:
        raise HTTPException(status_code=404, detail="账号不存在")
    runtime.storage.delete_account(account_id)
    return {"success": True}


@router.post("/accounts/{account_id}/switch")
async def switch_account(account_id: int):
    runtime = _runtime()
    try:
        return runtime.codex_service.switch_account(account_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/accounts/{account_id}/refresh")
async def refresh_account(account_id: int):
    runtime = _runtime()
    try:
        return runtime.codex_service.refresh_account(account_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/import/manager")
async def import_manager_accounts():
    runtime = _runtime()
    try:
        result = runtime.importer.import_manager_accounts()
        return result.model_dump()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/import/paste")
async def import_from_paste(request: PasteImportRequest):
    runtime = _runtime()
    content = str(request.content or "").strip()
    if not content:
        raise HTTPException(status_code=400, detail="粘贴内容不能为空")
    try:
        lines = [line for line in content.splitlines() if line.strip()]
        if len(lines) > 1 and all(line.lstrip().startswith("{") for line in lines):
            result = runtime.importer.import_jsonl(content, overwrite=request.overwrite)
        else:
            result = runtime.importer.import_raw_json(content, overwrite=request.overwrite)
        return result.model_dump()
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"JSON 格式错误: {exc}") from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/import/file")
async def import_from_file(file: UploadFile = File(...)):
    runtime = _runtime()
    raw = await file.read()
    text = raw.decode("utf-8", errors="replace")
    suffix = Path(file.filename or "").suffix.lower()
    try:
        if suffix == ".jsonl":
            result = runtime.importer.import_jsonl(text, overwrite=True)
        else:
            result = runtime.importer.import_raw_json(text, overwrite=True)
        return result.model_dump()
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"文件 JSON 格式错误: {exc}") from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/system/status")
async def system_status():
    runtime = _runtime()
    return runtime.codex_service.get_status().model_dump()


@router.get("/settings")
async def get_settings():
    runtime = _runtime()
    return runtime.storage.get_settings().model_dump()


@router.post("/settings")
async def update_settings(request: SettingsUpdateRequest):
    runtime = _runtime()
    saved = runtime.storage.save_settings(AppSettings.model_validate(request.model_dump()))
    return saved.model_dump()


@router.post("/login/start")
async def start_login():
    runtime = _runtime()
    try:
        return runtime.codex_service.start_login_job().model_dump()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/login/jobs/{job_id}")
async def get_login_job(job_id: str):
    runtime = _runtime()
    try:
        return runtime.codex_service.get_login_job(job_id).model_dump()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
