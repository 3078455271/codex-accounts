@echo off
setlocal
cd /d %~dp0

python -m PyInstaller --noconfirm codex_account_manager.spec

echo.
echo Build complete:
echo   %cd%\dist\CodexAccountManager\CodexAccountManager.exe
