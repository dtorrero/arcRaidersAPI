# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the Windows bundle (one-dir, windowed).

Build from the repository root:
    pyinstaller packaging/windows/arcraiders.spec --noconfirm
Output: dist/ArcRaidersConditions/ArcRaidersConditions.exe
"""
from pathlib import Path

SPEC_DIR = Path(SPECPATH).resolve()
ROOT = SPEC_DIR.parent.parent
ICON = SPEC_DIR / "icon.ico"
ASSETS = ROOT / "arc_conditions" / "assets"

datas = [(str(ASSETS), "arc_conditions/assets")]
if ICON.exists():
    datas.append((str(ICON), "arc_conditions/assets"))

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=["certifi"],  # CA bundle for HTTPS on machines with stale root stores
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["unittest", "pytest", "test", "tests", "pydoc", "doctest"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ArcRaidersConditions",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=str(ICON),
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="ArcRaidersConditions",
)
