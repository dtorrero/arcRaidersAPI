"""Tests for the KDE/GNOME menu-entry installer (arc_conditions.desktop)."""

from __future__ import annotations

import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import main
from arc_conditions import desktop


class DesktopEntryTests(unittest.TestCase):
    def test_desktop_entry_contains_expected_keys(self):
        entry = desktop.desktop_entry(["/usr/bin/python3", "/opt/app/main.py"], "/opt/app")
        lines = entry.splitlines()
        self.assertEqual(lines[0], "[Desktop Entry]")
        self.assertIn("Type=Application", lines)
        self.assertIn("Name=Arc Raiders Conditions", lines)
        self.assertIn("Exec=/usr/bin/python3 /opt/app/main.py", lines)
        self.assertIn("Path=/opt/app", lines)
        self.assertIn("Icon=arcraiders-conditions", lines)
        self.assertIn("Terminal=false", lines)
        self.assertIn("StartupWMClass=arcraiders-conditions", lines)
        self.assertIn("Categories=Game;", lines)
        self.assertTrue(entry.endswith("\n"))
        for line in lines[1:]:
            self.assertIn("=", line)

    def test_exec_quoting(self):
        self.assertEqual(desktop.quote_exec_arg("/opt/plain/main.py"), "/opt/plain/main.py")
        self.assertEqual(desktop.quote_exec_arg("/opt/my app/main.py"), '"/opt/my app/main.py"')
        self.assertEqual(desktop.quote_exec_arg('a"b'), '"a\\"b"')
        self.assertEqual(desktop.quote_exec_arg("a$b"), '"a\\$b"')
        self.assertEqual(desktop.quote_exec_arg("a\\b"), '"a\\\\b"')
        entry = desktop.desktop_entry(["/usr/bin/python3", "/opt/my app/main.py"], "/opt/my app")
        self.assertIn('Exec=/usr/bin/python3 "/opt/my app/main.py"', entry)

    def test_default_exec_command_uses_absolute_paths(self):
        command = desktop.default_exec_command("/opt/app")
        self.assertEqual(Path(command[1]), Path("/opt/app") / "main.py")
        self.assertTrue(command[0])


class InstallTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.env = {
            "XDG_DATA_HOME": str(self.root / "share"),
            "APPDATA": str(self.root / "roaming"),
        }
        self.home = str(self.root / "home")
        self.commands: list[list[str]] = []

    def runner(self, command):
        self.commands.append(list(command))

    def test_paths_follow_xdg_data_home(self):
        self.assertEqual(
            desktop.desktop_file_path(env=self.env, home=self.home),
            self.root / "share" / "applications" / "arcraiders-conditions.desktop",
        )
        self.assertEqual(
            desktop.icon_path(env=self.env, home=self.home),
            self.root
            / "share"
            / "icons"
            / "hicolor"
            / "64x64"
            / "apps"
            / "arcraiders-conditions.png",
        )
        fallback = desktop.applications_dir(env={}, home=self.home)
        self.assertEqual(fallback, self.root / "home" / ".local" / "share" / "applications")

    def test_install_writes_desktop_file_and_icon(self):
        written = desktop.install_menu_entry(
            env=self.env, home=self.home, refresh=False, platform="linux"
        )
        target_desktop = desktop.desktop_file_path(env=self.env, home=self.home)
        target_icon = desktop.icon_path(env=self.env, home=self.home)
        self.assertEqual(written, [target_desktop, target_icon])
        self.assertTrue(
            desktop.is_menu_entry_installed(env=self.env, home=self.home, platform="linux")
        )
        text = target_desktop.read_text(encoding="utf-8")
        self.assertIn("Exec=", text)
        exec_main = desktop.quote_exec_arg(str(desktop.project_root() / "main.py"))
        self.assertIn(exec_main, text)
        self.assertIn("Icon=arcraiders-conditions", text)
        self.assertTrue(target_icon.read_bytes().startswith(b"\x89PNG"))
        self.assertEqual(self.commands, [])

    def test_install_refreshes_menu_caches(self):
        installed = desktop.install_menu_entry(
            env=self.env,
            home=self.home,
            platform="linux",
            runner=self.runner,
            which=lambda tool: (
                "/usr/bin/" + tool
                if tool in ("kbuildsycoca6", "update-desktop-database")
                else None
            ),
        )
        self.assertEqual(len(installed), 2)
        self.assertIn(["kbuildsycoca6", "--noincremental"], self.commands)
        self.assertEqual(self.commands[1][0], "update-desktop-database")
        self.assertEqual(
            self.commands[1][1],
            str(desktop.applications_dir(env=self.env, home=self.home)),
        )

    def test_refresh_skips_missing_tools(self):
        commands = desktop.refresh_menu_caches(
            applications=self.root / "apps",
            runner=self.runner,
            which=lambda tool: None,
        )
        self.assertEqual(commands, [])
        self.assertEqual(self.commands, [])

    def test_uninstall_removes_files_and_is_idempotent(self):
        desktop.install_menu_entry(
            env=self.env, home=self.home, refresh=False, platform="linux"
        )
        removed = desktop.uninstall_menu_entry(
            env=self.env,
            home=self.home,
            runner=self.runner,
            which=lambda tool: None,
            platform="linux",
        )
        self.assertEqual(len(removed), 2)
        self.assertFalse(
            desktop.is_menu_entry_installed(env=self.env, home=self.home, platform="linux")
        )
        self.assertEqual(
            desktop.uninstall_menu_entry(
                env=self.env, home=self.home, refresh=False, platform="linux"
            ),
            [],
        )

    def test_cli_flags_install_and_uninstall(self):
        with mock.patch.dict(
            os.environ,
            {
                "XDG_DATA_HOME": self.env["XDG_DATA_HOME"],
                "APPDATA": self.env["APPDATA"],
            },
        ), mock.patch.object(desktop, "_run_quiet"), contextlib.redirect_stdout(
            io.StringIO()
        ):
            self.assertEqual(main.main(["--install-menu-entry"]), 0)
            self.assertTrue(desktop.is_menu_entry_installed(env=self.env, home=self.home))
            self.assertEqual(main.main(["--uninstall-menu-entry"]), 0)
            self.assertFalse(desktop.is_menu_entry_installed(env=self.env, home=self.home))

    def test_cli_launch_does_not_install_anything(self):
        with mock.patch.dict(os.environ, {"XDG_DATA_HOME": self.env["XDG_DATA_HOME"]}), mock.patch(
            "arc_conditions.ui.main"
        ) as run_app:
            self.assertEqual(main.main([]), 0)
            run_app.assert_called_once_with()
        self.assertFalse(desktop.is_menu_entry_installed(env=self.env, home=self.home))


if __name__ == "__main__":
    unittest.main()
