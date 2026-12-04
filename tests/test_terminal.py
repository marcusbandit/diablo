import importlib.util
import os
import pty
import select
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

_spec = importlib.util.spec_from_file_location("presence_terminal", Path(__file__).resolve().parents[1] / "presence" / "terminal.py")
terminal = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(terminal)

NASTY = "echo '$HOME' \"a  b\"\nX=1; echo $X %s %% \\\\ ; echo `echo tick` $(echo sub)\n# a comment\necho \"$X\" > out.txt"
COLORS = {"color2": "#00ff00"}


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


class TestStart(unittest.TestCase):
    def open_it(self, code="ls", folder="~", unlocked=True, foot="/usr/bin/foot", ended=None):
        start = mock.Mock()
        start.return_value.wait.side_effect = [ended] if ended is not None else subprocess.TimeoutExpired("foot", 1)
        with mock.patch.object(terminal, "unlocked", return_value=unlocked), mock.patch.object(terminal.shutil, "which", return_value=foot):
            return terminal.open_window(code, "bash", folder, start), start

    def test_the_code_is_one_untouched_argument(self):
        status, start = self.open_it(NASTY)
        argv = start.call_args.args[0]
        self.assertEqual((status, argv[-2:], argv.count(NASTY)), (0, ["bash", NASTY], 1))
        self.assertIn("--expand-environment=no", argv)
        self.assertIn(f"--working-directory={Path.home()}", argv)

    def test_nothing_starts_when_it_should_not(self):
        for expected, how in ((terminal.LOCKED, {"unlocked": False}), (terminal.NO_FOLDER, {"folder": "/no/such/folder"}),
                              (terminal.NO_FOLDER, {"folder": "relative"}), (terminal.NO_TERMINAL, {"foot": None})):
            status, start = self.open_it(**how)
            self.assertEqual((status, start.called), (expected, False))
        self.assertEqual(self.open_it(ended=1)[0], terminal.NO_TERMINAL)

    def test_an_unknown_lock_state_counts_as_locked(self):
        from hub import lockguard

        for state, free in (("locked", False), ("unknown", False), ("unlocked", True)):
            with mock.patch.object(lockguard, "probe", return_value=state):
                self.assertIs(terminal.unlocked(), free)

    def test_the_window_keeps_a_prompt_after_every_kind_of_ending(self):
        """On a real terminal of its own, as foot gives it, with each shell the box has."""
        for shell in filter(shutil.which, ("bash", "zsh")):
            for code in ("ls -d /", "exit 3", "false", "kill -INT $$"):
                with self.subTest(shell=shell, code=code), tempfile.TemporaryDirectory() as home:
                    (Path(home) / ".zshrc").write_text("")
                    argv = terminal.window(code, "bash", home)
                    pid, tty = pty.fork()
                    if pid == 0:
                        os.execvpe("sh", argv[argv.index("sh"):], {**os.environ, "HOME": home, "ZDOTDIR": home, "SHELL": shutil.which(shell)})
                    os.write(tty, b"echo still $((40 + 2))\nexit\n")
                    seen = b""
                    while b"still 42" not in seen and select.select([tty], [], [], 10)[0]:
                        try:
                            seen += os.read(tty, 4096)
                        except OSError:
                            break
                    os.close(tty)
                    os.waitpid(pid, 0)
                    self.assertIn(b"still 42", seen)


class TestRun(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.addCleanup(signal.signal, signal.SIGTERM, signal.getsignal(signal.SIGTERM))

    def run_it(self, code, language="bash", unlocked=True, folder=None):
        events = []
        with mock.patch.object(terminal, "unlocked", return_value=unlocked), mock.patch.object(terminal, "palette", return_value=COLORS), \
                mock.patch.dict(os.environ, {"HOME": str(self.dir), "ZDOTDIR": str(self.dir), "SHELL": "/bin/bash"}):
            terminal.run(code, language, folder or str(self.dir), 80, lambda *_: [], events.append)
        rows = {}
        for event in events[:-1]:
            rows = {n: row for n, row in rows.items() if event["first"] <= n < event["from"]}
            rows.update({event["from"] + i: row for i, row in enumerate(event["rows"])})
        return [rows[n] for n in sorted(rows)], events[-1]["end"]

    def test_every_line_runs_in_order_exactly_as_written(self):
        rows, end = self.run_it(NASTY)
        self.assertEqual((rows, end), (["$HOME a  b", "1 %s %% \\", "tick sub"], "done"))
        self.assertEqual((self.dir / "out.txt").read_text(), "1\n")

    def test_bash_code_runs_in_bash(self):
        self.assertEqual(self.run_it("a=(x y); echo ${a[0]} --include=*.none")[0], ["x --include=*.none"])

    def test_colours_come_through_and_a_failure_says_so(self):
        rows, end = self.run_it("test -t 1 && printf '\\033[32mok\\033[0m <b>\\n'; exit 3")
        self.assertEqual((rows, end), (['<span style="color:#00ff00">ok</span> &lt;b&gt;'], "failed"))

    def test_a_command_that_needs_a_terminal_never_hangs(self):
        for code, ends in (("printf '\\033[?1049h'; sleep 30", "terminal"), ("stty -icanon <&1; sleep 30", "terminal"),
                           ("read x </dev/tty", "failed"), ("read x", "failed")):
            self.assertEqual(self.run_it(code)[1], ends, code)

    def test_blank_lines_and_progress_land_on_their_own_rows(self):
        code = "echo a; sleep 0.15; echo; sleep 0.15; echo b; for i in 1 2 3; do printf \"\\r$i%%\"; sleep 0.1; done; echo"
        self.assertEqual(self.run_it(code), (["a", "", "b", "3%"], "done"))

    def test_what_it_leaves_writing_is_still_followed(self):
        self.assertEqual(self.run_it("(sleep 0.5; echo late) & echo now"), (["now", "late"], "done"))

    def test_a_card_that_went_away_takes_the_command_with_it(self):
        with mock.patch.object(terminal, "unlocked", return_value=True), self.assertRaises(BrokenPipeError):
            terminal.run("echo $$ > pid; echo hi; sleep 49", "bash", str(self.dir), 80, lambda *_: [], mock.Mock(side_effect=BrokenPipeError))
        state = Path(f"/proc/{int((self.dir / 'pid').read_text())}/stat")
        self.assertTrue(not state.exists() or state.read_text().rsplit(")", 1)[1].split()[0] == "Z")

    def test_stop_ends_everything_it_started(self):
        threading.Timer(0.8, os.kill, (os.getpid(), signal.SIGTERM)).start()
        rows, end = self.run_it("sleep 47 & echo $!; sleep 48")
        self.assertEqual(end, "stopped")
        time.sleep(0.2)
        state = Path(f"/proc/{int(rows[0])}/stat")
        self.assertTrue(not state.exists() or state.read_text().rsplit(")", 1)[1].split()[0] == "Z")

    def test_nothing_runs_on_a_locked_screen_or_in_a_missing_folder(self):
        self.assertEqual(self.run_it("touch ran", unlocked=False), ([], "failed"))
        self.assertEqual(self.run_it("touch ran", folder="/no/such/folder"), ([], "failed"))
        self.assertFalse((self.dir / "ran").exists())


class TestScreen(unittest.TestCase):
    def rows(self, *parts):
        screen = terminal.Screen(COLORS)
        for part in parts:
            screen.feed(part)
        return [row for row in screen.changes()["rows"] if row]

    def test_returns_erases_and_cursor_moves_redraw_rows(self):
        self.assertEqual(self.rows("10%\r20%\r\x1b[Kdone\r\n"), ["done"])
        self.assertEqual(self.rows("a\r\nb\r\n\x1b[2A\x1b[2KA\r\n"), ["A", "b"])

    def test_a_long_line_wraps_at_the_width_it_was_given(self):
        self.assertEqual(self.rows("x" * 200), ["x" * 80, "x" * 80, "x" * 40])

    def test_a_sequence_cut_in_two_is_still_one(self):
        self.assertEqual(self.rows("\x1b[3", "2mhi\x1b", "[0m"), ['<span style="color:#00ff00">hi</span>'])
        self.assertEqual(self.rows("\x1b]0;title", "\x07x"), ["x"])

    def test_wide_palettes(self):
        self.assertIn("#ff0000", self.rows("\x1b[38;5;196mx")[0])
        self.assertIn("#010203", self.rows("\x1b[48;2;1;2;3mx")[0])

    def test_only_the_newest_rows_are_kept(self):
        screen = terminal.Screen()
        screen.feed("".join(f"{n}\r\n" for n in range(5000)))
        got = screen.changes()
        self.assertEqual((got["first"], got["rows"][-2:], len(got["rows"])), (5001 - terminal.KEEP_ROWS, ["4999", ""], terminal.KEEP_ROWS))
        self.assertIsNone(screen.changes())


if __name__ == "__main__":
    unittest.main()
