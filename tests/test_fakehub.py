import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class FakeHubStarts(unittest.TestCase):
    """The web app's browser check and the iPhone check run on web/dev/fakehub.py, but neither runs for a change to hub/ alone."""

    def test_it_starts_with_everything_it_seeds(self):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        with tempfile.TemporaryDirectory() as home, open(Path(home) / "log", "w+") as log:
            hub = subprocess.Popen(
                [sys.executable, "web/dev/fakehub.py", "--port", str(port), "--data", str(Path(home) / "data")],
                cwd=ROOT, env={**os.environ, "HOME": home}, stdout=log, stderr=subprocess.STDOUT)
            try:
                until = time.monotonic() + 90
                while not self.healthy(port):
                    if hub.poll() is not None or time.monotonic() > until:
                        log.seek(0)
                        self.fail("the fake hub did not start:\n" + log.read()[-3000:])
                    time.sleep(0.2)
            finally:
                hub.terminate()
                try:
                    hub.wait(15)
                except subprocess.TimeoutExpired:
                    hub.kill()
                    hub.wait()

    def healthy(self, port):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/health", timeout=2) as answer:
                return answer.status == 200
        except OSError:
            return False


if __name__ == "__main__":
    unittest.main()
