# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path

project_root = Path.cwd()
static_dir = project_root / "app" / "backend" / "static"
templates_dir = project_root / "app" / "backend" / "templates"

datas = [
    (str(static_dir), "app/backend/static"),
    (str(templates_dir), "app/backend/templates"),
]

hiddenimports = [
    "app.backend.app",
    "app.backend.routes.api",
    "app.backend.routes.pages",
]

a = Analysis(
    ["desktop.py"],
    pathex=[str(project_root)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CodexAccountManager",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="CodexAccountManager",
)
