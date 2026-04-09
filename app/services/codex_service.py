from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import threading
import time
import uuid
import webbrowser

from app.models import LoginJobState, SystemStatus, utc_now_iso


class CodexService:
    def __init__(self, login_jobs_dir: Path, storage, token_service, auth_sync) -> None:
        self.login_jobs_dir = Path(login_jobs_dir)
        self.storage = storage
        self.token_service = token_service
        self.auth_sync = auth_sync
        self.importer = None
        self._jobs: dict[str, LoginJobState] = {}
        self._job_lock = threading.RLock()

    def _powershell_json(self, command: str) -> list[dict]:
        full = (
            "$ErrorActionPreference='Stop';"
            + command
            + " | ConvertTo-Json -Depth 5 -Compress"
        )
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", full],
            check=False,
            capture_output=True,
            text=True,
        )
        text = (result.stdout or "").strip()
        if result.returncode != 0 or not text:
            return []
        data = json.loads(text)
        if isinstance(data, list):
            return data
        return [data]

    def detect_cli_path(self) -> str | None:
        candidates = [
            Path.home() / ".codex" / ".sandbox-bin" / "codex.exe",
            Path.home() / ".codex" / "vendor_imports" / "codex.exe",
        ]
        for path in candidates:
            if path.exists():
                return str(path)

        rows = self._powershell_json(
            "Get-ChildItem 'C:\\Program Files\\WindowsApps' -Filter codex.exe -Recurse -ErrorAction SilentlyContinue "
            "| Select-Object -First 1 @{n='path';e={$_.FullName}}"
        )
        if rows:
            return rows[0].get("path")
        return None

    def detect_desktop_path(self, configured_path: str | None = None) -> str | None:
        if configured_path and Path(configured_path).exists():
            return configured_path

        rows = self._powershell_json(
            "Get-Process | Where-Object { $_.ProcessName -eq 'Codex' } "
            "| Select-Object -First 1 @{n='path';e={$_.Path}}"
        )
        if rows and rows[0].get("path"):
            return rows[0]["path"]

        rows = self._powershell_json(
            "Get-ChildItem 'C:\\Program Files\\WindowsApps' -Filter Codex.exe -Recurse -ErrorAction SilentlyContinue "
            "| Select-Object -First 1 @{n='path';e={$_.FullName}}"
        )
        if rows:
            return rows[0].get("path")
        return None

    def list_running_processes(self) -> list[dict]:
        return self._powershell_json(
            "Get-Process | Where-Object { $_.ProcessName -match '^Codex$|^codex$' } "
            "| Select-Object @{n='pid';e={$_.Id}}, @{n='name';e={$_.ProcessName}}, @{n='path';e={$_.Path}}"
        )

    def terminate_codex(self, timeout_seconds: int = 10) -> None:
        processes = self.list_running_processes()
        if not processes:
            return
        subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "Get-Process | Where-Object { $_.ProcessName -match '^Codex$|^codex$' } | Stop-Process -Force",
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        deadline = time.time() + max(timeout_seconds, 1)
        while time.time() < deadline:
            if not self.list_running_processes():
                return
            time.sleep(0.3)

    def launch_codex(self, configured_path: str | None = None) -> str:
        target = self.detect_desktop_path(configured_path)
        if not target:
            raise FileNotFoundError("未找到官方 Codex 客户端路径")
        subprocess.Popen([target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return target

    def get_status(self) -> SystemStatus:
        processes = self.list_running_processes()
        current_account_id = self.storage.get_current_account_id()
        settings = self.storage.get_settings()
        return SystemStatus(
            running=bool(processes),
            pids=[int(row.get("pid")) for row in processes if row.get("pid") is not None],
            cli_path=self.detect_cli_path(),
            desktop_path=self.detect_desktop_path(settings.codex_launch_path if settings else None),
            auth_path=str(self.auth_sync.auth_path),
            auth_exists=self.auth_sync.auth_path.exists(),
            auth_email=self.auth_sync.infer_auth_email(),
            current_account_id=current_account_id,
        )

    def switch_account(self, account_id: int) -> dict:
        account = self.storage.get_account(account_id)
        if not account:
            raise KeyError("账号不存在")
        settings = self.storage.get_settings()
        if not settings:
            raise RuntimeError("应用设置未初始化")

        tokens, refreshed_at = self.token_service.ensure_fresh_tokens(account.tokens)
        plan_type = self.token_service.extract_profile(tokens).get("plan_type") or account.plan_type
        if refreshed_at:
            account = self.storage.update_account_tokens(
                account_id,
                tokens,
                plan_type=plan_type,
                last_refresh=refreshed_at,
            )
        else:
            account.tokens = tokens

        backup = self.auth_sync.backup_current_auth()
        previous_current = self.storage.get_current_account_id()
        try:
            self.auth_sync.write_auth(
                account.tokens,
                auth_mode=account.auth_mode,
                last_refresh=account.last_refresh or refreshed_at or utc_now_iso(),
            )
            self.storage.set_current_account_id(account.id)

            launched_path = None
            if settings.restart_codex_on_switch:
                self.terminate_codex(timeout_seconds=10)
            if settings.launch_codex_after_switch:
                launched_path = self.launch_codex(settings.codex_launch_path)

            return {
                "success": True,
                "current_account_id": account.id,
                "email": account.email,
                "launched_path": launched_path,
                "backup_path": str(backup) if backup else None,
            }
        except Exception:
            self.auth_sync.restore_backup(backup)
            self.storage.set_current_account_id(previous_current)
            raise

    def refresh_account(self, account_id: int) -> dict:
        account = self.storage.get_account(account_id)
        if not account:
            raise KeyError("账号不存在")
        tokens, refreshed_at = self.token_service.ensure_fresh_tokens(account.tokens)
        profile = self.token_service.extract_profile(tokens)
        updated = self.storage.update_account_tokens(
            account_id,
            tokens,
            plan_type=profile.get("plan_type") or account.plan_type,
            last_refresh=refreshed_at or utc_now_iso(),
        )
        return {
            "success": True,
            "account": updated.model_dump(),
        }

    def _append_job_log(self, job_id: str, line: str) -> None:
        with self._job_lock:
            job = self._jobs[job_id]
            job.logs.append(line.strip())
            job.logs = job.logs[-120:]
            job.updated_at = utc_now_iso()
            match = re.search(r"(https://auth\.openai\.com/\S+)", line)
            if match and not job.auth_url:
                job.auth_url = match.group(1)
                try:
                    webbrowser.open(job.auth_url)
                except Exception:
                    pass

    def _set_job_state(self, job_id: str, **updates) -> None:
        with self._job_lock:
            job = self._jobs[job_id]
            for key, value in updates.items():
                setattr(job, key, value)
            job.updated_at = utc_now_iso()

    def _build_account_from_temp_auth(self, auth_path: Path):
        payload = json.loads(auth_path.read_text(encoding="utf-8"))
        return payload

    def start_login_job(self) -> LoginJobState:
        cli_path = self.detect_cli_path()
        if not cli_path:
            raise FileNotFoundError("未找到 codex.exe，无法启动官方登录")

        job_id = uuid.uuid4().hex
        login_home = self.login_jobs_dir / job_id
        login_home.mkdir(parents=True, exist_ok=True)
        job = LoginJobState(
            id=job_id,
            status="starting",
            message="正在准备官方 Codex 登录流程",
            login_home=str(login_home),
        )
        with self._job_lock:
            self._jobs[job_id] = job

        worker = threading.Thread(
            target=self._run_login_job,
            args=(job_id, Path(cli_path), login_home),
            name=f"codex-login-{job_id}",
            daemon=True,
        )
        worker.start()
        return self.get_login_job(job_id)

    def _run_login_job(self, job_id: str, cli_path: Path, login_home: Path) -> None:
        env = os.environ.copy()
        env["CODEX_HOME"] = str(login_home)

        self._set_job_state(job_id, status="running", message="等待浏览器完成登录")
        process = subprocess.Popen(
            [str(cli_path), "login"],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

        def consume_output() -> None:
            if not process.stdout:
                return
            for line in process.stdout:
                self._append_job_log(job_id, line)

        output_thread = threading.Thread(target=consume_output, name=f"codex-login-output-{job_id}", daemon=True)
        output_thread.start()

        settings = self.storage.get_settings()
        deadline = time.time() + max(settings.login_timeout_seconds if settings else 600, 60)
        auth_path = login_home / "auth.json"
        try:
            while time.time() < deadline:
                if auth_path.exists():
                    payload = self._build_account_from_temp_auth(auth_path)
                    if self.importer is None:
                        raise RuntimeError("导入器未初始化")
                    account = self.importer.import_auth_json_payload(payload, overwrite=True, source="login")
                    self._set_job_state(
                        job_id,
                        status="completed",
                        message=f"登录成功，已保存账号 {account.email}",
                        account=account,
                    )
                    return
                if process.poll() is not None and not auth_path.exists():
                    break
                time.sleep(0.8)
            self._set_job_state(job_id, status="failed", message="登录超时或未生成 auth.json")
        except Exception as exc:
            self._set_job_state(job_id, status="failed", message=str(exc))
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except Exception:
                    process.kill()

    def get_login_job(self, job_id: str) -> LoginJobState:
        with self._job_lock:
            job = self._jobs.get(job_id)
            if not job:
                raise KeyError("登录任务不存在")
            return LoginJobState.model_validate(job.model_dump())
