import random
import sys
import time
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import brains, character, db, lockguard, mailack, mailbox, mailnews, proactive, selfrestart, settings
from tests.test_mailbox import BULK, SPAM, MailCase, passing

GITHUB = "notifications@github.com"


class NewsCase(MailCase):
    def setUp(self):
        super().setUp()
        self.pushes = []
        self.said = []
        self.say_answer = {"ok": True}
        self.desk = ("free", "")

        self.cards = []

        async def fake_push(text, mail=None):
            self.pushes.append(text)
            self.cards.append(mail)
            return True

        def fake_say(line):
            self.said.append(line)
            return self.say_answer

        age = mock.patch.object(mailnews, "MAX_AGE_S", 10 ** 10)
        age.start()
        self.addCleanup(age.stop)
        for name, fake in (("push", fake_push), ("say", fake_say), ("desk", lambda now=None: self.desk)):
            patch = mock.patch.object(mailnews, name, side_effect=fake)
            patch.start()
            self.addCleanup(patch.stop)

    def mail(self, uid, sender, subject, category="personal", important=False, summary=None, account="gmail",
             extra="", body=None, folder=""):
        self.inbox.add(account, uid, sender, subject, extra=extra, body=body, folder=folder)
        self.verdicts[subject] = {"category": category, "important": important,
                                  "summary": summary or f"{subject}, says hello"}

    def speak(self, after=mailnews.GATHER_S + 1):
        return mailnews.tick(now=time.time() + after, rng=random.Random(1))


class TestPush(NewsCase):
    def test_a_new_mail_is_pushed_with_its_sender_and_summary_without_waiting_for_a_turn(self):
        self.baseline()
        self.mail(2, "Anna Example <anna@example.com>", "Dinner", summary="Asks whether Friday dinner still stands")
        self.poll()
        self.assertEqual(len(self.pushes), 1)
        self.assertIn("Anna Example", self.pushes[0])
        self.assertIn("Asks whether Friday dinner still stands", self.pushes[0])
        self.assertIn("rfc822msgid", self.pushes[0])
        self.assertEqual(self.pings, [])

    def test_an_important_mail_pings_once_and_gets_no_second_push(self):
        self.baseline()
        self.mail(2, "anna@example.com", "Contract", important=True)
        self.poll()
        self.assertEqual(len(self.pings), 1)
        self.assertEqual(self.pushes, [])
        self.assertEqual(mailnews.waiting(), 1)

    def test_a_code_mail_carries_its_code(self):
        self.baseline()
        self.mail(2, "Example Service <noreply@service.example>", "Your sign-in code", category="codes",
                  summary="A sign-in code for Example Service", body="Hi,\n\nYour verification code is:\n\n482913\n\n"
                  "It expires in 10 minutes. Copyright 2026.\nhttps://service.example/a/123456")
        self.poll()
        self.assertIn("<b>Code</b> 482913", self.pushes[0])
        self.assertEqual(self.cards[0]["code"], "482913")
        self.assertEqual(self.cards[0]["from"], "Example Service")

    def test_noise_stays_quiet(self):
        self.baseline()
        self.mail(2, "shop@shop.example", "Big sale", category="promotions", extra=BULK)
        self.mail(3, "digest@news.example", "Weekly digest", category="newsletters", extra=BULK)
        self.mail(4, "junk@junk.example", "You won", category="spam")
        self.mail(5, "jobalerts-noreply@jobs.example", "30 new jobs for you", category="notifications", extra=BULK)
        self.mail(6, "Recruiting <hello@careers.example>", "New roles for you this week", category="notifications",
                  extra=BULK)
        self.mail(7, "marcus@example.com", "Note to self")
        self.poll()
        self.assertEqual(self.pushes, [])
        self.assertEqual(mailnews.waiting(), 0)

    def test_a_machine_mail_about_some_other_job_is_still_told(self):
        self.baseline()
        self.mail(2, "noreply@monitor.example", "Your backup job failed", category="notifications", extra=BULK)
        self.poll()
        self.assertEqual(len(self.pushes), 1)

    def test_github_about_his_own_ci_runs_and_pull_requests_stays_quiet(self):
        self.baseline()
        auth = passing(GITHUB)
        self.inbox.add("gmail", 2, GITHUB, "[owner/repo] Run failed: CI - main (abc123)", auth=auth,
                       extra="X-GitHub-Reason: ci_activity\n")
        self.inbox.add("gmail", 3, GITHUB, "Re: [owner/repo] Fix the build (PR #12)", auth=auth)
        self.inbox.add("gmail", 4, GITHUB, "[owner/repo] Some issue (Issue #9)", auth=auth,
                       extra="X-GitHub-Sender: someone\nX-GitHub-Recipient: someone\n")
        for subject in ("[owner/repo] Run failed: CI - main (abc123)", "[owner/repo] Some issue (Issue #9)"):
            self.verdicts[subject] = {"category": "notifications"}
        self.poll()
        self.assertEqual(self.pushes, [])

    def test_a_github_issue_someone_else_opened_is_still_told(self):
        self.baseline()
        self.inbox.add("gmail", 2, GITHUB, "[owner/repo] Crash on start (Issue #9)", auth=passing(GITHUB),
                       extra="X-GitHub-Sender: stranger\nX-GitHub-Recipient: owner\n")
        self.verdicts["[owner/repo] Crash on start (Issue #9)"] = {"category": "notifications"}
        self.poll()
        self.assertEqual(len(self.pushes), 1)

    def test_old_mail_read_after_a_downtime_stays_quiet(self):
        self.baseline()
        self.inbox.add("gmail", 2, "anna@example.com", "Ancient")
        with mock.patch.object(mailnews, "MAX_AGE_S", 2 * 3600):
            self.poll()
        self.assertEqual(len(mailbox.recent()), 1)
        self.assertEqual(self.pushes, [])

    def test_mail_he_already_acknowledged_stays_quiet(self):
        self.baseline()
        mailack.mark([{"sender": "anna@example.com", "subject": "Weekly report", "received": time.time()}],
                     "acknowledged")
        self.mail(2, "anna@example.com", "Re: Weekly report")
        self.poll()
        self.assertEqual(self.pushes, [])

    def test_a_sender_a_saved_fact_ignores_stays_quiet(self):
        db.add_fact("Marcus dislikes the recruiter Sam Placeholder; ignore and never surface messages from him.",
                    ["mail", "ignore", "linkedin"])
        db.add_fact("He has already seen the mails from Alex Sample; never bring them up again.", ["mail"])
        self.baseline()
        self.mail(2, "Sam Placeholder via Network <inmail@network.example>", "A great opportunity",
                  category="work", extra=BULK)
        self.mail(3, "Alex Sample <alex@example.com>", "Hello again")
        self.mail(4, "Network <messages@network.example>", "You appeared in 3 searches", category="notifications",
                  extra=BULK)
        self.mail(5, "Anna Example <anna@example.com>", "Hi", category="personal")
        db.add_fact("Marcus does not want to miss any mail from Anna Example; never ignore her.", ["mail"])
        mailnews.reset_for_tests()
        self.poll()
        self.assertEqual(len(self.pushes), 2)
        self.assertIn("3 searches", self.pushes[0])
        self.assertIn("Anna Example", self.pushes[1])

    def test_jorbis_mail_the_hub_answers_is_not_announced(self):
        self.baseline()
        self.inbox.add("gmail", 2, "jorbis@example.com", "[Agent] Got it")
        self.verdicts["[Agent] Got it"] = {"category": "albert", "kind": "ack"}
        self.poll()
        self.assertEqual(self.pushes, [])
        self.assertEqual(mailnews.waiting(), 0)

    def test_the_switch_turns_every_announcement_off(self):
        mailnews.change(enabled=False)
        self.baseline()
        self.mail(2, "anna@example.com", "Dinner")
        self.poll()
        self.assertEqual(self.pushes, [])
        self.assertEqual(mailnews.waiting(), 0)

    def test_a_failure_in_the_announcement_never_breaks_the_mail_loop(self):
        self.baseline()
        self.mail(2, "anna@example.com", "Dinner")
        with mock.patch.object(mailnews, "quiet_reason", side_effect=RuntimeError("boom")):
            self.poll()
        self.assertEqual([row["error"] for row in mailbox.query("SELECT error FROM mails")], [""])


class TestSpoken(NewsCase):
    def test_one_mail_is_said_in_one_short_line_and_kept_as_announced(self):
        self.baseline()
        self.mail(2, "Anna Example <anna@example.com>", "Dinner", summary="Asks about Friday dinner.")
        self.poll()
        self.assertIsNone(mailnews.tick(now=time.time()))
        line = self.speak()
        self.assertEqual(self.said, [line])
        self.assertIn("Anna Example", line)
        self.assertIn("Asks about Friday dinner", line)
        self.assertNotIn("..", line)
        self.assertEqual(mailnews.waiting(), 0)
        self.assertEqual(mailack.hows(mailbox.recent()[0]), {"announced"})

    def test_mails_that_arrive_close_together_are_said_as_one_line(self):
        self.baseline()
        self.mail(2, "Anna Example <anna@example.com>", "One")
        self.mail(3, "Ben Example <ben@example.com>", "Two")
        self.mail(4, "Cleo Example <cleo@example.com>", "Three")
        self.poll()
        line = self.speak()
        self.assertEqual(len(self.said), 1)
        self.assertIn("Three", line)
        for name in ("Anna Example", "Ben Example", "Cleo Example"):
            self.assertIn(name, line)

    def test_a_code_is_never_read_aloud(self):
        self.baseline()
        self.mail(2, "Example Service <noreply@service.example>", "Your code", category="codes",
                  summary="Your code is 482913", body="Your code: 482913")
        self.poll()
        line = self.speak()
        self.assertIn("Example Service", line)
        self.assertNotIn("482913", line)

    def test_it_waits_while_he_is_talking_and_says_it_once_he_is_done(self):
        self.baseline()
        self.mail(2, "anna@example.com", "Dinner")
        self.poll()
        self.desk = ("busy", "the ears are speaking")
        self.assertIsNone(self.speak())
        self.assertEqual(mailnews.waiting(), 1)
        self.desk = ("free", "")
        self.say_answer = {"ok": False, "why": "busy (thinking)"}
        self.assertIsNone(self.speak(30))
        self.assertEqual(mailnews.waiting(), 1)
        self.say_answer = {"ok": True}
        self.assertIsNotNone(self.speak(40))
        self.assertEqual(mailnews.waiting(), 0)

    def test_away_from_the_desk_nothing_is_said_and_the_queue_goes(self):
        self.baseline()
        self.mail(2, "anna@example.com", "Dinner")
        self.poll()
        self.desk = ("away", "the screen is locked")
        self.assertIsNone(self.speak())
        self.assertEqual(self.said, [])
        self.assertEqual(mailnews.waiting(), 0)
        self.assertEqual(len(self.pushes), 1)

    def test_a_line_that_waited_too_long_is_dropped(self):
        self.baseline()
        self.mail(2, "anna@example.com", "Dinner")
        self.poll()
        self.assertIsNone(self.speak(mailnews.WAIT_MAX_S + 5))
        self.assertEqual(self.said, [])

    def test_a_mail_said_aloud_never_mutes_the_next_one_with_the_same_subject(self):
        self.baseline()
        self.mail(2, "Example Service <noreply@service.example>", "Your sign-in code", category="codes",
                  body="Your code: 482913")
        self.poll()
        self.speak()
        self.inbox.add("gmail", 3, "Example Service <noreply@service.example>", "Your sign-in code",
                       body="Your code: 771204", msgid="<second-code@example.com>")
        self.poll()
        self.assertEqual(len(self.pushes), 2)
        self.assertIn("771204", self.pushes[1])

    def test_a_code_in_the_summary_is_never_read_aloud(self):
        self.baseline()
        self.mail(2, "Example <noreply@example.com>", "Welcome", category="notifications",
                  summary="Your Example login code is 482913")
        self.poll()
        line = self.speak()
        self.assertNotIn("482913", line)

    def test_a_mail_named_in_a_turn_meanwhile_is_not_said_again(self):
        self.baseline()
        self.mail(2, "anna@example.com", "Dinner")
        self.poll()
        mailack.mark(mailbox.recent(), "mentioned")
        self.assertIsNone(self.speak())
        self.assertEqual(self.said, [])

    def test_the_spoken_switch_keeps_the_push_and_says_nothing(self):
        proactive.change(mail_spoken=False)
        self.baseline()
        self.mail(2, "anna@example.com", "Dinner")
        self.poll()
        self.assertEqual(len(self.pushes), 1)
        self.assertEqual(mailnews.waiting(), 0)
        self.assertEqual(proactive.view()["mail"], {"enabled": True, "spoken": False})

    def test_said_aloud_keeps_its_still_unread_reminder_but_leaves_the_turn_note(self):
        settings.set_setting("mail.quiet_hours", "0-0")
        self.baseline()
        self.mail(2, "anna@example.com", "Contract", important=True)
        self.poll()
        self.speak()
        text, ids = mailbox.note_for_turn()
        self.assertEqual((text, ids), ("", []))
        row = mailbox.open_nudges()[0]
        self.assertFalse(mailbox.nudge_closed(row))


class TestPieces:
    def test_who_drops_the_via_part(self):
        assert mailnews.who({"sender_name": "Sam Placeholder via Network", "sender": "x@network.example"}) == "Sam Placeholder"
        assert mailnews.who({"sender_name": "", "sender": "anna@example.com"}) == "anna@example.com"

    def test_a_one_word_name_in_an_ignore_fact_never_mutes_a_whole_company(self):
        facts = [{"text": "Ignore the Network recruiter Sam Placeholder.", "tags": ["mail", "ignore"]}]
        assert not mailnews.ignored({"sender": "messages@network.example", "sender_name": "Network"}, facts)
        assert mailnews.ignored({"sender": "inmail@network.example", "sender_name": "Sam Placeholder"}, facts)

    def test_a_fact_without_an_ignore_word_mutes_nobody(self):
        facts = [{"text": "Mail from Sam Placeholder is usually about trips.", "tags": ["mail"]}]
        assert not mailnews.ignored({"sender": "sam@example.com", "sender_name": "Sam Placeholder"}, facts)

    def test_an_address_in_an_ignore_fact_mutes_it(self):
        facts = [{"text": "Never mention mail from bot@example.com.", "tags": ["mail"]}]
        assert mailnews.ignored({"sender": "bot@example.com", "sender_name": ""}, facts)
        assert not mailnews.ignored({"sender": "otherbot@example.com", "sender_name": ""}, facts)

    def test_code_in_finds_codes_and_skips_years_and_links(self):
        assert mailnews.code_in("Your verification code", "Use 739 201 to sign in") == "739 201"
        assert mailnews.code_in("Sign in", "Your code is AB7-K9Q2.") == "AB7-K9Q2"
        assert mailnews.code_in("Welcome", "Copyright 2026 code\nhttps://example.com/code/123456") == ""
        assert mailnews.code_in("News", "Nothing to see 123456") == ""

    def test_lines_for_two_and_many(self):
        two = [{"who": "Anna", "code": False, "summary": "a"}, {"who": "Ben", "code": False, "summary": "b"}]
        line = mailnews.line_for(two, random.Random(0))
        assert "Anna" in line and "Ben" in line
        many = [{"who": f"P{i}", "code": False, "summary": ""} for i in range(5)]
        line = mailnews.line_for(many, random.Random(0))
        assert "Five" in line and "P0, P1 and P2" in line and "P3" not in line
        same = [{"who": "Anna", "code": False, "summary": ""}] * 2
        line = mailnews.line_for(same, random.Random(0))
        assert line.startswith("Two") and "Anna" in line and "and Anna" not in line

    def test_no_line_has_a_dash(self):
        for lines in mailnews.LINES.values():
            for line in lines:
                assert chr(0x2014) not in line and chr(0x2013) not in line


class TestDesk:
    def check(self, probe=None, **over):
        state = dict(guests=False, ears={"state": "asleep", "age": 3}, screen="unlocked", busy=False, waiting=False,
                     talk={"last_turn_s": None, "topics": set()})
        state.update(over)
        probe = {"call": None, "dictating": False, "fullscreen": False} if probe is None else probe
        with mock.patch.object(character, "guests", return_value=state["guests"]), \
                mock.patch.object(selfrestart, "ears_view", return_value=state["ears"]), \
                mock.patch.object(lockguard, "screen", return_value=state["screen"]), \
                mock.patch.object(brains, "any_busy", return_value=state["busy"]), \
                mock.patch.object(proactive, "waiting_on_him", return_value=state["waiting"]), \
                mock.patch.object(proactive, "talk", return_value=state["talk"]), \
                mock.patch.object(proactive, "desk_call", return_value=probe):
            return mailnews.desk()[0]

    def test_a_clear_desk_is_free(self):
        assert self.check() == "free"

    def test_away_when_locked_guests_or_silent_ears(self):
        assert self.check(screen="locked") == "away"
        assert self.check(guests=True) == "away"
        assert self.check(ears={"state": "asleep", "age": 600}) == "away"
        assert self.check(ears={"state": "off", "age": 2}) == "away"

    def test_busy_while_he_talks_calls_dictates_or_a_question_waits(self):
        assert self.check(ears={"state": "speaking", "age": 2}) == "busy"
        assert self.check(busy=True) == "busy"
        assert self.check(waiting=True) == "busy"
        assert self.check(probe={"call": "Example Call", "dictating": False, "fullscreen": False}) == "busy"
        assert self.check(probe={"call": None, "dictating": True, "fullscreen": False}) == "busy"
        assert self.check(probe={"call": None, "dictating": False, "fullscreen": True}) == "busy"
        assert self.check(probe={"ok": False, "why": "no route"}) == "busy"

    def test_busy_for_a_few_minutes_after_any_turn(self):
        assert self.check(talk={"last_turn_s": 40.0, "topics": set()}) == "busy"
        assert self.check(talk={"last_turn_s": 3600.0, "topics": set()}) == "free"

    def test_the_line_is_told_with_no_answer_window(self):
        with mock.patch.object(proactive, "desk_call", return_value={"ok": True}) as call:
            assert mailnews.say("Mail from Anna.") == {"ok": True}
        call.assert_called_once_with(["tell", "Mail from Anna."], persona="diablo")
