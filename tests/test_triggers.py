"""What the parts tell of as something that happened (hub/happened.py): a mail, a parcel, GitHub, a T3 thread, a device."""

import asyncio
import sys
import time
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import brains, happened, settings
from hub.parts.desktop import checkins
from hub.parts.mail import mailbox
from hub.parts.network import coming, network
from hub.parts.t3 import store as t3store
from hub.parts.t3 import watch
from tests.test_checkins import ME, NOON, fake_github, item, run
from tests.test_mailbox import passing
from tests.test_parcels import ParcelCase
from tests.test_tasks import DIABLO, DbCase, fake_t3


def hears(case):
    """Everything told from here on, as the ones who listen get it."""
    heard = []

    async def take(event):
        known = next(trigger for part in happened.parts.PARTS for trigger in part.triggers if trigger.kind == event.kind)
        heard.append(happened.tidy(event, known))
        return True

    patch = mock.patch.object(happened, "tell", take)
    patch.start()
    case.addCleanup(patch.stop)
    return heard


class Mail(ParcelCase):
    def setUp(self):
        super().setUp()
        self.heard = hears(self)
        self.baseline()

    def mail(self, uid, sender="Sam Example <sam@example.net>", subject="Dinner", body="Friday at seven?", verdict=None, **more):
        self.verdicts[subject] = {"category": "personal", "summary": "Dinner on Friday", **(verdict or {})}
        self.inbox.add("home", uid, sender, subject, body, **{"auth": passing("sam@example.net"), "msgid": f"<{uid}@example.com>", **more})

    def test_a_mail_is_told_with_who_it_is_from_and_whether_that_was_checked(self):
        self.mail(2)
        self.mail(3, auth="")
        self.poll()
        first, second = self.heard
        self.assertEqual((first.kind, first.key, first.about, first.proven), ("mail", "<2@example.com>", "<2@example.com>", True))
        self.assertEqual((first.fields["from"], first.fields["category"], first.fields["important"]), ("sam@example.net", "personal", "no"))
        self.assertIn("home/inbox/2", first.text)
        self.assertIn("Friday at seven?", first.text)
        self.assertFalse(second.proven)

    def test_a_mail_nobody_took_in_is_told_again_at_the_next_look(self):
        self.mail(2)
        with mock.patch.object(happened, "tell", mock.AsyncMock(return_value=False)):
            self.poll()
        self.poll()
        self.poll()
        self.assertEqual([event.key for event in self.heard], ["<2@example.com>"])

    def test_an_answer_belongs_to_the_mail_it_began_with(self):
        self.mail(2, extra="References: <first@example.com> <second@example.com>\nIn-Reply-To: <second@example.com>\n")
        self.poll()
        self.assertEqual(self.heard[0].about, "<first@example.com>")

    def test_his_own_mail_and_one_with_a_login_code_are_not_told(self):
        own = next(iter(mailbox.accounts().values()))
        self.mail(2, sender=f"Me <{own}>", subject="Note to self")
        self.mail(3, subject="Your code", verdict={"category": "codes"})
        self.poll()
        self.assertEqual(self.heard, [])

    def test_a_parcel_is_told_at_each_step(self):
        self.gls_mail("home", 2)
        self.poll()
        told = [event for event in self.heard if event.kind == "parcel"]
        self.assertEqual([(event.fields["state"], event.fields["shop"]) for event in told], [("shipped", "Example Shop ApS")])


class GitHub(DbCase):
    def test_only_what_is_new_since_the_first_look_is_told_and_again_until_it_is_taken_in(self):
        heard = hears(self)
        loop = checkins.Loop(path=Path(self.folder()) / "state.json")
        loop.me = ME
        cfg = {"github_poll_min": 0}
        loop.get = fake_github(NOON, runs=[run(3, "failure")])
        loop.poll_github(cfg, NOON)
        asyncio.run(loop.tell())
        self.assertEqual(heard, [])
        loop.get = fake_github(NOON, issues=[item("sam-example", "Crash on start")], runs=[run(4, "failure")])
        loop.poll_github(cfg, NOON)
        with mock.patch.object(happened, "tell", mock.AsyncMock(return_value=False)):
            asyncio.run(loop.tell())
        asyncio.run(loop.tell())
        asyncio.run(loop.tell())
        self.assertEqual([(event.kind, event.fields.get("from"), event.fields["repo"]) for event in heard],
                         [("github.issue", "sam-example", f"{ME}/hub"), ("github.build", None, f"{ME}/hub")])

    def test_a_run_of_a_fork_is_nobody_s_failed_build(self):
        for of in ("stranger/hub", None):
            failed = dict(run(9, "failure"), head_repository={"full_name": of} if of else None)
            self.assertEqual(checkins.github_events(ME, fake_github(NOON, runs=[failed]), NOON), [])

    def folder(self):
        import tempfile

        made = tempfile.TemporaryDirectory()
        self.addCleanup(made.cleanup)
        return made.name


class Threads(DbCase):
    def test_a_thread_that_stops_is_told_also_when_it_only_updates_its_card(self):
        heard = hears(self)
        t3store.add_watch("t1", "sparebox", "Settings page", "main")
        with mock.patch("hub.parts.t3.t3link.call_tool", side_effect=fake_t3(DIABLO, completed=time.time() + 5)), \
                mock.patch.object(watch.brains, "ask", mock.AsyncMock(return_value=brains.Turn(text="Done."))):
            asyncio.run(watch.check_once(mock.AsyncMock()))
        self.assertEqual([(event.kind, event.about, event.fields["state"]) for event in heard], [("t3.thread", "t1", "done")])


    def test_one_that_failed_or_waits_on_him_after_its_run_is_told_too(self):
        for reason, state in (("failed", "failed"), ("stopped", "failed"), ("thread", "asking")):
            with self.subTest(reason):
                heard = hears(self)
                t3store.add_watch("t2", "sparebox", "Settings page", "main")
                held = watch.t3settle.step("held", {"id": "finish-1"}, reason)
                with mock.patch("hub.parts.t3.t3link.call_tool", side_effect=fake_t3(DIABLO, run_status="failed", completed=time.time() + 5)), \
                        mock.patch.object(watch.t3settle, "advance", return_value=held), mock.patch.object(watch, "tell_held", mock.AsyncMock()):
                    asyncio.run(watch.check_once(mock.AsyncMock()))
                self.assertEqual([event.fields["state"] for event in heard], [state])

    def test_each_question_of_one_run_is_an_event_of_its_own(self):
        heard = hears(self)
        seen = {"thread": {"updatedAt": "x"}, "recentRuns": [{"runId": "r1"}]}
        one = {"thread_id": "t1", "env": "sparebox", "title": "Settings page", "created": 1}
        for ask in ("q1", "q2"):
            asyncio.run(watch.stopped(one, seen, {"id": ask}, "it waits", "asking"))
        asyncio.run(watch.stopped(one, seen, None, "it ended", "done"))
        self.assertEqual([event.key for event in heard], ["t1:r1:q1:asking", "t1:r1:q2:asking", "t1:r1:done"])


class Devices(DbCase):
    def setUp(self):
        super().setUp()
        self.heard = hears(self)
        coming._changed.clear()
        self.up = {"attic": True, "shed": True}
        for target, name, new in ((happened, "waited_for", lambda kind: True), (network, "status", lambda: {"some": 1}),
                                  (network, "devices", lambda data, now: [{"name": name, "online": up} for name, up in self.up.items()])):
            patch = mock.patch.object(target, name, new=new)
            patch.start()
            self.addCleanup(patch.stop)

    def look(self, times=1):
        for _ in range(times):
            asyncio.run(coming.tick())

    def test_a_device_that_stays_away_is_told_once(self):
        self.look()
        self.up["attic"] = False
        self.look(coming.HELD - 1)
        self.assertEqual(self.heard, [])
        self.look(5)
        self.assertEqual([event.fields for event in self.heard], [{"device": "attic", "state": "offline"}])

    def test_a_short_nap_is_no_news(self):
        self.look()
        self.up["attic"] = False
        self.look(2)
        self.up["attic"] = True
        self.look(1)
        self.up["attic"] = False
        self.look(2)
        self.assertEqual(self.heard, [])

    def test_nobody_waits_so_nothing_is_kept(self):
        self.look()
        self.assertTrue(settings.get(coming.KEY))
        with mock.patch.object(happened, "waited_for", return_value=False), mock.patch.object(network, "status", side_effect=AssertionError):
            self.look()
        self.assertFalse(settings.get(coming.KEY))
