"""Tests for the Windows-only helpers (arc_conditions.windows)."""

from __future__ import annotations

import base64
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from arc_conditions import desktop, windows


class WindowsPathTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.env = {"APPDATA": str(self.root / "Roaming")}
        self.home = str(self.root / "home")

    def test_start_menu_paths_use_appdata(self):
        programs = windows.start_menu_programs(env=self.env, home=self.home)
        self.assertEqual(
            programs,
            self.root
            / "Roaming"
            / "Microsoft"
            / "Windows"
            / "Start Menu"
            / "Programs",
        )
        fallback = windows.start_menu_programs(env={}, home=self.home)
        self.assertEqual(
            fallback,
            self.root
            / "home"
            / "AppData"
            / "Roaming"
            / "Microsoft"
            / "Windows"
            / "Start Menu"
            / "Programs",
        )
        self.assertEqual(
            windows.shortcut_path(env=self.env, home=self.home),
            programs / "Arc Raiders Conditions.lnk",
        )

    def test_icon_source_prefers_packaging_ico(self):
        icon = windows.icon_source()
        self.assertEqual(icon.name, "icon.ico")
        self.assertTrue(icon.exists())
        icon_from_root = windows.icon_source(windows.default_root())
        self.assertEqual(icon_from_root.parts[-3:], ("packaging", "windows", "icon.ico"))

    def test_exec_command_from_source_uses_pythonw_when_present(self):
        fake_bin = self.root / "bin"
        fake_bin.mkdir()
        python = fake_bin / "python.exe"
        python.write_bytes(b"")
        pythonw = fake_bin / "pythonw.exe"
        pythonw.write_bytes(b"")
        with mock.patch.object(windows.sys, "executable", str(python)):
            command = windows.exec_command(self.root)
        self.assertEqual(command, [str(pythonw), str(self.root / "main.py")])

    def test_pythonw_executable_falls_back_to_python(self):
        python = self.root / "python.exe"
        python.write_bytes(b"")
        with mock.patch.object(windows.sys, "executable", str(python)):
            self.assertEqual(windows.pythonw_executable(), str(python))

    def test_exec_command_frozen_uses_the_exe(self):
        exe = self.root / "ArcRaidersConditions.exe"
        exe.write_bytes(b"")
        with mock.patch.object(windows, "is_frozen", return_value=True), mock.patch.object(
            windows.sys, "executable", str(exe)
        ):
            self.assertEqual(windows.exec_command(None), [str(exe.resolve())])

    def test_shortcut_script_quotes_values(self):
        script = windows.shortcut_script(
            self.root / "O'Brien.lnk",
            "C:\\Program Files\\Python\\pythonw.exe",
            '"C:\\my app\\main.py"',
            "C:\\my app",
            "C:\\my app\\icon.ico",
            "It's a test",
        )
        self.assertIn("New-Object -ComObject WScript.Shell", script)
        self.assertIn("CreateShortcut('", script)
        self.assertIn("O''Brien.lnk", script)
        self.assertIn("It''s a test", script)
        self.assertIn(
            "$sc.TargetPath = 'C:\\Program Files\\Python\\pythonw.exe'", script
        )
        self.assertIn('$sc.Arguments = \'"C:\\my app\\main.py"\'', script)
        self.assertIn("$sc.IconLocation = 'C:\\my app\\icon.ico'", script)
        self.assertTrue(script.endswith("$sc.Save()"))
        self.assertEqual(windows.ps_quote("a'b"), "'a''b'")

    def test_configure_process_is_noop_off_windows(self):
        with mock.patch.object(windows, "is_windows", return_value=False):
            windows.configure_process()

    def test_powershell_command_encodes_the_script(self):
        quoted_path = chr(34) + "C:" + chr(92) + "my app" + chr(92) + "main.py" + chr(34)
        script = "$sc.Arguments = '" + quoted_path + "'; $sc.Save()"
        command = windows.powershell_command(script)
        self.assertEqual(command[0], "powershell")
        self.assertIn("-EncodedCommand", command)
        encoded = command[command.index("-EncodedCommand") + 1]
        decoded = base64.b64decode(encoded).decode("utf-16-le")
        self.assertEqual(decoded, script)
        with mock.patch.object(windows.subprocess, "run") as run:
            windows.run_script(script)
        run.assert_called_once()
        called = run.call_args.args[0]
        self.assertEqual(
            base64.b64decode(called[called.index("-EncodedCommand") + 1]).decode(
                "utf-16-le"
            ),
            script,
        )


class WindowsInstallTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.env = {"APPDATA": str(self.root / "Roaming")}
        self.home = str(self.root / "home")
        self.scripts: list[str] = []

    def runner(self, script: str) -> None:
        self.scripts.append(script)
        target = windows.shortcut_path(env=self.env, home=self.home)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"fake shortcut")

    def test_install_creates_shortcut_and_reports_path(self):
        written = windows.install_shortcut(
            env=self.env, home=self.home, root=self.root, runner=self.runner
        )
        target = windows.shortcut_path(env=self.env, home=self.home)
        self.assertEqual(written, [target])
        self.assertTrue(windows.is_shortcut_installed(env=self.env, home=self.home))
        self.assertEqual(len(self.scripts), 1)
        self.assertIn(str(self.root / "main.py"), self.scripts[0])
        self.assertIn("CreateShortcut", self.scripts[0])
        removed = windows.uninstall_shortcut(env=self.env, home=self.home)
        self.assertEqual(removed, [target])
        self.assertFalse(windows.is_shortcut_installed(env=self.env, home=self.home))
        self.assertEqual(windows.uninstall_shortcut(env=self.env, home=self.home), [])

    def test_install_raises_when_shortcut_missing(self):
        with self.assertRaises(OSError):
            windows.install_shortcut(
                env=self.env, home=self.home, root=self.root, runner=lambda script: None
            )

    def test_runner_failure_becomes_oserror(self):
        def failing(script: str) -> None:
            raise OSError("powershell missing")

        with self.assertRaises(OSError):
            windows.install_shortcut(
                env=self.env, home=self.home, root=self.root, runner=failing
            )

    def test_desktop_dispatch_routes_windows_platform(self):
        written = desktop.install_menu_entry(
            env=self.env,
            home=self.home,
            root=self.root,
            refresh=False,
            runner=self.runner,
            platform="win32",
        )
        target = windows.shortcut_path(env=self.env, home=self.home)
        self.assertEqual(written, [target])
        self.assertTrue(
            desktop.is_menu_entry_installed(
                env=self.env, home=self.home, platform="win32"
            )
        )
        self.assertEqual(
            desktop.uninstall_menu_entry(
                env=self.env, home=self.home, platform="win32"
            ),
            [target],
        )
        self.assertFalse(
            desktop.is_menu_entry_installed(
                env=self.env, home=self.home, platform="win32"
            )
        )


if __name__ == "__main__":
    unittest.main()
