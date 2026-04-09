from __future__ import annotations

import ctypes
import logging
import os
import socket
import sys
import threading
import time
import webbrowser
from contextlib import closing

import uvicorn

try:
    import webview
except ModuleNotFoundError as exc:  # pragma: no cover
    webview = None
    _webview_error = exc
else:
    _webview_error = None

from webui import create_uvicorn_config, setup_application


logger = logging.getLogger(__name__)
_MUTEX_HANDLE = None


def _acquire_single_instance() -> None:
    global _MUTEX_HANDLE
    mutex_name = "Local\\CodexAccountManagerDesktopMutex"
    kernel32 = ctypes.windll.kernel32
    _MUTEX_HANDLE = kernel32.CreateMutexW(None, False, mutex_name)
    if not _MUTEX_HANDLE:
        raise RuntimeError("无法创建单实例互斥锁")
    last_error = kernel32.GetLastError()
    if last_error == 183:
        raise SystemExit("Codex Account Manager 已在运行")


def _is_port_open(host: str, port: int) -> bool:
    with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as sock:
        sock.settimeout(0.3)
        return sock.connect_ex((host, port)) == 0


def _find_available_port(host: str, preferred_port: int, max_attempts: int = 20) -> int:
    for port in range(preferred_port, preferred_port + max_attempts):
        if not _is_port_open(host, port):
            return port
    raise RuntimeError("找不到可用本地端口")


def _wait_for_server(host: str, port: int, timeout: float = 15.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if _is_port_open(host, port):
            return
        time.sleep(0.2)
    raise RuntimeError(f"本地服务启动超时: http://{host}:{port}")


def main() -> None:
    _acquire_single_instance()
    setup_application()

    host = "127.0.0.1"
    port = _find_available_port(host, int(os.environ.get("APP_PORT", "8123")))
    config = uvicorn.Config(**create_uvicorn_config(host=host, port=port))
    server = uvicorn.Server(config)

    server_thread = threading.Thread(target=server.run, name="codex-account-webui", daemon=True)
    server_thread.start()
    _wait_for_server(host, port)

    url = f"http://{host}:{port}"
    logger.info("Desktop app started at %s", url)

    try:
        if webview is None:  # pragma: no cover
            print("pywebview 未安装，已自动切换为浏览器模式。")
            print(f"请在浏览器打开: {url}")
            try:
                webbrowser.open(url)
            except Exception:
                pass
            while server_thread.is_alive():
                time.sleep(1)
        else:
            webview.create_window(
                "Codex Account Manager",
                url,
                width=1460,
                height=920,
                min_size=(1180, 760),
            )
            webview.start()
    finally:
        server.should_exit = True
        server_thread.join(timeout=5)


if __name__ == "__main__":
    main()
