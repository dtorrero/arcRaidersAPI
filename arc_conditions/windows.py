"""Windows-only helpers: process setup and Start-Menu shortcuts.

Everything platform specific for Windows lives here so the rest of the app
stays platform neutral: the Linux build never executes any of this (the
module is only wired in through ``desktop.py``'s Windows branch and guarded
helpers such as ``configure_process``).
"""

from __future__ import annotations

import base64
import os
import subprocess
import sys
from pathlib import Path
from typing import Callable, Mapping

from . import resource_path

APP_NAME = "Arc Raiders Conditions"
DESCRIPTION = (
    "ARC Raiders map conditions schedule, saved slots, notes and weekly trials planner"
)
APP_USER_MODEL_ID = "arcraiders.conditions"
SHORTCUT_FILE_NAME = f"{APP_NAME}.lnk"
PYTHONW_NAME = "pythonw.exe"
ICON_FILE_NAME = "icon.ico"

ScriptRunner = Callable[[str], None]


def is_windows(platform: str | None = None) -> bool:
    return (sys.platform if platform is None else platform).startswith("win")


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def configure_process() -> None:
    """DPI awareness + explicit AppUserModelID for the taskbar (Windows only)."""
    if not is_windows():
        return
    try:
        import ctypes
    except Exception:  # noqa: BLE001 - best effort only
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:  # noqa: BLE001 - pre-8.1 Windows
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:  # noqa: BLE001
            pass
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except Exception:  # noqa: BLE001
        pass


def default_root() -> Path:
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def icon_source(root: Path | str | None = None) -> Path:
    """Windows icon (.ico, multi-size) used by shortcuts and the installer."""
    if root is not None:
        packaged = Path(root) / "packaging" / "windows" / ICON_FILE_NAME
        if packaged.exists():
            return packaged
        return Path(root) / "arc_conditions" / "assets" / ICON_FILE_NAME
    frozen_icon = resource_path("assets", ICON_FILE_NAME)
    if frozen_icon.exists() or is_frozen():
        return frozen_icon
    return default_root() / "packaging" / "windows" / ICON_FILE_NAME


def start_menu_programs(
    env: Mapping[str, str] | None = None, home: str | None = None
) -> Path:
    environment = os.environ if env is None else env
    home_path = Path(home) if home else Path.home()
    base = Path(environment.get("APPDATA") or home_path / "AppData" / "Roaming")
    return base / "Microsoft" / "Windows" / "Start Menu" / "Programs"


def shortcut_path(
    env: Mapping[str, str] | None = None, home: str | None = None
) -> Path:
    return start_menu_programs(env, home) / SHORTCUT_FILE_NAME


def pythonw_executable() -> str:
    """``pythonw.exe`` next to the running interpreter when present (no console)."""
    executable = sys.executable or "python"
    candidate = Path(executable).with_name(PYTHONW_NAME)
    if candidate.exists():
        return str(candidate)
    return executable


def exec_command(root: Path | str | None = None) -> list[str]:
    """Command a Windows shortcut launches: the frozen exe, or pythonw + main.py."""
    if is_frozen():
        return [str(Path(sys.executable).resolve())]
    base = Path(root) if root is not None else default_root()
    return [pythonw_executable(), str(base / "main.py")]


def working_directory(root: Path | str | None = None) -> str:
    base = Path(root) if root is not None else default_root()
    return str(base)


def ps_quote(value: str) -> str:
    """Single-quoted PowerShell string literal."""
    return "'" + value.replace("'", "''") + "'"


def _quote_argument(value: str) -> str:
    return f'"{value}"' if (" " in value or "\t" in value) else value


def shortcut_script(
    shortcut: Path | str,
    target: str,
    arguments: str,
    working_dir: str,
    icon: str | None,
    description: str,
) -> str:
    """PowerShell one-liner using WScript.Shell to create/update a .lnk."""
    parts = [
        "$ws = New-Object -ComObject WScript.Shell",
        f"$sc = $ws.CreateShortcut({ps_quote(str(shortcut))})",
        f"$sc.TargetPath = {ps_quote(target)}",
    ]
    if arguments:
        parts.append(f"$sc.Arguments = {ps_quote(arguments)}")
    if working_dir:
        parts.append(f"$sc.WorkingDirectory = {ps_quote(working_dir)}")
    if icon:
        parts.append(f"$sc.IconLocation = {ps_quote(icon)}")
    if description:
        parts.append(f"$sc.Description = {ps_quote(description)}")
    parts.append("$sc.Save()")
    return "; ".join(parts)


def powershell_command(script: str) -> list[str]:
    """``powershell.exe`` invocation for ``script`` using ``-EncodedCommand``.

    Passing the script through ``-Command`` lets Python's Windows argv quoting
    escape the embedded double quotes in a way Windows PowerShell 5.1 parses
    differently; the UTF-16LE/base64 ``-EncodedCommand`` form avoids all
    command-line quoting problems.
    """
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    return [
        "powershell",
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-EncodedCommand",
        encoded,
    ]


def run_script(script: str) -> None:
    """Default runner: execute the PowerShell snippet without a profile."""
    subprocess.run(
        powershell_command(script),
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=60,
    )


def install_shortcut(
    *,
    env: Mapping[str, str] | None = None,
    home: str | None = None,
    root: Path | str | None = None,
    runner: ScriptRunner | None = None,
) -> list[Path]:
    """Create (or refresh) the Start-Menu shortcut; returns the path written."""
    base = Path(root) if root is not None else default_root()
    target = shortcut_path(env=env, home=home)
    command = exec_command(base)
    arguments = " ".join(_quote_argument(part) for part in command[1:])
    icon = icon_source(base)
    script = shortcut_script(
        target,
        command[0],
        arguments,
        working_directory(base),
        str(icon) if icon.exists() else None,
        DESCRIPTION,
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    execute = runner or run_script
    try:
        execute(script)
    except (OSError, subprocess.SubprocessError) as exc:
        raise OSError(f"Could not create the Start-Menu shortcut: {exc}") from exc
    if not target.exists():
        raise OSError("The Start-Menu shortcut was not created (PowerShell failed).")
    return [target]


def uninstall_shortcut(
    *, env: Mapping[str, str] | None = None, home: str | None = None
) -> list[Path]:
    target = shortcut_path(env=env, home=home)
    try:
        target.unlink()
    except FileNotFoundError:
        return []
    return [target]


def is_shortcut_installed(
    *, env: Mapping[str, str] | None = None, home: str | None = None
) -> bool:
    target = shortcut_path(env=env, home=home)
    try:
        return target.is_file() and target.stat().st_size > 0
    except OSError:
        return False
