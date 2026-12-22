"""What the hub runs to reach his desktop, line by line, and what it answers when that fails."""

import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from hub import lockguard
from hub.parts.desktop import desktools, raphael

TASKS = "~/.local/state/diablo/tasks"
REACH = {"ConnectTimeout": "8", "BatchMode": "yes"}
OPEN = "false\n" + lockguard.MARK + "\nActive=yes\nLockedHint=no\n"
QUIET = subprocess.TimeoutExpired("ssh", 9)


def plain(argv, kwargs):
    """A call as its program, its ssh options by name, since their order says nothing, the rest, and how it is run."""
    argv, options, words = list(argv), {}, []
    program = argv.pop(0)
    while argv:
        word = argv.pop(0)
        if program in ("ssh", "scp") and word == "-o":
            name, _, value = argv.pop(0).partition("=")
            options[name] = value
        else:
            words.append(word)
    assert kwargs.pop("capture_output") is True and kwargs.pop("text") is True
    return program, options, words, kwargs


class Case(unittest.TestCase):
    def setUp(self):
        self.calls, self.answers = [], []
        for patch in (mock.patch("socket.gethostname", return_value="hubbox"), mock.patch("subprocess.run", self.run_),
                      mock.patch("hub.deskbox.host_name", return_value="deskbox"),
                      mock.patch("hub.deskbox.repo_path", return_value="Projects/diablo")):
            patch.start()
            self.addCleanup(patch.stop)

    def run_(self, argv, **kwargs):
        self.calls.append(plain(argv, kwargs))
        found = self.answers.pop(0) if self.answers else SimpleNamespace(returncode=0, stdout="", stderr="")
        if isinstance(found, Exception):
            raise found
        return found

    def after(self, *answers):
        self.answers = [SimpleNamespace(returncode=a, stdout="", stderr="no route\n") if isinstance(a, int) else a for a in answers]


class TestRaphael(Case):
    def ask(self, *answers):
        self.after(*answers)
        with mock.patch("time.time", return_value=1000.5):
            return raphael.start_task({"name": "tidy | the  shelf", "prompt": "Look at\nit's $HOME | twice"})

    def test_the_task_is_marked_and_written_to_him(self):
        self.assertEqual(self.ask(), "Raphael has the task as task-1000, it reports to this chat when finished")
        self.assertEqual(self.calls, [
            ("ssh", REACH, ["deskbox", f"mkdir -p {TASKS} && printf task > {TASKS}/task-1000.kind"], {"timeout": 15}),
            ("ssh", REACH, ["deskbox", "timeout 5 cat > $HOME/.local/state/diablo/raphael.in"],
             {"timeout": 20, "input": "task-1000|tidy the shelf|Look at it's $HOME twice\n"}),
        ])

    def test_what_he_says_when_the_desk_does_not_take_it(self):
        for answers, said, calls in (
            ((255,), "Raphael is not listening, deskbox refused the setup", 1),
            ((QUIET,), "Raphael is not listening, the dispatch timed out", 1),
            ((OSError("no ssh"),), "Raphael is not listening: no ssh", 1),
            ((0, 124), "Raphael is not listening, nothing was dispatched", 2),
            ((0, QUIET), "Raphael is not listening, the dispatch timed out", 2),
            ((0, OSError("no ssh")), "Raphael is not listening: no ssh", 2),
        ):
            with self.subTest(answers=answers):
                self.calls.clear()
                self.assertEqual(self.ask(*answers), said)
                self.assertEqual(len(self.calls), calls)

    def test_it_needs_a_desktop_in_the_fleet(self):
        with mock.patch("hub.fleet.by_role", return_value=""):
            self.assertEqual(self.ask(), "no desktop in DIABLO_FLEET for Raphael")
        self.assertEqual(self.calls, [])


class TestClips(Case):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.clip = Path(folder.name) / "a b.wav"
        self.clip.write_bytes(b"sound")
        patch = mock.patch("uuid.uuid4", return_value=SimpleNamespace(hex="0123456789abcdef"))
        patch.start()
        self.addCleanup(patch.stop)

    def play(self, *answers):
        self.after(*answers)
        return desktools.play_at_desk({"files": [str(self.clip), "/there/two.wav"]})

    def test_the_clips_go_over_and_are_played(self):
        self.assertEqual(self.play(0, 0, SimpleNamespace(returncode=0, stdout='{"ok": true, "seconds": 2}', stderr="")),
                         "playing 2 clips at the desk, 2.0 s in all; your spoken reply waits until they are over")
        folder = ".cache/diablo/clips/0123456789ab"
        self.assertEqual(self.calls, [
            ("ssh", REACH, ["deskbox", f"mkdir -p {folder}"], {"timeout": 20}),
            ("scp", REACH, ["-q", str(self.clip), f"deskbox:{folder}/00-a_b.wav"], {"timeout": 120}),
            ("ssh", REACH, ["deskbox", f"cd Projects/diablo && python3 -m voice.quiet clip '~/{folder}/00-a_b.wav' /there/two.wav"],
             {"timeout": 40}),
        ])

    def test_what_it_says_when_the_desk_does_not_take_them(self):
        for answers, said in (
            ((255,), "could not reach deskbox: no route"),
            ((QUIET,), f"could not copy the clips to deskbox: {QUIET}"),
            ((OSError("no ssh"),), "could not copy the clips to deskbox: no ssh"),
            ((0, 1), "could not copy a b.wav to deskbox: no route"),
            ((0, QUIET), f"could not copy the clips to deskbox: {QUIET}"),
            ((0, OSError("no scp")), "could not copy the clips to deskbox: no scp"),
            ((0, 0, QUIET), f"could not reach deskbox: {QUIET}"),
        ):
            with self.subTest(answers=answers):
                self.calls.clear()
                self.assertEqual(self.play(*answers), said)
                self.assertEqual(len(self.calls), len(answers))

    def test_nothing_is_copied_when_the_hub_runs_on_the_desktop(self):
        with mock.patch("socket.gethostname", return_value="deskbox"):
            self.play()
        self.assertEqual([(program, words[0]) for program, _, words, _ in self.calls], [("bash", "-c")])


class TestLock(Case):
    def probe(self, answer, **kwargs):
        self.after(answer)
        return lockguard.probe(run=self.run_, **kwargs)

    def test_the_lock_is_asked_with_one_line(self):
        self.assertEqual(self.probe(SimpleNamespace(returncode=0, stdout=OPEN)), "unlocked")
        self.assertEqual(self.probe(SimpleNamespace(returncode=1, stdout=OPEN), target="lapbox"), "unlocked")
        reach = {"BatchMode": "yes", "ConnectTimeout": "2"}
        self.assertEqual(self.calls, [("ssh", reach, ["deskbox", lockguard.PROBE], {"timeout": 4}),
                                      ("ssh", reach, ["lapbox", lockguard.PROBE], {"timeout": 4})])

    def test_the_box_itself_is_asked_without_ssh(self):
        self.assertEqual(self.probe(SimpleNamespace(returncode=0, stdout=OPEN), target="hubbox"), "unlocked")
        self.assertEqual(self.calls, [("bash", {}, ["-c", lockguard.PROBE], {"timeout": 4})])

    def test_a_box_that_does_not_answer_is_unknown(self):
        for answer in (SimpleNamespace(returncode=255, stdout=OPEN), QUIET, OSError("no ssh")):
            with self.subTest(answer=answer):
                self.assertEqual(self.probe(answer), "unknown")


class TestOneWayIn(unittest.TestCase):
    ELSEWHERE = {"backup.py", "private.py", "parts/fleet/remote.py", "parts/t3/t3link.py", "parts/browser/setup.py", "parts/selftest/selftest.py"}

    def test_one_module_reaches_the_desktop_itself(self):
        """The rest that names ssh or scp talks to any machine of the fleet, not to his desk."""
        hub = Path(lockguard.__file__).parent
        found = {str(path.relative_to(hub)) for path in hub.rglob("*.py") if re.search(r"""\[["'](ssh|scp)["'],""", path.read_text())}
        self.assertEqual(found, self.ELSEWHERE | {"deskshell.py"})


if __name__ == "__main__":
    unittest.main()
