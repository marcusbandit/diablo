import importlib.util
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_spec = importlib.util.spec_from_file_location("presence_terminal", Path(__file__).resolve().parents[1] / "presence" / "terminal.py")
terminal = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(terminal)

NASTY = "echo '$HOME' \"a  b\"\nX=1; echo $X %s %% \\\\ ; echo `echo tick` $(echo sub)\n# a comment\necho \"$X\" > out.txt"


class TestPalette(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.ini = self.dir / "foot.ini"

    def test_the_theme_is_read_through_its_include(self):
        (self.dir / "theme.conf").write_text("[colors-dark]\nbackground = 101112\nforeground = D0D1D2 # ink\nregular2=00FF00\nbright0 = 333333\nregular1 = nonsense\n")
        self.ini.write_text(f"# mine\ninclude = {self.dir}/theme.conf\n[main]\nfont = Example Mono:size=15, Other\n[colors-dark]\nalpha = 0.9\nregular2 = 11FF11\n")
        self.assertEqual(terminal.palette(self.ini), {
            "background": "#101112", "foreground": "#D0D1D2", "color2": "#11FF11", "color8": "#333333", "font": "Example Mono"})

    def test_a_light_theme_and_the_old_section_name(self):
        self.ini.write_text("initial-color-theme=light\n[colors]\nbackground=000000\n[colors-light]\nbackground=ffffff\n")
        self.assertEqual(terminal.palette(self.ini), {"background": "#ffffff"})
        self.ini.write_text("[colors]\nbackground=000000\n")
        self.assertEqual(terminal.palette(self.ini), {"background": "#000000"})

    def test_no_config_and_an_include_of_itself_are_harmless(self):
        self.assertEqual(terminal.palette(self.ini), {})
        self.ini.write_text(f"include={self.ini}\n")
        self.assertEqual(terminal.palette(self.ini), {})


class TestRun(unittest.TestCase):
    def run_it(self, code="ls", folder="~", unlocked=True, foot="/usr/bin/foot"):
        start = mock.Mock()
        with mock.patch.object(terminal, "unlocked", return_value=unlocked), mock.patch.object(terminal.shutil, "which", return_value=foot):
            return terminal.run(code, folder, start), start

    def test_the_code_is_one_untouched_argument(self):
        status, start = self.run_it(NASTY)
        argv = start.call_args.args[0]
        self.assertEqual((status, argv[-1], argv.count(NASTY)), (0, NASTY, 1))
        self.assertIn("--expand-environment=no", argv)
        self.assertIn(f"--working-directory={Path.home()}", argv)
        self.assertNotIn("shell", start.call_args.kwargs)

    def test_nothing_starts_when_it_should_not(self):
        for expected, how in ((terminal.LOCKED, {"unlocked": False}), (terminal.NO_FOLDER, {"folder": "/no/such/folder"}),
                              (terminal.NO_FOLDER, {"folder": "relative"}), (terminal.NO_TERMINAL, {"foot": None})):
            status, start = self.run_it(**how)
            self.assertEqual((status, start.called), (expected, False))

    def test_an_unknown_lock_state_counts_as_locked(self):
        from hub import lockguard

        for state, free in (("locked", False), ("unknown", False), ("unlocked", True)):
            with mock.patch.object(lockguard, "probe", return_value=state):
                self.assertIs(terminal.unlocked(), free)

    def test_the_shell_runs_every_line_in_order_and_stays_afterwards(self):
        with tempfile.TemporaryDirectory() as tmp:
            argv = terminal.command(NASTY + "\nexit 3", tmp)
            shell = argv[argv.index("sh"):]
            done = subprocess.run(shell, cwd=tmp, env={**os.environ, "SHELL": "/bin/bash", "HOME": tmp}, input="echo still here\n",
                                  capture_output=True, text=True, timeout=20, start_new_session=True)
            self.assertEqual(done.stdout.splitlines(), ["$HOME a  b", "1 %s %% \\", "tick sub", "still here"])
            self.assertEqual((Path(tmp) / "out.txt").read_text(), "1\n")


if __name__ == "__main__":
    unittest.main()
