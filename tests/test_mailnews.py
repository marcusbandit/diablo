import random
import sys
import time
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import brains, character, db, deskbox, lockguard, selfrestart, settings
from hub.parts.desktop import ownwords, waiting
from hub.parts.mail import mailack, mailbox, mailnews
from hub.parts.mailcodes import mailcodes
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
        for target, name, fake in ((mailnews, "push", fake_push), (mailnews, "say", fake_say), (deskbox, "moment", lambda now=None: self.desk)):
            patch = mock.patch.object(target, name, side_effect=fake)
            patch.start()
            self.addCleanup(patch.stop)

    def mail(self, uid, sender, subject, category="personal", important=False, summary=None, account="home",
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

    def test_a_code_mail_is_pushed_without_a_code_here(self):
        # The code itself is told by hub/parts/mailcodes/mailcodes.py (tests/test_mailcodes.py); this push never carries one.
        self.baseline()
        self.mail(2, "Example Service <noreply@service.example>", "Your sign-in code", category="codes",
                  summary="A sign-in code for Example Service", body="Hi,\n\nYour verification code is:\n\n482913\n\n"
                  "It expires in 10 minutes. Copyright 2026.\nhttps://service.example/a/123456")
        self.poll()
        self.assertNotIn("482913", self.pushes[0])
        self.assertNotIn("code", self.cards[0])
        self.assertEqual(self.cards[0]["from"], "Example Service")

    def test_noise_stays_quiet(self):
        self.baseline()
        self.mail(2, "shop@shop.example", "Big sale", category="promotions", extra=BULK)
        self.mail(3, "digest@news.example", "Weekly digest", category="newsletters", extra=BULK)
        self.mail(4, "junk@junk.example", "You won", category="spam")
        self.mail(5, "jobalerts-noreply@jobs.example", "30 new jobs for you", category="notifications", extra=BULK)
        self.mail(6, "Recruiting <hello@careers.example>", "New roles for you this week", category="notifications",
                  extra=BULK)
        self.mail(7, "alex@example.com", "Note to self")
        self.poll()
        self.assertEqual(self.pushes, [])
        self.assertEqual(mailnews.waiting(), 0)

    def test_a_machine_mail_about_some_other_job_is_told_when_the_sorter_calls_it_important(self):
        self.baseline()
        self.mail(2, "noreply@monitor.example", "Your backup job failed", category="notifications", important=True,
                  extra=BULK)
        self.poll()
        self.assertEqual(len(self.pings), 1)
        self.assertEqual(mailnews.waiting(), 1)

    def test_github_about_his_own_ci_runs_and_pull_requests_stays_quiet(self):
        self.baseline()
        auth = passing(GITHUB)
        self.inbox.add("home", 2, GITHUB, "[owner/repo] Run failed: CI - main (abc123)", auth=auth,
                       extra="X-GitHub-Reason: ci_activity\n")
        self.inbox.add("home", 3, GITHUB, "Re: [owner/repo] Fix the build (PR #12)", auth=auth)
        self.inbox.add("home", 4, GITHUB, "[owner/repo] Some issue (Issue #9)", auth=auth,
                       extra="X-GitHub-Sender: someone\nX-GitHub-Recipient: someone\n")
        for subject in ("[owner/repo] Run failed: CI - main (abc123)", "[owner/repo] Some issue (Issue #9)"):
            self.verdicts[subject] = {"category": "notifications"}
        self.poll()
        self.assertEqual(self.pushes, [])

    def test_a_github_issue_someone_else_opened_is_told_only_when_it_needs_him(self):
        self.baseline()
        self.inbox.add("home", 2, GITHUB, "[owner/repo] Crash on start (Issue #9)", auth=passing(GITHUB),
                       extra="X-GitHub-Sender: stranger\nX-GitHub-Recipient: owner\n")
        self.inbox.add("home", 3, GITHUB, "[owner/repo] Typo in readme (Issue #10)", auth=passing(GITHUB),
                       extra="X-GitHub-Sender: stranger\nX-GitHub-Recipient: owner\n")
        self.verdicts["[owner/repo] Crash on start (Issue #9)"] = {"category": "notifications", "important": True}
        self.verdicts["[owner/repo] Typo in readme (Issue #10)"] = {"category": "notifications"}
        self.poll()
        self.assertEqual(len(self.pings), 1)
        self.assertEqual(self.pushes, [])
        self.assertEqual(mailnews.waiting(), 1)

    def test_old_mail_read_after_a_downtime_stays_quiet(self):
        self.baseline()
        self.inbox.add("home", 2, "anna@example.com", "Ancient")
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
        db.add_fact("Alex dislikes the recruiter Sam Placeholder; ignore and never surface messages from him.",
                    ["mail", "ignore", "linkedin"])
        db.add_fact("He has already seen the mails from Alex Sample; never bring them up again.", ["mail"])
        self.baseline()
        self.mail(2, "Sam Placeholder via Network <inmail@network.example>", "A great opportunity",
                  category="work", extra=BULK)
        self.mail(3, "Alex Sample <alex@example.com>", "Hello again")
        self.mail(4, "Network <messages@network.example>", "Your invoice is ready", category="money",
                  summary="The Network invoice for December is due on the 20th", extra=BULK)
        self.mail(5, "Anna Example <anna@example.com>", "Hi", category="personal")
        db.add_fact("Alex does not want to miss any mail from Anna Example; never ignore her.", ["mail"])
        mailnews.reset_for_tests()
        self.poll()
        self.assertEqual(len(self.pushes), 2)
        self.assertIn("invoice for December", self.pushes[0])
        self.assertIn("Anna Example", self.pushes[1])

    def test_automated_notices_that_need_nothing_stay_quiet_but_are_kept(self):
        self.baseline()
        self.mail(2, "Union Example <survey@union.example>", "Help us improve: a short member survey",
                  category="other", summary="A member satisfaction survey; nothing needed, can be ignored.", extra=BULK)
        self.mail(3, "Photos <no-reply@photos.example>", "Kim Sample shared a new post", category="notifications",
                  summary="Kim Sample shared a new post on Photos; nothing needed.", extra=BULK)
        self.mail(4, "Roots <newsletter@roots.example>", "A new theory of family relativity for you",
                  category="notifications", summary="Roots found a possible family tree link; can be ignored.",
                  extra=BULK)
        self.mail(5, "Network <messages@network.example>", "Alex Sample accepted your invitation",
                  category="personal", summary="Alex Sample is now a connection.", extra=BULK)
        self.mail(6, "Studies <survey@school.example>", "Course evaluation survey", category="school",
                  summary="Asks him to fill in the course evaluation.", extra=BULK)
        self.mail(7, "Shop <info@shop.example>", "Your account at a glance", category="other",
                  summary="A monthly overview of his account.", extra=BULK)
        self.mail(8, "Ben Example <ben@example.com>", "Photos from Saturday", category="personal",
                  summary="Sends the photos from Saturday; no reply needed.")
        self.poll()
        self.assertEqual(self.pushes, [])
        self.assertEqual(self.pings, [])
        self.assertEqual(mailnews.waiting(), 0)
        self.assertEqual(len(mailbox.recent()), 7)

    def test_mail_that_matters_is_still_told(self):
        self.baseline()
        self.mail(2, "Bank <noreply@bank.example>", "Your card payment was declined", category="money",
                  summary="A card payment of 120 kr was declined.", extra=BULK)
        self.mail(3, "Studies <noreply@school.example>", "Assignment 3 deadline moved", category="school",
                  summary="The deadline for assignment 3 moved to Friday 12:00.", extra=BULK)
        self.mail(4, "Carrier <noreply@carrier.example>", "Your parcel arrives tomorrow", category="orders",
                  summary="A parcel from Shop arrives tomorrow between 9 and 13.", extra=BULK)
        self.mail(5, "Rail <noreply@rail.example>", "Your ticket", category="travel",
                  summary="His train ticket to Sometown on the 14th.", extra=BULK)
        self.mail(6, "Example Cloud <no-reply@cloud.example>", "New sign-in to your account",
                  category="notifications", summary="A new sign-in from Linux; no action needed if this was you.",
                  extra=BULK)
        self.mail(7, "Anna Example <anna@example.com>", "Dinner", summary="Asks whether Friday dinner still stands")
        self.poll()
        self.assertEqual(len(self.pushes), 6)
        self.assertEqual(mailnews.waiting(), 6)

    def test_an_important_mail_the_sorter_says_needs_nothing_is_not_said_aloud(self):
        self.baseline()
        self.mail(2, "Airline <noreply@air.example>", "Seat change", category="travel", important=True,
                  summary="His seat moved to 14C; nothing needed.", extra=BULK)
        self.poll()
        self.assertEqual(len(self.pings), 1)
        self.assertEqual(mailnews.waiting(), 0)

    def test_non_important_agent_mail_on_the_other_inbox_stays_quiet(self):
        self.baseline()
        row = {"id": 1, "sender": "robin@example.com", "sender_name": "Robin", "category": "peer",
               "important": 0, "summary": "Robin confirms he passed the message on", "trust": "agent"}
        self.assertEqual(mailnews.unimportant(row, {}), "agent logistics")

    def test_peer_mail_the_hub_answers_is_not_announced(self):
        self.baseline()
        self.inbox.add("home", 2, "robin@example.com", "[Agent] Got it")
        self.verdicts["[Agent] Got it"] = {"category": "peer", "kind": "ack"}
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
        codes = mock.patch.object(mailcodes, "on", return_value=True)
        codes.start()
        self.addCleanup(codes.stop)
        settings.set_setting("mail.codes.max_age_min", str(10 ** 9))
        self.baseline()
        self.mail(2, "Example Service <noreply@service.example>", "Your sign-in code", category="codes",
                  body="Your code: 482913")
        self.poll()
        self.speak()
        self.inbox.add("home", 3, "Example Service <noreply@service.example>", "Your sign-in code",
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
        self.assertNotIn("482913", line or "")
        self.assertNotIn("482913", "".join(self.pushes))

    def test_a_mail_named_in_a_turn_meanwhile_is_not_said_again(self):
        self.baseline()
        self.mail(2, "anna@example.com", "Dinner")
        self.poll()
        mailack.mark(mailbox.recent(), "mentioned")
        self.assertIsNone(self.speak())
        self.assertEqual(self.said, [])

    def test_the_spoken_switch_keeps_the_push_and_says_nothing(self):
        ownwords.change(mail_spoken=False)
        self.baseline()
        self.mail(2, "anna@example.com", "Dinner")
        self.poll()
        self.assertEqual(len(self.pushes), 1)
        self.assertEqual(mailnews.waiting(), 0)
        self.assertEqual(ownwords.view()["mail"], {"enabled": True, "spoken": False})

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
    def test_nothing_needed_reads_the_sorters_own_words(self):
        for summary in ("A survey from the union; nothing needed.", "Nothing is needed from you.",
                        "No action required.", "Activity summary, can be ignored", "Safe to ignore.",
                        "No further action needed", "No reply needed; just sharing photos"):
            assert mailnews.NOTHING_RE.search(summary), summary
        for summary in ("No action needed if this was you.", "Can be ignored if you did not ask for it",
                        "Asks for his reply by Friday", "Nothing needed unless the time does not suit him"):
            assert not mailnews.NOTHING_RE.search(summary), summary

    def test_ordinary_prose_is_not_read_as_nothing_needed(self):
        for summary in ("The landlord says there has been no response to his repair request yet",
                        "Says the delay has nothing to do with his order; new date Friday",
                        "Takes no action on the account until he confirms by Monday",
                        "Nothing needed from him if it was him"):
            assert not mailnews.NOTHING_RE.search(summary), summary

    def test_a_login_alert_that_needs_nothing_only_if_he_caused_it_is_told(self):
        bulk = {"list-unsubscribe": "<x>"}
        row = {"sender": "no-reply@cloud.example", "category": "notifications", "important": 0,
               "subject": "New sign-in to your account",
               "summary": "A new sign-in from Linux on his account. No action needed. If it was not him, reset the password."}
        assert mailnews.unimportant(row, bulk) is None
        row["summary"] = "A new sign-in from Linux on his account; nothing needed."
        assert mailnews.unimportant(row, bulk) == "nothing needed, the sorter says"

    def test_school_mail_from_a_course_system_is_not_taken_for_a_social_notice(self):
        bulk = {"list-unsubscribe": "<x>"}
        for subject in ("Grades posted for 02105 Algorithms", "New post in Announcements: exam room changed",
                        "Your teacher commented on your submission", "Special relativity lecture moved to Friday",
                        "Weekly update: hand-in due Sunday"):
            row = {"sender": "noreply@school.example", "category": "school", "important": 0, "subject": subject,
                   "summary": subject}
            assert mailnews.unimportant(row, bulk) is None, subject

    def test_a_person_sorted_as_other_is_still_told(self):
        row = {"sender": "secretary@club.example", "sender_name": "Club Secretary", "category": "other",
               "important": 0, "subject": "Key for the hall", "summary": "Asks where he left the key for the hall."}
        assert mailnews.unimportant(row, {}) is None
        assert mailnews.unimportant(row, {"list-unsubscribe": "<x>"}) == "not important (other)"

    def test_a_code_mail_is_told_whatever_its_summary_says(self):
        row = {"sender": "noreply@service.example", "category": "codes", "important": 0,
               "summary": "A sign-in code for Example Service; can be ignored."}
        assert mailnews.unimportant(row, {"list-unsubscribe": "<x>"}) is None

    def test_only_automated_mail_is_taken_for_a_notice(self):
        row = {"sender": "anna@example.com", "category": "personal", "important": 0, "subject": "Quick survey",
               "summary": "Asks him to fill in her thesis survey by Monday."}
        assert mailnews.unimportant(row, {}) is None
        assert mailnews.unimportant(row, {"list-unsubscribe": "<x>"}) == "an automated notice that needs nothing"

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
                mock.patch.object(waiting, "waiting_on_him", return_value=state["waiting"]), \
                mock.patch.object(deskbox, "talk", return_value=state["talk"]), \
                mock.patch.object(deskbox, "call", return_value=probe):
            return deskbox.moment()[0]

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
        with mock.patch.object(deskbox, "call", return_value={"ok": True}) as call:
            assert mailnews.say("Mail from Anna.") == {"ok": True}
        call.assert_called_once_with(["tell", "Mail from Anna."], persona="diablo")
