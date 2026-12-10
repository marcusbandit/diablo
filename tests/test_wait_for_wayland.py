"""deploy/wait-for-wayland.sh holds diablo-presence back until the session's Wayland socket is known."""
import os
import socket
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "deploy" / "wait-for-wayland.sh"


class WaitForWaylandTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.bin = self.dir / "bin"
        self.bin.mkdir()
        self.runtime = self.dir / "run"
        self.runtime.mkdir()
        self.env_file = self.dir / "manager-env"
        self.env_file.write_text("PATH=/usr/bin\n")
        stub = self.bin / "systemctl"
        stub.write_text(f'#!/bin/sh\ncat "{self.env_file}"\n')
        stub.chmod(0o755)
        self.sockets = []

    def tearDown(self):
        for s in self.sockets:
            s.close()
        self.tmp.cleanup()

    def run_script(self, limit="1"):
        env = {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}", "XDG_RUNTIME_DIR": str(self.runtime)}
        return subprocess.run([str(SCRIPT), limit], env=env, capture_output=True, text=True, timeout=10)

    def listen(self, name):
        s = socket.socket(socket.AF_UNIX)
        s.bind(str(self.runtime / name))
        self.sockets.append(s)

    def test_returns_once_the_session_socket_is_known(self):
        self.listen("wayland-1")
        self.env_file.write_text("PATH=/usr/bin\nWAYLAND_DISPLAY=wayland-1\n")
        self.assertEqual(self.run_script().returncode, 0)

    def test_gives_up_when_no_session_was_imported(self):
        result = self.run_script()
        self.assertEqual(result.returncode, 1)
        self.assertIn("no Wayland session", result.stderr)

    def test_waits_for_the_socket_itself(self):
        self.env_file.write_text("WAYLAND_DISPLAY=wayland-1\n")
        self.assertEqual(self.run_script().returncode, 1)

    def test_presence_unit_waits_before_starting_quickshell(self):
        unit = (ROOT / "deploy" / "diablo-presence.service").read_text().splitlines()
        pre = next(i for i, line in enumerate(unit) if line.startswith("ExecStartPre=") and "wait-for-wayland.sh" in line)
        start = next(i for i, line in enumerate(unit) if line.startswith("ExecStart=/usr/bin/qs"))
        self.assertLess(pre, start)


if __name__ == "__main__":
    unittest.main()
