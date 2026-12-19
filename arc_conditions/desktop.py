"""Application-menu entry installer for this app (Linux and Windows).

``python3 main.py --install-menu-entry`` writes
``~/.local/share/applications/arcraiders-conditions.desktop`` plus the icon into
``~/.local/share/icons/hicolor/64x64/apps/`` and rebuilds the KDE menu cache so
the entry shows up as “Arc Raiders Conditions” on Linux.  On Windows the call
is routed to :mod:`arc_conditions.windows`, which creates a Start-Menu shortcut
(``Arc Raiders Conditions.lnk``).  The frozen Windows build normally gets its
shortcut from the Inno Setup installer instead.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable, Mapping, Sequence

from . import windows

DESKTOP_FILE_NAME = "arcraiders-conditions.desktop"
ICON_NAME = "arcraiders-conditions"
APP_NAME = "Arc Raiders Conditions"
GENERIC_NAME = "Map conditions & weekly trials planner"
COMMENT = "ARC Raiders map conditions schedule, saved slots, notes and weekly trials planner"
WM_CLASS = "arcraiders-conditions"
CATEGORIES = "Game;"
KEYWORDS = "arc;raiders;map;conditions;schedule;trials;planner;"

Runner = Callable[[Sequence[str]], None]
Which = Callable[[str], str | None]


def data_home(env: Mapping[str, str] | None = None, home: str | None = None) -> Path:
    environment = os.environ if env is None else env
    home_path = Path(home) if home else Path.home()
    return Path(environment.get("XDG_DATA_HOME") or home_path / ".local" / "share")


def applications_dir(env: Mapping[str, str] | None = None, home: str | None = None) -> Path:
    return data_home(env, home) / "applications"


def icon_dir(env: Mapping[str, str] | None = None, home: str | None = None) -> Path:
    return data_home(env, home) / "icons" / "hicolor" / "64x64" / "apps"


def desktop_file_path(env: Mapping[str, str] | None = None, home: str | None = None) -> Path:
    return applications_dir(env, home) / DESKTOP_FILE_NAME


def icon_path(env: Mapping[str, str] | None = None, home: str | None = None) -> Path:
    return icon_dir(env, home) / f"{ICON_NAME}.png"


def project_root() -> Path:
    """Directory holding main.py (or the frozen executable when bundled)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def icon_source(root: Path | str | None = None) -> Path:
    base = Path(root) if root is not None else project_root()
    return base / "arc_conditions" / "assets" / "icon.png"


def quote_exec_arg(value: str) -> str:
    """Quote one Exec= argument following the desktop-entry spec."""
    reserved = ' \t\n"\'\\><~|&;$*?#()`'
    if value and not any(char in value for char in reserved):
        return value
    escaped = (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("`", "\\`")
        .replace("$", "\\$")
    )
    return f'"{escaped}"'


def default_exec_command(root: Path | str | None = None) -> list[str]:
    base = Path(root) if root is not None else project_root()
    return [sys.executable or "python3", str(base / "main.py")]


def desktop_entry(
    exec_command: Sequence[str],
    workdir: Path | str,
    *,
    name: str = APP_NAME,
    generic_name: str = GENERIC_NAME,
    comment: str = COMMENT,
) -> str:
    """Render the .desktop file contents for this app."""
    exec_line = " ".join(quote_exec_arg(str(part)) for part in exec_command)
    lines = [
        "[Desktop Entry]",
        "Type=Application",
        "Version=1.0",
        f"Name={name}",
        f"GenericName={generic_name}",
        f"Comment={comment}",
        f"Exec={exec_line}",
        f"Path={workdir}",
        f"Icon={ICON_NAME}",
        "Terminal=false",
        "StartupNotify=true",
        f"StartupWMClass={WM_CLASS}",
        f"Categories={CATEGORIES}",
        f"Keywords={KEYWORDS}",
    ]
    return "\n".join(lines) + "\n"


def _run_quiet(command: Sequence[str]) -> None:
    try:
        subprocess.run(
            list(command),
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        pass


def refresh_menu_caches(
    applications: Path | str | None = None,
    *,
    runner: Runner | None = None,
    env: Mapping[str, str] | None = None,
    which: Which | None = None,
) -> list[list[str]]:
    """Rebuild KDE/GNOME caches so the new entry shows up immediately."""
    lookup = which or shutil.which
    execute = runner or _run_quiet
    commands: list[list[str]] = []
    for tool in ("kbuildsycoca6", "kbuildsycoca5"):
        if lookup(tool):
            commands.append([tool, "--noincremental"])
            break
    if lookup("update-desktop-database"):
        target = Path(applications) if applications is not None else applications_dir(env=env)
        commands.append(["update-desktop-database", str(target)])
    for command in commands:
        execute(command)
    return commands


def install_menu_entry(
    *,
    env: Mapping[str, str] | None = None,
    home: str | None = None,
    root: Path | str | None = None,
    refresh: bool = True,
    runner: Runner | None = None,
    which: Which | None = None,
    platform: str | None = None,
) -> list[Path]:
    """Create the application-menu entry for the current user.

    Linux: ``.desktop`` file + icon (XDG).  Windows: Start-Menu ``.lnk``
    shortcut created through PowerShell (see :mod:`arc_conditions.windows`).
    Returns the paths that were written.
    """
    if windows.is_windows(platform):
        return windows.install_shortcut(env=env, home=home, root=root, runner=runner)
    base = Path(root) if root is not None else project_root()
    entry = desktop_entry(default_exec_command(base), base)
    target_desktop = desktop_file_path(env=env, home=home)
    target_desktop.parent.mkdir(parents=True, exist_ok=True)
    target_desktop.write_text(entry, encoding="utf-8")
    target_desktop.chmod(0o644)
    written = [target_desktop]

    source = icon_source(base)
    if source.exists():
        target_icon = icon_path(env=env, home=home)
        target_icon.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target_icon)
        written.append(target_icon)

    if refresh:
        refresh_menu_caches(
            applications=target_desktop.parent, runner=runner, env=env, which=which
        )
    return written


def uninstall_menu_entry(
    *,
    env: Mapping[str, str] | None = None,
    home: str | None = None,
    refresh: bool = True,
    runner: Runner | None = None,
    which: Which | None = None,
    platform: str | None = None,
) -> list[Path]:
    """Remove the installed menu entry; returns the removed paths."""
    if windows.is_windows(platform):
        return windows.uninstall_shortcut(env=env, home=home)
    removed: list[Path] = []
    for target in (desktop_file_path(env=env, home=home), icon_path(env=env, home=home)):
        try:
            target.unlink()
            removed.append(target)
        except FileNotFoundError:
            continue
    if removed and refresh:
        refresh_menu_caches(
            applications=applications_dir(env=env, home=home), runner=runner, env=env, which=which
        )
    return removed


def is_menu_entry_installed(
    *,
    env: Mapping[str, str] | None = None,
    home: str | None = None,
    platform: str | None = None,
) -> bool:
    if windows.is_windows(platform):
        return windows.is_shortcut_installed(env=env, home=home)
    target = desktop_file_path(env=env, home=home)
    try:
        return target.is_file() and target.stat().st_size > 0
    except OSError:
        return False
