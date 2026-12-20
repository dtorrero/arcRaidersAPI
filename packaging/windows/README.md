# Windows bundle & installer

Everything Windows-specific for building and distributing the app lives in
this folder; the main project (`arc_conditions/`, `main.py`) stays platform
neutral.  The Windows-only runtime code is in `arc_conditions/windows.py`
(DPI awareness, taskbar AppUserModelID, Start-Menu shortcut) and the release
check in `arc_conditions/updates.py`.

The bundled app contains Python, Tcl/Tk and Pillow, so users do **not** need
to install Python or any package.

## Files

| File | Purpose |
|---|---|
| `arcraiders.spec` | PyInstaller spec: one-dir, windowed bundle `dist/ArcRaidersConditions/ArcRaidersConditions.exe` |
| `installer.iss` | Inno Setup 6 script: per-user installer with Start-Menu shortcut, optional desktop shortcut and uninstaller (in-place upgrades via a fixed AppId) |
| `icon.ico` | Multi-size Windows icon (16–256 px), generated from `arc_conditions/assets/icon.png` |
| `requirements-build.txt` | Build-time Python packages (`pillow`, `pyinstaller`, `certifi`) |

## Build locally (Windows)

Requirements: Python 3.12 x64 from python.org and [Inno Setup 6](https://jrsoftware.org/isinfo.php).

```powershell
py -3 -m pip install -r packaging\windows\requirements-build.txt
py -3 -m PyInstaller packaging\windows\arcraiders.spec --noconfirm
iscc packaging\windows\installer.iss /DAppVersion=1.0.1
```

Outputs:

- `dist\ArcRaidersConditions\` — portable bundle (run `ArcRaidersConditions.exe` directly)
- `packaging\windows\output\ArcRaidersConditions-Setup-1.0.1.exe` — installer

`iscc` without `/DAppVersion=…` uses the version defined in the script
(`1.0.1`); CI passes the version from `arc_conditions.__version__`.

The bundle embeds `certifi`'s CA bundle (`hiddenimports=["certifi"]`), which
`arc_conditions/tls.py` adds to the Windows certificate store so HTTPS works
even on images with an outdated root store.

## CI (GitHub Actions)

`.github/workflows/windows-ci.yml` builds this on every push:

- **Tests** — Linux (system Python + Tk + Xvfb) and Windows (Python 3.10 / 3.12 / 3.13).
- **Windows bundle + installer** — PyInstaller + Inno Setup. On `main` pushes the
  setup exe is uploaded as the `ArcRaidersConditions-Setup` workflow artifact.
  On `v*` tags the workflow checks that the tag equals `arc_conditions.__version__`
  and attaches the exe to a GitHub Release (the app's update banner links to it).

## Release checklist

1. Bump `__version__` in `arc_conditions/__init__.py` (and optionally the
   `#define AppVersion` fallback in `installer.iss`).
2. Commit, then `git tag vX.Y.Z && git push origin main --tags`.
3. The workflow builds `ArcRaidersConditions-Setup-X.Y.Z.exe` and publishes it
   to the GitHub Release; existing installs upgrade in place when the user runs
   the new setup (user data stays in `%APPDATA%` / `%LOCALAPPDATA%`).
