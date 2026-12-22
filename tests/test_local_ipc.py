"""The mailboxes between the processes of one box: the socket, the named pipe beside it, and either end being older."""

import os
import queue
import stat
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from voice import platform
from voice.platform import mailbox


class LocalIpc(unittest.TestCase):
    def setUp(self):
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.path = Path(room.name) / "think.in"
        self.lines = queue.Queue()

    def listen(self):
        platform.ipc().listen(self.path, self.lines)
        self.wait_for(self.socket_answers)

    def wait_for(self, there):
        for _ in range(500):
            if there():
                return
            time.sleep(0.01)
        self.fail("nobody listens")

    def socket_answers(self):
        with mailbox.socket.socket(mailbox.socket.AF_UNIX) as link:
            return link.connect_ex(str(mailbox.socket_path(self.path))) == 0

    def pipe_answers(self):
        try:
            mailbox.reach(self.path).close()
        except OSError:
            return False
        return True

    def take(self):
        return self.lines.get(timeout=5)

    def test_a_line_goes_over_the_socket(self):
        self.listen()
        with mock.patch.object(mailbox.os, "open", side_effect=AssertionError("the pipe was used")):
            with platform.ipc().reach(self.path) as there:
                there.line("task-1|sweep|clean the crypt\n")
                there.line("task-2|sweep|og på dansk")
        self.assertEqual([self.take(), self.take()], ["task-1|sweep|clean the crypt", "task-2|sweep|og på dansk"])

    def test_the_hub_still_writes_to_the_pipe(self):
        self.listen()
        subprocess.run(["sh", "-c", 'timeout 5 cat > "$1"', "sh", str(self.path)], input=b"task-3|sweep|over ssh\n\n",
                       check=True, timeout=10)
        self.assertEqual(self.take(), "task-3|sweep|over ssh")
        self.assertTrue(self.lines.empty())

    def test_a_new_writer_reaches_an_older_listener(self):
        os.mkfifo(self.path)
        fd = os.open(self.path, os.O_RDWR | os.O_NONBLOCK)
        self.addCleanup(os.close, fd)
        with platform.ipc().reach(self.path) as there:
            there.line("task-4|sweep|by the pipe")
        self.assertEqual(os.read(fd, 4096), b"task-4|sweep|by the pipe\n")

    def test_a_socket_left_by_a_dead_listener_is_no_listener(self):
        left = mailbox.socket.socket(mailbox.socket.AF_UNIX)
        left.bind(str(mailbox.socket_path(self.path)))
        left.close()
        os.mkfifo(self.path)
        with self.assertRaises(OSError) as raised:
            platform.ipc().reach(self.path)
        self.assertEqual(raised.exception.errno, 6)
        self.listen()

    def test_only_he_may_write_to_the_socket(self):
        self.listen()
        self.assertEqual(stat.S_IMODE(mailbox.socket_path(self.path).stat().st_mode), 0o600)

    def test_a_long_line_arrives_whole(self):
        self.listen()
        long = "x" * 300_000
        with platform.ipc().reach(self.path) as there:
            there.line(long)
        self.assertEqual(self.take(), long)

    def test_a_folder_with_too_long_a_name_keeps_the_pipe(self):
        self.path = self.path.parent / ("deep" * 40) / "think.in"
        self.path.parent.mkdir()
        with self.assertLogs("diablo.platform", "WARNING"):
            platform.ipc().listen(self.path, self.lines)
            self.wait_for(self.pipe_answers)
            with platform.ipc().reach(self.path) as there:
                there.line("task-5|sweep|deep down")
            self.assertEqual(self.take(), "task-5|sweep|deep down")


if __name__ == "__main__":
    unittest.main()
