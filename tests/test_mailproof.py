"""What Gmail wrote about a sender, over a stand-in for its server."""

import os
import ssl
import sys
import tempfile
import traceback
import unittest
from email.utils import parseaddr
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub.parts.mail import mailproof

CONFIG = """
[accounts.home]
email = "alex@example.com"
backend.type = "imap"
backend.host = "imap.example.com"
backend.login = "alex@example.com"
backend.auth.type = "password"
backend.auth.cmd = "echo example-password"

[accounts.other]
backend.type = "imap"
backend.host = "imap.example.com"
backend.login = "alex@example.org"
backend.auth.type = "oauth2"
"""


class Server:
    """An IMAP server with one mail, which hangs up as often as down says."""

    def __init__(self, head, down=0):
        self.head, self.down, self.asked = head, down, []

    def __call__(self, host, port, ssl_context, timeout):
        self.checks = ssl_context.check_hostname and ssl_context.verify_mode == ssl.CERT_REQUIRED
        if self.down:
            self.down -= 1
            raise OSError("no route")
        self.asked.append((host, port))
        return self

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def login(self, *who):
        self.asked.append(who)

    def select(self, folder, readonly=False):
        self.asked.append((folder, readonly))

    def uid(self, *what):
        self.asked.append(what)
        return "OK", [(b"1 (UID 7 BODY[HEADER.FIELDS (AUTHENTICATION-RESULTS)] {9}", self.head), b")"] if self.head is not None else [None]


class ProofCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "config.toml"
        path.write_text(CONFIG)
        env = mock.patch.dict(os.environ, {"HIMALAYA_CONFIG": str(path)})
        env.start()
        self.addCleanup(env.stop)

    def results(self, server, account="home", folder=""):
        with mock.patch.object(mailproof.imaplib, "IMAP4_SSL", server):
            return mailproof.results(account, "7", folder)

    def test_the_topmost_header_is_taken_and_the_mail_stays_unread(self):
        server = Server(b"Authentication-Results: mx.google.com;\r\n       dmarc=fail header.from=example.com\r\n"
                        b"Authentication-Results: mx.google.com; dmarc=pass header.from=example.com\r\nFrom: Robin <robin@example.com>\r\n\r\n")
        self.assertEqual(self.results(server), {"from": '"Robin" <robin@example.com>', "authentication-results": "mx.google.com; dmarc=fail header.from=example.com"})
        self.assertTrue(server.checks)
        self.assertEqual(server.asked, [("imap.example.com", 993), ("alex@example.com", "example-password"), ('"INBOX"', True),
                                        ("FETCH", "7", "(BODY.PEEK[HEADER.FIELDS (FROM Authentication-Results)])")])

    def test_a_mail_without_one_has_nothing(self):
        self.assertEqual(self.results(Server(b"\r\n")), {"authentication-results": ""})
        self.assertEqual(self.results(Server(b"From: robin@example.com\r\n\r\n")), {"from": "robin@example.com", "authentication-results": ""})

    def test_an_account_that_signs_in_another_way_has_nothing(self):
        for account in ("other", "none"):
            with self.assertLogs(mailproof.log, "WARNING"):
                self.assertEqual(self.results(Server(b"\r\n"), account), {"authentication-results": ""})

    def test_a_server_that_hangs_up_is_asked_again_and_then_it_is_an_error(self):
        head = b"Authentication-Results: mx.google.com; dmarc=pass header.from=example.com\r\n\r\n"
        self.assertTrue(self.results(Server(head, down=2)))
        for server in (Server(head, down=3), Server(None)):
            with self.assertRaises(OSError):
                self.results(server)

    def test_a_mail_has_one_sender_or_none(self):
        passed = b"Authentication-Results: mx.google.com; dmarc=pass header.from=example.com\r\n"
        for line in (b"From: a@example.com\r\nFrom: b@example.com", b"From: a@example.com, b@example.com", b"From: a@example.com <b@example.com> <c@example.com>",
                     b"From: Friends: a@example.com, b@example.com;", b"From: nobody", b"X: y"):
            found = self.results(Server(passed + line + b"\r\n\r\n"))
            self.assertEqual(found["authentication-results"], "", line)
            self.assertNotIn("from", found, line)

    def test_a_name_is_only_a_name(self):
        for name in (b"=?utf-8?q?Robin_=3Cpeer=40example=2Ecom=3E=0AX-Foo=3A?=", b"=?utf-8?q?peer=40example=2Ecom=0A=0A?=", b'"peer@example.com" ', b"=?nope?q?x?="):
            found = self.results(Server(b"From: " + name + b" <robin@example.com>\r\n\r\n"))["from"]
            self.assertEqual(parseaddr(found)[1], "robin@example.com", name)
            self.assertNotIn("\n", found)

    def test_a_password_that_cannot_be_read_is_told_without_its_command(self):
        for auth in ({"type": "password", "cmd": "echo example-password; false"}, {"type": "password", "cmd": ["no-such-tool", "example-password"]}):
            with self.assertRaises(OSError) as raised:
                mailproof.secret(auth)
            self.assertNotIn("example-password", "".join(traceback.format_exception(raised.exception)).partition("OSError:")[2])
            self.assertTrue(raised.exception.__suppress_context__)

    def test_a_folder_is_named_the_way_imap_writes_it(self):
        self.assertEqual(mailproof.named("[Gmail]/U\u00f8nsket"), '"[Gmail]/U&APg-nsket"')
        self.assertEqual(mailproof.named("Tea & cake"), '"Tea &- cake"')


if __name__ == "__main__":
    unittest.main()
