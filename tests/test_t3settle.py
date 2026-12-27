"""Every watched T3 thread is carried to its end: hub/parts/t3/t3settle.py and hub/parts/t3/pulls.py with a fake T3 and GitHub."""

import asyncio
import contextlib
import datetime
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import httpx

from hub import brains, db, devices, events, hisline, lockguard, selfrestart, server, tasks, threads
from hub.parts.t3 import pulls, t3settle, watch
from hub.parts.selftest import selftest
from hub.parts.t3 import said as t3said
from hub.parts.t3 import cards, store as t3store, watching

REPO = "example/app"
HUB = {"id": "p1", "title": "Diablo", "repositoryIdentity": {"canonicalKey": "github.com/example/diablo"}}
APP = {"id": "p2", "title": "App", "repositoryIdentity": {"canonicalKey": "github.com/example/app"}}
W = t3settle.WORDS
HOUR = 3600
DAY = 86400


def iso(ts):
    return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).isoformat()


class World:
    """One T3 server, GitHub behind it, and a clock the hub reads."""

    def __init__(self):
        self.now = time.time()
        self.threads, self.github = {}, {}
        self.sent, self.calls = [], []
        self.up, self.settles, self.broken, self.github_down = True, True, set(), False
        self.checks = {}

    def thread(self, thread_id, project=APP, prs=(), **fields):
        self.threads[thread_id] = {
            "thread": dict({"threadId": thread_id, "projectId": project["id"], "title": "T3 title", "status": "completed",
                            "pendingRequestCount": 0, "createdBy": "agent", "itemCount": 2}, **fields),
            "project": project, "prs": list(prs), "run": None, "items": [], "runs": 0}
        return self.threads[thread_id]

    def pr(self, number, state="open", cached=None, **fields):
        self.github[number] = dict({"number": number, "state": "closed" if state == "merged" else state, "merged": state == "merged",
                                    "html_url": f"https://github.com/{REPO}/pull/{number}", "title": f"Change {number}",
                                    "draft": False, "mergeable": True, "labels": [], "updated_at": iso(self.now - 2 * DAY),
                                    "head": {"sha": f"sha-{number}"}}, **fields)
        return {"number": number, "repository": REPO, "host": "github.com", "state": cached,
                "url": f"https://github.com/{REPO}/pull/{number}"}

    def ci(self, number, *conclusions):
        """The check runs of the pull request's head: a conclusion each, None for one still running."""
        self.checks[f"sha-{number}"] = [{"status": "completed" if c else "in_progress", "conclusion": c} for c in conclusions]

    def wait_on(self, thread_id, *jobs, kind="monitor"):
        """The thread's run ended and T3 has it waiting on these background tasks."""
        self.threads[thread_id]["thread"].update(status="waiting", pendingBackgroundTasks=[
            {"taskId": job, "kind": kind, "awaited": True} for job in jobs])

    def fetch_checks(self, repo, sha):
        if self.github_down:
            raise httpx.ConnectError("no route")
        return self.checks.get(sha, []), []

    def merged(self, number):
        self.github[number].update(state="closed", merged=True)

    def run(self, thread_id, status="completed", said="", by="agent"):
        held = self.threads[thread_id]
        held["runs"] += 1
        self.now += 60
        held["items"].append({"type": "user_message", "createdBy": by, "updatedAt": iso(self.now), "text": "go"})
        held["run"] = {"runId": f"run-{held['runs']}", "status": status, "requestedAt": iso(self.now), "startedAt": iso(self.now),
                       "completedAt": None}
        self.now += 60
        if status in t3settle.BUSY:
            held["thread"]["activeRunId"] = held["run"]["runId"]
            return
        held["thread"].update(activeRunId=None, status=status, settled=False)
        held["run"]["completedAt"] = iso(self.now)
        if said:
            held["items"].append({"type": "assistant_message", "updatedAt": iso(self.now), "text": said})

    def call(self, env, name, arguments, timeout=60):
        self.calls.append((name, arguments))
        if name == "t3_project_read":
            return next(p for p in (HUB, APP) if p["id"] == arguments["projectId"])
        if name == "t3_thread_list":
            return {"threads": [{"threadId": k} for k, v in self.threads.items() if not v["thread"].get("settled")], "nextCursor": None}
        thread_id = arguments["threadId"]
        if thread_id in self.broken:
            raise RuntimeError("T3 is not answering")
        if thread_id not in self.threads:
            raise RuntimeError(json.dumps({"code": "thread_not_found", "message":
                                           f"Thread {thread_id} is no longer available. Did you mean `mcp:{thread_id}`?"}))
        held = self.threads[thread_id]
        if name == "t3_thread_organize":
            held["thread"]["settled"] = self.settles
            return {}
        if name == "t3_thread_send":
            self.sent.append((thread_id, arguments["message"], arguments["clientRequestId"]))
            return {}
        if name == "list_thread_pull_requests":
            return {"pullRequests": held["prs"], "nextCursor": None}
        if name == "t3_pending_request":
            return {"requestIds": []}
        still = [p for p in held["prs"] if p["state"] not in pulls.OVER]
        return json.loads(json.dumps({
            "thread": dict(held["thread"], pullRequests=still[:5], openPullRequestCount=len(still)),
            "recentRuns": [held["run"]] if held["run"] else [], "items": held["items"]}))

    def fetch(self, repo, number):
        if self.github_down:
            raise httpx.ConnectError("no route")
        return self.github[int(number)]


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        cards._kinds.clear()
        cards._unreadable.clear()
        cards._asks.clear()
        self.world = World()
        self.ask = mock.AsyncMock(return_value=brains.Turn(text="One line."))
        clock = mock.Mock(wraps=time)
        clock.time.side_effect = lambda: self.world.now
        for patch in (
            mock.patch("hub.parts.t3.t3link.call_tool", side_effect=lambda *a, **k: self.world.call(*a, **k)),
            mock.patch("hub.parts.t3.t3link.is_up", side_effect=lambda env, *a, **k: self.world.up),
            mock.patch.object(pulls, "fetch", side_effect=lambda *a: self.world.fetch(*a)),
            mock.patch.object(pulls, "fetch_checks", side_effect=lambda *a: self.world.fetch_checks(*a)),
            mock.patch.object(events, "publish"),
            mock.patch.object(watch.brains, "ask", self.ask),
            *(mock.patch.object(module, "time", clock) for module in (db, t3store, t3settle, tasks, cards, watch)),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def tick(self, after=0):
        self.world.now += after

        async def deliver(text, watched):
            pass

        asyncio.run(watch.check_once(deliver))
        asyncio.run(tasks.tidy())

    def launch(self, thread_id="mcp:a", project=APP, prs=(), status="completed", said="", **fields):
        self.world.thread(thread_id, project, prs, **fields)
        t3store.add_watch(thread_id, "box-a", "Timer app", "main")
        self.world.run(thread_id, status, said)
        self.tick()

    def state(self, thread_id="mcp:a"):
        return t3store.get_watch(thread_id)["state"]

    def card(self, thread_id="mcp:a"):
        return tasks.public(db.get_task(thread_id))

    def turns(self):
        return [call.args[1] for call in self.ask.call_args_list]

    def labels(self):
        return [o["label"] for o in self.card()["ask"]["options"]]

    def tap(self, label, thread_id="mcp:a"):
        watched, found = t3settle.answered(f"About \"{self.card(thread_id)['title']}\": {label}")
        self.assertEqual(watched["thread_id"], thread_id)
        return t3settle.answer(thread_id, found)


class TestPullRequestState(Case):
    def test_merged_on_github_settles_whatever_t3_kept(self):
        for number, cached in ((1, None), (2, "open")):
            with self.subTest(cached=cached):
                self.launch(f"mcp:{number}", HUB, [self.world.pr(number, "merged", cached=cached)])
                self.assertEqual(self.state(f"mcp:{number}"), "settled")
                self.assertEqual(self.card(f"mcp:{number}")["links"]["pr_state"], "merged")
        self.assertEqual(self.world.sent, [])

    def test_closed_without_a_merge_settles_too(self):
        self.launch(project=HUB, prs=[self.world.pr(1, "closed")])
        self.assertEqual(self.state(), "settled")

    def test_github_out_of_reach_waits_and_never_guesses(self):
        self.launch(project=HUB, prs=[self.world.pr(1, "merged")])
        self.world.threads["mcp:a"]["thread"]["settled"] = False
        self.world.github_down = True
        t3store.add_watch("mcp:a", "box-a", "Timer app", "main")
        self.world.run("mcp:a")
        for _ in range(5):
            self.tick(HOUR)
        self.assertEqual((self.state(), self.world.sent), ("done", []))
        self.world.github_down = False
        self.tick(HOUR)
        self.assertEqual(self.state(), "settled")

    def test_a_pull_request_past_the_five_shown_still_counts(self):
        prs = [self.world.pr(n, "merged") for n in range(1, 6)] + [self.world.pr(6)]
        self.launch(project=HUB, prs=prs)
        self.assertEqual(self.state(), "done")
        self.tick(HOUR)
        self.assertIn("/pull/6 is still open", self.world.sent[0][1])

    def test_a_short_list_is_unknown(self):
        with self.assertRaises(pulls.Unknown):
            self.world.thread("mcp:x")
            pulls.unfinished("box-a", {"threadId": "mcp:x", "openPullRequestCount": 2})

    def test_another_host_is_unknown(self):
        with self.assertRaises(pulls.Unknown):
            pulls.read({"number": 1, "repository": REPO, "host": "git.example.com", "url": "https://git.example.com/a/b/1"})

    def test_state_draft_conflict_and_merge_under_way_are_read(self):
        link = self.world.pr(1, draft=True, mergeable=False, labels=[{"name": "automerge"}])
        found = pulls.read(link)
        self.assertEqual([found[k] for k in ("state", "draft", "conflicts", "merging")], ["open", True, True, True])
        self.assertFalse(pulls.read(self.world.pr(2, mergeable=None))["conflicts"])


class TestFollowUps(Case):
    def test_an_open_pull_request_is_followed_up_until_it_merges(self):
        self.launch(project=HUB, prs=[self.world.pr(7)])
        self.assertEqual((self.state(), self.world.sent), ("done", []), "it gets a moment first")
        self.tick(HOUR)
        thread_id, message, _ = self.world.sent[0]
        self.assertIn(f"https://github.com/{REPO}/pull/7 is still open", message)
        self.assertIn("not Alex's approval", message)
        self.assertIn("NEEDS ALEX:", message)
        self.assertEqual((self.state(), self.card()["state"], self.card()["step"]), ("open", "working", "Finishing pull request 7"))
        self.world.merged(7)
        self.world.run("mcp:a")
        self.tick()
        self.assertEqual(self.state(), "settled")
        self.assertEqual(json.loads(t3settle.STATE.read_text()), {})
        self.assertEqual(self.turns(), [])

    def test_partner_work_gets_its_hour_and_no_second_report(self):
        self.launch(prs=[self.world.pr(7)])
        self.assertEqual(len(self.turns()), 1)
        self.tick(20 * 60)
        self.assertEqual(self.world.sent, [])
        self.tick(HOUR)
        self.assertEqual(len(self.world.sent), 1)
        self.world.merged(7)
        self.world.run("mcp:a")
        self.tick()
        self.tick(2 * HOUR)
        self.assertEqual((self.state(), len(self.turns())), ("settled", 1))

    def test_conflicts_are_named(self):
        self.launch(project=HUB, prs=[self.world.pr(7, mergeable=False)])
        self.tick(HOUR)
        self.assertIn("in conflict with its base", self.world.sent[0][1])

    def test_follow_ups_run_out_into_one_question(self):
        self.launch(project=HUB, prs=[self.world.pr(7), self.world.pr(8)])
        for _ in range(t3settle.FOLLOW_UPS):
            self.tick(HOUR)
            self.world.run("mcp:a")
            self.tick()
        self.assertEqual(self.state(), "done", "its last push gets time for its checks to start")
        self.tick(HOUR)
        self.assertEqual(self.state(), "held")
        self.assertEqual(self.card()["ask"]["question"],
                         "Timer app is finished, but pull requests 7 and 8 are still open. Should this be merged?")
        self.assertEqual(self.labels(), ["Merge it", "Drop it and stop asking"])
        for _ in range(20):
            self.tick(12 * HOUR)
        self.assertEqual((len(self.world.sent), len(self.turns())), (t3settle.FOLLOW_UPS, 1))
        self.assertEqual((self.state(), self.card()["state"]), ("held", "waiting"))
        self.assertIn("mcp:a", [t["id"] for t in tasks.listing()])

    def test_a_draft_is_followed_up_once(self):
        self.launch(project=HUB, prs=[self.world.pr(7, draft=True)])
        self.tick(HOUR)
        self.world.run("mcp:a")
        self.tick()
        self.tick(HOUR)
        self.assertEqual((len(self.world.sent), self.state()), (1, "held"))

    def test_the_threads_own_question_is_put_to_him(self):
        self.launch(project=HUB, prs=[self.world.pr(7)], said="Ready.\n\n**NEEDS ALEX: May I drop the old table?**")
        self.assertEqual((self.state(), self.world.sent), ("held", []))
        self.assertEqual(self.card()["ask"]["question"], "May I drop the old table?")
        self.assertEqual(self.labels(), ["Yes, tell the thread to go ahead", "Drop it and stop asking"])

    def test_its_question_is_read_without_a_pull_request_too(self):
        self.launch(project=HUB, said="NEEDS ALEX: May I drop the old table?")
        self.assertEqual((self.state(), self.card()["ask"]["question"]), ("held", "May I drop the old table?"))
        self.tap("Yes, tell the thread to go ahead")
        self.world.run("mcp:a", said="Dropped.")
        self.tick()
        self.assertEqual(self.state(), "settled")

    def test_a_merge_under_way_is_not_disturbed(self):
        pr = self.world.pr(7, auto_merge={"merge_method": "squash"}, updated_at=iso(self.world.now))
        self.launch(project=HUB, prs=[pr])
        self.tick(HOUR)
        self.assertEqual((self.world.sent, self.state()), ([], "done"))
        self.tick(2 * DAY)
        self.assertEqual(len(self.world.sent), 1)

    def test_a_message_that_does_not_arrive_is_tried_again_with_the_same_id(self):
        self.launch(project=HUB, prs=[self.world.pr(7)])
        real, ids = self.world.call, []

        def refuse(env, name, arguments, timeout=60):
            if name == "t3_thread_send":
                ids.append(arguments["clientRequestId"])
                raise RuntimeError("T3 is busy")
            return real(env, name, arguments, timeout)

        self.world.call = refuse
        for _ in range(6):
            self.tick(HOUR)
        self.assertEqual((len(ids), len(set(ids))), (t3settle.SEND_TRIES, 1))
        self.assertEqual((self.state(), self.labels()), ("held", ["Try again", "Drop it and stop asking"]))


    def test_a_count_that_cannot_be_kept_sends_nothing(self):
        self.launch(project=HUB, prs=[self.world.pr(7)])
        with mock.patch.object(t3settle, "_save", return_value=False):
            self.tick(HOUR)
        self.assertEqual(self.world.sent, [])


PR_WATCH = "pull-request-watch:github.com/example/app#7"


class TestWaitingOnABlindWatch(Case):
    """T3 says waiting and never wakes the thread, though GitHub is done with its pull request."""

    def waiting(self, pr=None, ci=("success",), job=PR_WATCH, kind="monitor", project=HUB, said=""):
        link = self.world.pr(7, **(pr or {}))
        self.world.ci(7, *ci)
        self.world.thread("mcp:a", project, [link])
        t3store.add_watch("mcp:a", "box-a", "Timer app", "main")
        self.world.run("mcp:a", said=said)
        self.world.wait_on("mcp:a", job, kind=kind)
        self.tick()

    def minutes(self, count):
        for _ in range(count):
            self.tick(60)

    def nudged_after_ten_minutes(self, words):
        self.minutes(9)
        self.assertEqual(self.world.sent, [])
        self.minutes(8)
        self.assertEqual(len(self.world.sent), 1)
        thread_id, message, _ = self.world.sent[0]
        self.assertIn(f"/pull/7 is still open and {words}", message)
        self.assertIn("You are still waiting", message)
        self.assertIn("not Alex's approval", message)
        self.assertIn("never by weakening or skipping a test", message)
        self.assertEqual((self.state(), self.card()["state"], self.turns()), ("open", "working", []))

    def test_failed_checks_reach_the_thread(self):
        self.waiting(ci=("success", "failure"))
        self.nudged_after_ten_minutes("its checks failed")

    def test_green_and_unmerged_reaches_the_thread(self):
        self.waiting()
        self.nudged_after_ten_minutes("its checks are green and it is not merged")

    def test_a_conflict_reaches_the_thread_even_while_checks_run(self):
        self.waiting(pr={"mergeable": False}, ci=(None,))
        self.nudged_after_ten_minutes("it is in conflict with its base")

    def test_running_checks_are_waited_for_however_long(self):
        self.waiting(ci=("failure", None))
        self.minutes(200)
        self.assertEqual((self.world.sent, self.state()), ([], "open"))
        self.world.ci(7, "failure", "success")
        self.minutes(20)
        self.assertEqual(len(self.world.sent), 1)

    def test_github_out_of_reach_never_guesses(self):
        self.world.github_down = True
        self.waiting(ci=("failure",))
        self.minutes(60)
        self.assertEqual((self.world.sent, self.state()), ([], "open"))

    def test_a_merge_under_way_is_left_to_github(self):
        self.waiting(pr={"auto_merge": {"merge_method": "squash"}, "updated_at": iso(self.world.now)})
        self.minutes(60)
        self.assertEqual(self.world.sent, [])

    def test_a_command_of_its_own_gets_an_hour(self):
        self.waiting(ci=("failure",), job="b1", kind="command")
        self.minutes(55)
        self.assertEqual(self.world.sent, [])
        self.minutes(15)
        self.assertEqual(len(self.world.sent), 1)
        self.assertIn("If it still does work you need, let it finish", self.world.sent[0][1])

    def test_work_of_its_own_is_left_alone(self):
        self.waiting(ci=("failure",), job="child", kind="subagent")
        self.minutes(120)
        self.assertEqual(self.world.sent, [])

    def test_it_asks_him_once_after_the_tries_are_spent(self):
        self.waiting(ci=("failure",))
        for _ in range(3 * 60):
            self.tick(60)
        self.assertEqual(len(self.world.sent), t3settle.FOLLOW_UPS)
        self.assertEqual(len({request for _, _, request in self.world.sent}), t3settle.FOLLOW_UPS)
        self.assertEqual((self.state(), len(self.turns())), ("held", 1))
        self.assertEqual(self.card()["ask"]["question"],
                         "Timer app: pull request 7 is still failing checks after several tries. Try again or let it go?")
        self.assertEqual(self.labels(), ["Try again", "Drop it and stop asking"])
        self.assertEqual(self.tap("Try again"), W["reply_sent"])
        self.assertIn("Alex wants it finished", self.world.sent[-1][1])

    def test_green_after_the_tries_asks_whether_to_merge(self):
        self.waiting()
        self.minutes(180)
        self.assertEqual(self.labels(), ["Merge it", "Drop it and stop asking"])
        self.assertEqual(len(self.turns()), 1)

    def test_a_held_thread_that_runs_again_is_watched_again(self):
        self.waiting(ci=("failure",))
        self.minutes(180)
        self.world.run("mcp:a")
        self.world.wait_on("mcp:a", PR_WATCH)
        self.tick(t3settle.HELD_EVERY_S)
        self.assertEqual((self.state(), self.card()["state"]), ("open", "working"))

    def test_merged_while_held_and_still_waiting_goes_back_to_the_watch(self):
        self.waiting(ci=("failure",))
        self.minutes(180)
        self.world.merged(7)
        self.tick(t3settle.HELD_EVERY_S)
        self.assertEqual(self.state(), "open")
        self.world.run("mcp:a")
        self.tick()
        self.assertEqual(self.state(), "settled")

    def test_its_own_question_comes_before_a_message(self):
        self.waiting(said="NEEDS ALEX: May I drop the old table?")
        self.minutes(30)
        self.assertEqual((self.world.sent, self.state()), ([], "held"))
        self.assertEqual(self.card()["ask"]["question"], "May I drop the old table?")
        self.minutes(30)
        self.assertEqual((self.state(), len(self.turns())), ("held", 1))

    def test_one_he_let_go_is_not_messaged(self):
        self.waiting(ci=("failure",))
        self.minutes(180)
        sent, self.world.settles = len(self.world.sent), False
        self.tap("Drop it and stop asking")
        for _ in range(12):
            self.tick(t3settle.RECHECK_S)
        self.assertEqual(len(self.world.sent), sent)

    def test_his_own_message_in_it_makes_it_his(self):
        self.waiting(ci=("failure",))
        self.minutes(16)
        self.world.run("mcp:a", by="user")
        self.world.wait_on("mcp:a", PR_WATCH)
        self.minutes(30)
        self.assertEqual((len(self.world.sent), self.state()), (1, "kept"))

    def test_partner_work_finished_after_a_message_is_still_reported(self):
        self.waiting(project=APP)
        self.minutes(16)
        self.assertEqual((len(self.world.sent), self.turns()), (1, []))
        self.world.merged(7)
        self.world.threads["mcp:a"]["thread"]["pendingBackgroundTasks"] = []
        self.world.run("mcp:a")
        self.tick()
        self.assertEqual(len(self.turns()), 1)

    def test_partner_work_that_ends_after_its_question_is_still_reported(self):
        self.waiting(project=APP, ci=("failure",))
        self.minutes(180)
        self.assertEqual((self.state(), len(self.turns())), ("held", 1))
        self.world.merged(7)
        self.tick(t3settle.HELD_EVERY_S)
        self.world.threads["mcp:a"]["thread"]["pendingBackgroundTasks"] = []
        self.world.run("mcp:a")
        self.tick()
        self.assertEqual(len(self.turns()), 2)

    def test_a_merge_its_watch_missed_is_told_once_then_settled(self):
        self.waiting(ci=(None,))
        self.world.merged(7)
        self.minutes(19)
        self.assertEqual(len(self.world.sent), 1)
        self.assertIn("/pull/7 is merged", self.world.sent[0][1])
        self.minutes(60)
        self.assertEqual((len(self.world.sent), self.state(), self.card()["state"]), (1, "settled", "done"))

    def test_a_watch_already_reported_as_done_is_looked_into_too(self):
        self.waiting(ci=("failure",))
        t3store.set_watch("mcp:a", "done", t3store.get_watch("mcp:a")["created"])
        self.tick(t3settle.RECHECK_S + 60)
        self.assertEqual((len(self.world.sent), self.state()), (1, "open"))


class TestIdleWithAPullRequest(Case):
    def test_running_checks_are_waited_for_then_failures_named(self):
        self.world.ci(7, None)
        self.launch(project=HUB, prs=[self.world.pr(7)])
        self.tick(3 * HOUR)
        self.assertEqual(self.world.sent, [])
        self.world.ci(7, "failure")
        self.tick(HOUR)
        self.assertIn("its checks failed", self.world.sent[0][1])

    def test_a_watch_t3_reports_does_not_protect_a_finished_pull_request(self):
        link = self.world.pr(7)
        link["watching"] = True
        self.launch(project=HUB, prs=[link])
        self.tick(HOUR)
        self.assertEqual(len(self.world.sent), 1)

    def test_failed_checks_on_partner_work_do_not_wait_an_hour(self):
        self.world.ci(7, "failure")
        self.launch(prs=[self.world.pr(7)])
        self.tick(20 * 60)
        self.assertEqual(len(self.world.sent), 1)


class TestChecks(unittest.TestCase):
    PR = {"conflicts": False, "head": "abc", "repo": REPO, "url": "u"}

    def problem(self, runs=(), statuses=(), **pr):
        with mock.patch.object(pulls, "fetch_checks", return_value=(list(runs), list(statuses))):
            return pulls.problem(dict(self.PR, **pr))

    def test_what_a_pull_request_waits_for(self):
        done = lambda conclusion: {"status": "completed", "conclusion": conclusion}
        running = {"status": "in_progress", "conclusion": None}
        self.assertEqual(self.problem(), pulls.GREEN)
        self.assertEqual(self.problem([done("success"), done("skipped"), done("neutral")]), pulls.GREEN)
        self.assertEqual(self.problem([done("failure"), running]), pulls.PENDING)
        self.assertEqual(self.problem([done("cancelled")]), pulls.FAILED)
        self.assertEqual(self.problem([done("cancelled"), done("success")]), pulls.GREEN)
        first, second = (dict(done(c), name="tests", started_at=f"2026-01-01T0{n}:00:00Z") for n, c in ((1, "failure"), (2, "success")))
        self.assertEqual(self.problem([second, first]), pulls.GREEN)
        self.assertEqual(self.problem([second, dict(first, name="lint")]), pulls.FAILED)
        self.assertEqual(self.problem(statuses=[{"state": "error"}]), pulls.FAILED)
        self.assertEqual(self.problem(statuses=[{"state": "pending"}]), pulls.PENDING)
        self.assertEqual(self.problem([running], conflicts=True), pulls.CONFLICTS)
        with self.assertRaises(pulls.Unknown):
            self.problem(head="")

    def test_a_token_without_check_runs_or_statuses_reads_the_workflow_runs(self):
        def get(path, params):
            if path.endswith(("/check-runs", "/status")):
                request = httpx.Request("GET", "https://api.github.com" + path)
                raise httpx.HTTPStatusError("no", request=request, response=httpx.Response(403, request=request))
            if path.endswith("/actions/runs"):
                return {"total_count": 1, "workflow_runs": [{"status": "completed", "conclusion": "failure"}]}
            raise AssertionError(path)

        with mock.patch.object(pulls, "_get", side_effect=get):
            self.assertEqual(pulls.problem(self.PR), pulls.FAILED)


class TestBrokenOff(Case):
    def test_a_failed_and_a_stopped_thread_ask_once(self):
        for status, words in (("failed", "failed"), ("interrupted", "stopped")):
            with self.subTest(status=status):
                self.ask.reset_mock()
                self.launch(f"mcp:{status}", HUB, status=status)
                card = self.card(f"mcp:{status}")
                self.assertEqual((self.state(f"mcp:{status}"), card["state"]), ("held", "waiting"))
                self.assertEqual(card["ask"]["question"], W[words].format(title="Timer app"))
                self.tick(DAY)
                self.assertEqual(len(self.turns()), 1)

    def test_work_merged_before_the_failure_is_finished_without_a_question(self):
        link = self.world.pr(7)
        self.launch(project=HUB, prs=[link], status="running")
        self.world.run("mcp:a")
        self.world.merged(7)
        self.world.github[7]["merged_at"] = iso(self.world.now + 60)
        self.world.now += 600
        self.woken("failed")
        self.tick()
        self.assertEqual((self.state(), self.card()["state"], self.turns()), ("settled", "done", []))

    def test_new_work_after_the_merge_is_still_asked_about(self):
        self.merged_long_ago("mcp:a")
        self.world.run("mcp:a", "failed")
        self.tick()
        self.assertEqual((self.state(), self.card()["state"]), ("held", "waiting"))

    def test_a_run_cut_off_after_its_own_merge_is_asked_about(self):
        self.merged_long_ago("mcp:a")
        self.woken("failed", merged_in_it=True)
        self.tick()
        self.assertEqual(self.state(), "held")

    def test_one_open_pull_request_beside_a_merged_one_is_asked_about(self):
        self.merged_long_ago("mcp:a")
        self.world.threads["mcp:a"]["prs"].append(self.world.pr(8))
        self.woken("failed")
        self.tick()
        self.assertEqual(self.state(), "held")

    def test_github_out_of_reach_holds_the_question_back(self):
        self.merged_long_ago("mcp:a")
        self.woken("failed")
        self.world.github_down = True
        self.tick()
        self.assertEqual((self.state(), self.turns()), ("done", []))
        self.world.github_down = False
        self.tick(HOUR)
        self.assertEqual((self.state(), self.card()["state"]), ("settled", "done"))

    def test_a_question_already_asked_goes_once_the_work_turns_out_merged(self):
        link = self.world.pr(7)
        self.launch(project=HUB, prs=[link], status="failed")
        self.assertEqual(self.state(), "held")
        self.world.merged(7)
        self.world.github[7]["merged_at"] = iso(self.world.now + 60)
        self.tick(HOUR)
        self.assertEqual((self.state(), self.card()["state"]), ("settled", "done"))

    def merged_long_ago(self, thread_id):
        self.world.thread(thread_id, HUB, [self.world.pr(7)])
        t3store.add_watch(thread_id, "box-a", "Timer app", "main")
        self.world.run(thread_id)
        self.world.merged(7)
        self.world.github[7]["merged_at"] = iso(self.world.now + 60)
        self.world.now += 600

    def woken(self, status, thread_id="mcp:a", merged_in_it=False):
        """A run T3 started itself, the way a finished background job does: no message of anyone's."""
        self.world.run(thread_id, status)
        held = self.world.threads[thread_id]
        held["items"] = [i for i in held["items"] if i["updatedAt"] != held["run"]["requestedAt"]]
        if merged_in_it:
            self.world.github[7]["merged_at"] = iso(self.world.now - 30)

    def test_failed_cards_of_threads_that_are_over_clear(self):
        for thread_id, fields in (("mcp:settled", {"settled": True}), ("mcp:later", {}), ("mcp:broken", {})):
            self.world.thread(thread_id, HUB, **fields)
            self.world.run(thread_id, "failed" if thread_id == "mcp:broken" else "completed")
        self.world.threads["mcp:settled"]["thread"]["settled"] = True
        for thread_id in ("mcp:settled", "mcp:later", "mcp:broken", "mcp:gone"):
            tasks.save(thread_id, {"title": thread_id, "state": "failed", "source": f"t3:{thread_id}", "machine": "box-a"})
        tasks.save("task-own", {"title": "Not a thread", "state": "failed"})
        self.tick(HOUR)
        states = {t["id"]: t["state"] for t in db.list_tasks()}
        self.assertEqual(states, {"mcp:settled": "done", "mcp:later": "done", "mcp:gone": "done", "mcp:broken": "failed",
                                  "task-own": "failed"})

    def test_resume_reaches_the_thread(self):
        self.launch(project=HUB, status="failed")
        self.assertEqual(self.tap("Resume it"), W["reply_sent"])
        self.assertIn("Alex wants it resumed", self.world.sent[0][1])
        self.assertEqual((self.state(), self.card()["state"], self.card()["ask"]), ("open", "working", None))
        self.tick(10)
        self.assertEqual(self.state(), "open", "the failed run is not read as the answer's own")
        self.world.run("mcp:a")
        self.tick()
        self.assertEqual(self.state(), "settled")


    def test_a_settled_thread_that_runs_again_and_fails_is_told(self):
        self.launch(project=HUB)
        self.world.now += HOUR
        self.world.run("mcp:a", "failed")
        self.tick()
        self.assertEqual((self.state(), len(self.turns())), ("held", 1))


class TestAnswers(Case):
    def held(self):
        self.launch(project=HUB, prs=[self.world.pr(7, draft=True)], said="NEEDS ALEX: Ship it?")

    def test_yes_is_carried_back_with_his_approval(self):
        self.held()
        self.assertEqual(self.tap("Yes, tell the thread to go ahead"), W["reply_sent"])
        self.assertIn("Ship it?\nHis answer is yes", self.world.sent[0][1])
        self.assertIsNone(t3settle.answered('About "Timer app": Yes, tell the thread to go ahead'))

    def test_merge_names_the_pull_requests_he_approved(self):
        self.launch(project=HUB, prs=[self.world.pr(7, draft=True)])
        self.tick(HOUR)
        self.world.run("mcp:a")
        self.tick()
        self.tick(HOUR)
        self.tap("Merge it")
        self.assertIn(f"merge https://github.com/{REPO}/pull/7 and said yes", self.world.sent[-1][1])

    def test_let_it_go_settles_and_never_asks_again(self):
        self.held()
        self.world.settles = False
        self.assertEqual(self.tap("Drop it and stop asking"), W["reply_let_go"])
        self.assertEqual((self.state(), self.card()["state"]), ("done", "done"))
        self.world.settles = True
        self.tick(HOUR)
        self.assertEqual((self.state(), self.world.sent), ("settled", []))

    def test_let_it_go_on_a_card_asked_before_still_settles(self):
        self.held()
        self.world.settles = False
        self.assertEqual(t3settle.answer("mcp:a", "Let it go"), W["reply_let_go"])
        self.assertEqual((self.state(), self.card()["state"]), ("done", "done"))

    def test_an_answer_that_does_not_arrive_keeps_the_question_with_a_new_id(self):
        self.held()
        before = self.card()["ask"]["id"]
        self.world.broken.add("mcp:a")
        self.assertEqual(self.tap("Yes, tell the thread to go ahead"), W["reply_failed"])
        self.assertEqual((self.state(), self.card()["ask"]["question"]), ("held", "Ship it?"))
        self.assertNotEqual(self.card()["ask"]["id"], before)
        self.world.broken.clear()
        self.assertEqual(self.tap("Yes, tell the thread to go ahead"), W["reply_sent"])

    def test_an_answer_means_the_same_without_the_state_file(self):
        self.held()
        t3settle.STATE.unlink()
        self.assertEqual(self.tap("Yes, tell the thread to go ahead"), W["reply_sent"])
        self.assertIn("Ship it?\nHis answer is yes", self.world.sent[0][1])

    def test_let_go_on_a_dead_box_is_never_asked_again(self):
        self.held()
        self.world.broken.add("mcp:a")
        self.world.up = False
        self.tap("Drop it and stop asking")
        self.tick(8 * DAY)
        self.assertEqual((self.state(), self.card()["state"], len(self.turns())), ("kept", "done", 1))

    def test_both_ways_the_apps_write_a_tap_are_known_and_nothing_else(self):
        self.held()
        self.assertTrue(t3settle.answered('About the task "Timer app", asking "Ship it?": Yes, tell the thread to go ahead'))
        for line in ('About "Timer app": Yes, tell the thread to go ahead. But wait a day', 'About "Other": Yes, tell the thread to go ahead', "yes", 'About "Timer app": Maybe'):
            self.assertIsNone(t3settle.answered(line), line)

    def test_two_cards_with_one_title_are_not_guessed_between(self):
        self.held()
        self.launch("mcp:b", HUB, status="failed")
        self.assertIsNone(t3settle.answered('About "Timer app": Drop it and stop asking'))
        self.assertTrue(t3settle.answered('About "Timer app": Resume it'))

    def line(self, text, source):
        return hisline.Line(text=text, source=source, section={"id": "main"}, conv="main", body=server.ChatIn(text=text, source=source))

    def test_a_chat_line_answers_without_a_brain_turn(self):
        self.held()
        with contextlib.ExitStack() as stack:
            for target in (server, devices):
                stack.enter_context(mock.patch.object(target, "get_config", return_value={"hub_token": "token"}))
            reply = asyncio.run(t3said.settled(self.line('About "Timer app": Yes, tell the thread to go ahead', "fleet")))
            self.assertEqual((reply["reply"], reply["backend"]), (W["reply_sent"], "t3"))
            self.assertIsNone(asyncio.run(t3said.settled(self.line("hello", "fleet"))))

    def test_a_locked_desk_may_not_answer(self):
        self.held()
        with mock.patch.object(lockguard, "for_turn", return_value=mock.Mock(restricted=True)):
            self.assertIsNone(asyncio.run(t3said.settled(self.line('About "Timer app": Yes, tell the thread to go ahead', "voice"))))
        self.assertEqual((self.state(), self.world.sent), ("held", []))


class TestHeld(Case):
    def setUp(self):
        super().setUp()
        self.launch(project=HUB, prs=[self.world.pr(7)], said="NEEDS ALEX: Ship it?")

    def test_it_settles_by_itself_once_merged(self):
        self.world.merged(7)
        self.tick(HOUR)
        self.assertEqual((self.state(), self.card()["state"]), ("settled", "done"))

    def test_a_new_run_puts_it_back_to_work(self):
        self.world.run("mcp:a", "running")
        self.tick(HOUR)
        self.assertEqual((self.state(), self.card()["state"]), ("open", "working"))

    def test_his_own_message_in_it_makes_it_his(self):
        self.world.run("mcp:a", "running", by="user")
        self.tick(HOUR)
        self.assertEqual((self.state(), self.card()["step"]), ("kept", W["step_taken"]))

    def test_it_does_not_hold_a_restart_or_a_self_test_fix(self):
        self.assertEqual(t3store.open_watches(), [])
        self.assertFalse(selftest.fix_running({"thread": "mcp:a"}))

    def test_diablo_knows_it_waits_on_him(self):
        block = threads.assemble(threads.Pick())
        self.assertIn("Timer app on box-a (waiting on him)", str(block))

    def test_a_card_something_else_wrote_over_asks_again(self):
        tasks.save("mcp:a", {"state": "done"})
        self.tick(HOUR)
        self.assertEqual(self.card()["ask"]["question"], "Ship it?")
        self.assertEqual(len(self.turns()), 1)

    def test_a_late_read_of_the_thread_leaves_the_question_up(self):
        stale = dict(t3store.get_watch("mcp:a"), state="open")
        cards.observe(stale, self.world.call("box-a", "t3_thread_read", {"threadId": "mcp:a"}))
        self.assertEqual(self.card()["state"], "waiting")

    def test_turned_off_the_card_closes(self):
        with mock.patch.object(t3settle.settings, "get", return_value="off"):
            self.tick(HOUR)
        self.assertEqual(self.card()["state"], "done")


class TestNothingIsDropped(Case):
    def test_a_week_undone_becomes_a_question(self):
        self.world.github_down = True
        self.launch(project=HUB, prs=[self.world.pr(7, "merged")])
        self.tick(6 * DAY)
        self.assertEqual(self.state(), "done")
        self.tick(2 * DAY)
        self.assertEqual((self.state(), self.labels()), ("held", ["Finish it", "Drop it and stop asking"]))
        self.assertIn("its pull request could not be checked", self.card()["ask"]["question"])

    def test_a_long_run_is_not_overdue(self):
        self.launch(project=HUB, status="running")
        for _ in range(10):
            self.tick(DAY)
        self.assertEqual(self.state(), "open")
        self.world.run("mcp:a")
        self.tick()
        self.assertEqual(self.state(), "settled")

    def test_a_box_that_stops_answering_is_asked_about(self):
        self.launch(project=HUB, status="running")
        self.tick(3 * DAY)
        self.world.broken.add("mcp:a")
        self.tick()
        self.assertEqual((self.state(), self.turns()), ("open", []), "one failed read after a long run is nothing")
        self.tick(DAY)
        self.assertEqual(self.state(), "open")
        self.tick(DAY)
        self.assertEqual(self.card()["ask"]["question"],
                         "box-a has not answered about Timer app for 2 days. Keep checking or let it go?")
        self.tap("Keep checking")
        self.tick(HOUR)
        self.assertEqual(self.state(), "open")
        self.tick(2 * DAY)
        self.assertEqual(self.state(), "held")
        self.world.broken.clear()
        self.world.run("mcp:a")
        self.tick(HOUR)
        self.tick()
        self.assertEqual(self.state(), "settled")

    def test_a_finished_thread_on_a_dead_box_is_asked_about_after_a_week(self):
        self.world.github_down = True
        self.launch(project=HUB, prs=[self.world.pr(7)])
        self.world.up = False
        self.tick(6 * DAY)
        self.assertEqual(self.state(), "done")
        self.tick(2 * DAY)
        self.assertEqual((self.state(), self.labels()), ("held", ["Keep checking", "Drop it and stop asking"]))

    def test_a_thread_t3_no_longer_has_is_gone(self):
        t3store.add_watch("missing", "box-a", "Typo", "main")
        self.tick()
        self.assertEqual(self.state("missing"), "open")
        self.tick(HOUR)
        self.assertEqual(self.state("missing"), "gone")

    def test_a_settled_thread_a_schedule_woke_is_settled_again(self):
        self.launch(project=HUB)
        self.assertEqual(self.state(), "settled")
        self.world.now += HOUR
        self.world.run("mcp:a")
        self.tick()
        self.assertEqual((self.state(), self.world.threads["mcp:a"]["thread"]["settled"]), ("settled", True))

    def test_a_thread_he_unsettled_or_wrote_in_stays_his(self):
        for thread_id, wrote in (("mcp:a", False), ("mcp:b", True)):
            with self.subTest(wrote=wrote):
                self.launch(thread_id, HUB)
                self.world.now += HOUR
                if wrote:
                    self.world.run(thread_id, by="user")
                self.world.threads[thread_id]["thread"]["settled"] = False
                self.tick()
                self.assertEqual(self.state(thread_id), "kept")


class TestProtections(Case):
    def test_his_own_threads_are_left_alone(self):
        for n, fields in enumerate(({"pinned": True}, {"snoozed": True}, {"parentThreadId": "mcp:p"}, {"createdBy": "user"})):
            with self.subTest(**fields):
                self.launch(f"mcp:{n}", HUB, [self.world.pr(n + 1)], **fields)
                self.tick(DAY)
                self.assertEqual(self.state(f"mcp:{n}"), "kept")
        self.assertEqual(self.world.sent, [])
        self.assertNotIn("t3_thread_organize", [name for name, _ in self.world.calls])

    def test_one_he_wrote_in_after_a_follow_up_is_his(self):
        self.launch(project=HUB, prs=[self.world.pr(7)])
        self.tick(HOUR)
        self.world.run("mcp:a", by="user")
        self.tick()
        self.assertEqual((self.state(), len(self.world.sent)), ("kept", 1))

    def test_one_he_steered_while_it_worked_is_still_finished(self):
        self.world.thread("mcp:a", HUB, [self.world.pr(7)])
        t3store.add_watch("mcp:a", "box-a", "Timer app", "main")
        self.world.run("mcp:a", "running")
        self.tick()
        self.world.run("mcp:a", by="user")
        self.tick()
        self.tick(HOUR)
        self.assertEqual((self.state(), len(self.world.sent)), ("open", 1))

    def test_one_he_wrote_in_while_it_could_not_be_read_is_his(self):
        self.launch(project=HUB, prs=[self.world.pr(7)])
        self.world.broken.add("mcp:a")
        self.tick(601)
        self.world.run("mcp:a", by="user")
        self.tick(601)
        self.world.broken.clear()
        self.tick(601)
        self.assertEqual((self.state(), self.world.sent), ("kept", []))

    def test_a_request_he_leaves_stops_blocking_restarts(self):
        self.launch(project=HUB, status="running", pendingRequestCount=1)
        with mock.patch.object(selfrestart, "time", t3settle.time):
            self.assertEqual(len(selfrestart.thread_reasons(selfrestart.watched())), 1)
            self.tick(2 * DAY)
            self.assertEqual((self.state(), selfrestart.thread_reasons(selfrestart.watched())), ("asking", []))

    def test_running_work_is_not_messaged(self):
        self.launch(project=HUB, prs=[self.world.pr(7)])
        self.world.run("mcp:a", "running")
        self.tick(DAY)
        self.assertEqual((self.state(), self.world.sent), ("done", []))

    def test_a_request_that_comes_up_later_is_shown(self):
        self.launch(project=HUB, prs=[self.world.pr(7)])
        self.world.threads["mcp:a"]["thread"]["pendingRequestCount"] = 1
        self.tick(HOUR)
        self.tick()
        self.assertEqual((self.state(), self.card()["state"]), ("asking", "waiting"))
        self.tick()
        self.assertEqual((self.state(), len(self.turns())), ("asking", 1))

    def test_turned_off_nothing_is_sent_settled_or_asked(self):
        with mock.patch.object(t3settle.settings, "get", return_value="off"):
            self.launch(project=HUB, status="failed")
            self.launch("mcp:b", HUB, [self.world.pr(7)])
            self.tick(DAY)
        self.assertEqual((self.state(), self.card()["state"]), ("done", "failed"))
        self.assertEqual((self.state("mcp:b"), self.world.sent), ("done", []))

    def test_new_work_in_a_watched_thread_starts_the_count_anew(self):
        self.launch(project=HUB, prs=[self.world.pr(7, draft=True)], said="NEEDS ALEX: Ship it?")
        t3store.add_watch("mcp:a", "box-a", "Timer app", "main")
        self.assertEqual(t3settle.record_of(t3store.get_watch("mcp:a")), {"created": t3store.get_watch("mcp:a")["created"]})


class TestWatchTool(Case):
    def test_an_id_without_its_prefix_is_put_right(self):
        self.world.thread("mcp:a")
        self.assertEqual(watching.real_thread_id("box-a", "a"), "mcp:a")
        self.assertEqual(watching.real_thread_id("box-a", "mcp:a"), "mcp:a")
        self.world.thread("plain")
        self.assertEqual(watching.real_thread_id("box-a", "plain"), "plain")


if __name__ == "__main__":
    unittest.main()
