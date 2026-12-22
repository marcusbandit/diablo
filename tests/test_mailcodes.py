"""The one path that tells a code from mail (hub/parts/mailcodes/mailcodes.py): fast, once, from every inbox, mail left unread."""

import asyncio
import sys
import time
from email.utils import formatdate
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import settings
from hub.parts.mail import mailbox, mailnews
from hub.parts.mailcodes import mailcodes
from tests.test_mailbox import SPAM
from tests.test_mailnews import NewsCase

CODE_BODY = "Hi,\n\nYour verification code is:\n\n482913\n\nIt expires in 10 minutes.\nhttps://service.example/a/771203"


class CodeCase(NewsCase):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(mailcodes, "on", return_value=True)
        patch.start()
        self.addCleanup(patch.stop)
        settings.set_setting("mail.codes.max_age_min", str(10 ** 9))
        self.reads = []
        real = self.inbox.__call__

        def spy(*args, stdin=None, timeout=90):
            self.reads.append(args)
            return real(*args, stdin=stdin, timeout=timeout)

        patch = mock.patch.object(mailbox, "himalaya", side_effect=spy)
        patch.start()
        self.addCleanup(patch.stop)

    def code_mail(self, uid, account="home", msgid=None, folder="", subject="Your sign-in code", body=CODE_BODY,
                  summary="A sign-in code for Example Service", important=False, extra=""):
        self.inbox.add(account, uid, "Example Service <noreply@service.example>", subject, body=body, msgid=msgid,
                       folder=folder, extra=extra)
        self.verdicts[subject] = {"category": "codes", "important": important, "summary": summary}

    def fast(self):
        self.go(mailcodes.tick())

    def start(self):
        self.baseline()
        self.fast()
        self.calls.clear()


class TestFastPath(CodeCase):
    def test_a_code_is_told_by_the_fast_loop_before_any_sorting(self):
        self.start()
        self.code_mail(2)
        self.fast()
        self.assertEqual(len(self.pushes), 1)
        self.assertIn("<b>Code</b> 482913", self.pushes[0])
        self.assertEqual(self.cards[0]["code"], "482913")
        self.assertEqual(self.cards[0]["from"], "Example Service")
        self.assertEqual(self.calls, [], "the model sorter was never asked")

    def test_every_read_keeps_the_mail_unread(self):
        self.start()
        self.code_mail(2)
        self.fast()
        self.poll()
        reads = [args for args in self.reads if args[:2] == ("message", "read")]
        self.assertTrue(reads)
        self.assertTrue(all("--preview" in args for args in reads))
        self.assertFalse([args for args in self.reads if args[0] == "flag"])

    def test_the_first_look_only_notes_where_each_inbox_stands(self):
        self.baseline()
        self.code_mail(2)
        self.fast()
        self.assertEqual(self.pushes, [])
        self.code_mail(3, subject="Another code")
        self.fast()
        self.assertEqual(len(self.pushes), 1)

    def test_both_inboxes_are_read(self):
        self.start()
        self.code_mail(2, account="work", msgid="<w2@service.example>")
        self.code_mail(5, account="home", msgid="<h5@service.example>", subject="Home code",
                       body="Your code is: 551234")
        self.fast()
        self.assertEqual(len(self.pushes), 2)
        self.assertEqual({card["code"] for card in self.cards}, {"482913", "551234"})
        self.assertEqual({card["account"] for card in self.cards}, {"alex@example.com", "alex@work.example"})

    def test_a_mail_with_no_code_is_never_told_as_one(self):
        self.start()
        self.code_mail(2, subject="Verify your email", body="Click to verify: https://service.example/v/839201?t=5512")
        self.fast()
        self.assertEqual(self.pushes, [])

    def test_a_booking_pin_is_not_a_login_code(self):
        self.start()
        self.code_mail(2, subject="Your booking is confirmed", body="Confirmation: 1234500000\nPIN: 4821 (Confidential)\n"
                       "Your booking at Example Studio is confirmed. Check-in: Fri 12 Mar")
        self.fast()
        self.assertEqual(self.pushes, [])

    def test_a_stale_code_stays_quiet(self):
        settings.set_setting("mail.codes.max_age_min", "30")
        self.start()
        self.code_mail(2)
        self.fast()
        self.assertEqual(self.pushes, [], "the fixture's Date is weeks old")
        self.code_mail(3, subject="Fresh code")
        with mock.patch.object(mailcodes, "sent_at", return_value=time.time() - 60):
            self.fast()
        self.assertEqual(len(self.pushes), 1)
        self.assertIsNotNone(mailcodes.sent_at({"date": formatdate(time.time() - 60, usegmt=True)}))


class TestOnce(CodeCase):
    def test_the_sorter_neither_pushes_nor_pings_a_code_the_fast_loop_told(self):
        self.start()
        self.code_mail(2, important=True)
        self.fast()
        self.poll()
        self.assertEqual(len(self.pushes), 1)
        self.assertEqual(self.pings, [])
        self.assertEqual(mailbox.recent()[0]["category"], "codes")

    def test_one_mail_in_both_inboxes_is_told_once(self):
        self.start()
        self.code_mail(2, account="home", msgid="<same@service.example>")
        self.code_mail(2, account="work", msgid="<same@service.example>")
        self.fast()
        self.poll()
        self.fast()
        self.assertEqual(len(self.pushes), 1)

    def test_looking_again_never_tells_it_again(self):
        self.start()
        self.code_mail(2)
        for _ in range(3):
            self.fast()
        self.assertEqual(len(self.pushes), 1)

    def test_the_code_is_said_once_at_the_desk_without_the_code(self):
        self.start()
        self.code_mail(2)
        self.fast()
        self.poll()
        line = self.speak()
        self.assertEqual(len(self.said), 1)
        self.assertIn("Example Service", line)
        self.assertNotIn("482913", line)


class TestFallback(CodeCase):
    def test_a_read_the_fast_loop_lost_is_told_by_the_sorter_path_before_the_model(self):
        self.start()
        self.code_mail(2)
        broken = mock.patch.object(mailbox, "read", side_effect=RuntimeError("imap hung"))
        broken.start()
        self.fast()
        broken.stop()
        self.assertEqual(self.pushes, [])
        self.fail_sort = 1
        self.poll()
        self.assertEqual(len(self.pushes), 1, "told although the sorter failed")
        self.assertIn("482913", self.pushes[0])

    def test_a_code_in_spam_is_told_by_the_sorter_path(self):
        self.start()
        self.code_mail(2, folder=SPAM)
        self.fast()
        self.assertEqual(self.pushes, [])
        self.poll()
        self.assertEqual(len(self.pushes), 1)

    def test_a_failed_push_is_tried_again_by_the_next_path(self):
        self.start()
        self.code_mail(2)
        with mock.patch.object(mailnews, "push", return_value=False):
            self.fast()
        self.assertIsNone(mailcodes.told("<Yoursign-incode@example.com>"))
        self.poll()
        self.assertEqual(len(self.pushes), 1)


    def test_a_code_told_before_is_still_told_once_when_the_sorter_comes_late(self):
        self.start()
        self.code_mail(2, important=True)
        self.fast()
        settings.set_setting("mail.codes.max_age_min", "30")
        self.poll()
        self.assertEqual(len(self.pushes), 1)
        self.assertEqual(self.pings, [])

    def test_both_paths_at_once_tell_it_once_and_a_failed_push_leaves_it_to_the_other(self):
        self.start()
        self.code_mail(2)
        headers, body = mailbox.read("home", 2)
        results = iter([False, True])
        calls = []

        async def flaky(text, mail=None):
            calls.append(text)
            return next(results)

        async def both():
            return await asyncio.gather(*(mailcodes.tell("home", "alex@example.com", 2, headers, body) for _ in range(2)))

        with mock.patch.object(mailnews, "push", side_effect=flaky):
            outcomes = self.go(both())
        self.assertEqual(len(calls), 2)
        # Either path may reach the lock first: tell() reads the mail in a thread before it takes it.
        self.assertEqual(outcomes.count(None), 1)
        self.assertEqual([found.code for found in outcomes if found], ["482913"])
        self.assertIsNotNone(mailcodes.told(headers["message-id"]))

    def test_his_own_mail_is_never_told_as_a_code(self):
        self.start()
        self.inbox.add("home", 2, "alex@example.com", "Note to self", body="The door code is 48291034")
        self.fast()
        self.assertEqual(self.pushes, [])


class TestSummaries(CodeCase):
    def test_a_summary_claims_no_code_the_detector_did_not_find(self):
        self.start()
        self.code_mail(2, subject="Confirm your email", body="Thanks! 96\nConfirm your email: https://shop.example/c/96",
                       summary="Shop verification code 96, confirm your email")
        self.fast()
        self.poll()
        self.assertEqual(len(self.pushes), 1)
        self.assertNotIn("96", self.pushes[0].split("\n")[0])
        self.assertNotIn("96", mailbox.recent()[0]["summary"])
        self.assertNotIn("code", self.cards[0] or {})

    def test_switched_off_no_code_is_told_anywhere(self):
        self.start()
        with mock.patch.object(mailcodes, "on", return_value=False):
            self.code_mail(2, summary="Your Example code is 482913")
            self.poll()
        self.assertEqual(len(self.pushes), 1)
        self.assertNotIn("482913", self.pushes[0])
        self.assertNotIn("code", self.cards[0] or {})
