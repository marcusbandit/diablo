"""Carry every T3 thread the hub watched to its end: work finished, pull request merged, thread settled.

T3 settles a thread by itself only when its pull request merges after the thread's last message, or
after seven idle days. Hub threads usually get a message after the merge, so T3 keeps them in the
sidebar, and a thread that stopped halfway stays there too. So the hub owns a watched thread until it
is settled. advance() takes one finished thread a step further:

    settled   its last run completed, nothing runs, waits or is queued, and GitHub says none of its pull
              requests is open (hub/parts/t3/pulls.py). Partner work waits PARTNER_GRACE_S first, so the owner can read it.
    open      a pull request really is open and needs the thread (pulls.problem: conflicts, failed checks, or
              green and not merged): the hub sends the thread a message to finish the job under its own repo's
              rules and watches it again, at most FOLLOW_UPS times. The hub never merges.
    held      only the owner can say: the thread wrote a NEEDS line with his name, its pull requests are still drafts
              or still not through after the follow-ups, its run failed or was stopped with the work not merged
              (work_landed), it stayed undone for OVERDUE_S, or its box stopped answering. The task card waits with one question and its
              options. answer() carries his pick back to the thread; his own words reach it through Diablo.
    done      not yet: partner grace, a run going, checks or a merge under way, GitHub out of reach. Read
              again every RECHECK_S for as long as it takes.
    kept      the owner's: pinned or snoozed, a child thread, one he started, wrote in again or unsettled.
    gone      T3 no longer has the thread.

A thread that waits on T3's pull request watch, or on a command of its own, counts as working, yet the watch
goes blind when T3 cannot reach GitHub. stalled() covers that: GitHub done with the pull request for
WATCH_WAIT_S (COMMAND_WAIT_S when a command is running, which may have more to do) gets a message too, from
the same count, and the same question in the end. One whose watched pull requests are all merged or closed
is told so once, and settled when it still waits after that.

A settled thread that a scheduled task wakes again is picked up once more by revive(). What the hub did for
a thread (its follow-ups and the open question) is in STATE, dropped once the thread is settled, kept or gone.
A failed card whose thread came to its end some other way is closed by clear().
"""

import datetime
import json
import logging
import os
import re
import threading
import time
from pathlib import Path

from ... import db, owner, parts, questions, settings, tasks, watchlist
from . import pulls, store, t3link, threadstate

logger = logging.getLogger(__name__)

ENABLED_KEY = "t3.auto_settle"
STATE = Path(os.environ.get("DIABLO_T3FINISH_STATE") or Path.home() / ".local" / "state" / "diablo" / "t3-finish.json")
RECHECK_S = 600
HELD_EVERY_S = 120
OVERDUE_S = 7 * 86400
PARTNER_GRACE_S = 3600
FOLLOW_AFTER_S = 600
FOLLOW_UPS = 3
WATCH_WAIT_S = 600
COMMAND_WAIT_S = 3600
LOOK_S = 300
WATCH_TASK = "pull-request-watch:"
MERGING_S = 86400
SEND_TRIES = 3
LIST_PAGES = 10
MESSAGE_PAGES = 5
BUSY = {"running", "queued", "pending", "starting", "requested", "preparing"}
WAIT, KEEP, ASK = "wait", "keep", "ask"
SAID = {pulls.CONFLICTS: "it is in conflict with its base", pulls.FAILED: "its checks failed",
        pulls.GREEN: "its checks are green and it is not merged"}
NEEDS_LINE = f"NEEDS {owner.called().upper()}: <one short question he can answer with yes>"
NEEDS = re.compile(rf"^[\s>*_`-]*NEEDS {re.escape(owner.called().upper())}[*_`]*\s*:[*_`]*\s*(\S.*?)[\s*_`]*$", re.MULTILINE)

WORDS = {
    "ship": "{title} is finished, but {prs} still open. Should this be merged?",
    "stuck": "{title}: {prs} still {why} after several tries. Try again or let it go?",
    "why_red": "failing checks",
    "why_conflicts": "in conflict with the base branch",
    "failed": "{title} failed before it finished. Resume it or let it go?",
    "stopped": "{title} was stopped before it finished. Resume it or let it go?",
    "overdue": "{title} is still open after a week because {why}. Finish it or let it go?",
    "unsent": "{title} is not finished and could not be reached. Try again or let it go?",
    "lost": "{machine} has not answered about {title} for {days} days. Keep checking or let it go?",
    "opt_ship": "Merge it",
    "opt_resume": "Resume it",
    "opt_finish": "Finish it",
    "opt_retry": "Try again",
    "opt_keep": "Keep checking",
    "opt_yes": "Yes, tell the thread to go ahead",
    "opt_let_go": questions.LET_GO,
    "step_waiting": "Waiting for your answer",
    "step_finishing": "Finishing {prs_short}",
    "step_resumed": "Carrying on",
    "step_taken": "Taken over by you",
    "step_let_go": "Let go",
    "step_settled": "Wrapped up",
    "reply_sent": "I passed your answer on.",
    "reply_let_go": "I have let it go.",
    "reply_keep": "I will keep checking.",
    "reply_failed": "Your answer did not get through, so the question is still waiting.",
}
OPTION = {"ship": "opt_ship", "stuck": "opt_retry", "thread": "opt_yes", "failed": "opt_resume", "stopped": "opt_resume",
          "overdue": "opt_finish", "unsent": "opt_retry", "lost": "opt_keep"}
WHY = {
    "github": "its pull request could not be checked",
    "settle": "T3 would not settle it",
    "merging": "its pull request has not merged yet",
    "other": "it never came to rest",
}

OWNS = (
    "You own your pull request until it is merged. Wait for its checks with gh in a background command, never only "
    "with T3's pull request watch. When a check fails, read its log, fix the cause and push, never by weakening or "
    "skipping a test. When it conflicts, update from main and resolve. Never end on failed or running checks. "
)
RULES = owner.fill(OWNS + (
    "Work under this repo's own rules (AGENTS.md, CLAUDE.md): resolve conflicts, get the checks green, do the review the "
    "rules ask for and fix what it finds, merge when the rules let you merge it yourself, clean up after yourself, and say "
    "plainly at the end that it is merged. A pull request nobody wants any more is closed with a reason instead. "
    "If you may not or cannot merge it, because it waits for {owner}'s approval, deletes data, migrates stored data or "
    "changes a public interface, leave it open and end your reply with exactly one line: "
    + NEEDS_LINE
))
MESSAGES = owner.fill_all({
    "follow": "Diablo's hub here. Your last run ended, but this work is not finished: {prs}. Please carry it to the end. "
              "This message is not {owner}'s approval of anything. " + RULES,
    "stalled": "Diablo's hub here. You are still waiting, but GitHub has nothing left to wait for: {prs}. T3's watch may "
               "never wake you, so stop it and carry this to the end now. This message is not {owner}'s approval of "
               "anything. " + RULES,
    "waiting": "Diablo's hub here. A command of yours is still running while GitHub is done with your pull request: {prs}. "
               "If the command only waits for GitHub, stop it and carry this to the end now. If it still does work you "
               "need, let it finish and then do so. This message is not {owner}'s approval of anything. " + RULES,
    "landed": "Diablo's hub here. You are still waiting on a pull request that is over: {prs}. T3's watch may never wake "
              "you, so stop it, do what is left after the merge under this repo's own rules, and say plainly how it "
              "ended. This message is not {owner}'s approval of anything.",
    "ship": "{owner} was asked whether to merge {prs} and said yes. That is his approval for those pull requests. " + RULES,
    "thread": "You asked {owner}: {question}\nHis answer is yes. Carry on with it and finish the job. " + RULES,
    "resume": "Your last run ended before the work was finished. {owner} wants it resumed: pick it up where it stopped and "
              "carry it to the end. " + RULES,
    "finish": "This work has been left undone for a while. {owner} wants it finished: see where it stands and carry it to "
              "the end. " + RULES,
})
SENDS = {"ship": "ship", "stuck": "finish", "thread": "thread", "failed": "resume", "stopped": "resume", "overdue": "finish", "unsent": "finish"}

_file = threading.Lock()
_step = threading.RLock()
_revived = [0.0]
_cleared = [0.0]


class Step(str):
    """The watch's new state, with the question it put on the card when that is held."""

    ask = None
    reason = ""


def step(state, ask=None, reason=""):
    out = Step(state)
    out.ask, out.reason = ask, reason
    return out


def enabled():
    return str(settings.get(ENABLED_KEY) or "on").strip().lower() not in ("0", "off", "false", "no")


def _load():
    try:
        found = json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def _save(records):
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(records))
        tmp.replace(STATE)
        return True
    except OSError:
        logger.exception("could not keep what was done for the T3 threads")
        return False


def record_of(watch):
    """The thread's record, or a blank one. One made for an earlier watch does not count: whoever watched
    the thread again gave it new work."""
    with _file:
        found = _load().get(watch["thread_id"]) or {}
    return dict(found) if found.get("created") == watch["created"] else {"created": watch["created"]}


def keep_record(thread_id, record):
    """Keep the thread's record, or drop it with None. Whether that worked."""
    with _file:
        records = _load()
        if record is None:
            if records.pop(thread_id, None) is None:
                return True
        else:
            records[thread_id] = record
        return _save(records)


def _mark(watch, state, record=None):
    if not store.set_watch(watch["thread_id"], state, watch["created"]):
        logger.info("t3 thread %s was watched again meanwhile, left to its new watch", watch["thread_id"])
        return step("open")
    keep_record(watch["thread_id"], record if state in ("done", "open", "held") else None)
    return step(state)


def _time(value):
    try:
        return datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp() if value else 0.0
    except ValueError:
        return 0.0


def latest_run(data):
    runs = (data or {}).get("recentRuns") or []
    return runs[0] if runs and isinstance(runs[0], dict) else {}


def not_found(error):
    return "thread_not_found" in str(error)


def blocker(data):
    """(why, outcome) when the thread cannot be settled whatever its pull requests say, or None. WAIT means
    read it again later, KEEP means leave it to the owner for good, ASK means its run broke off."""
    thread = (data or {}).get("thread") or {}
    if not thread:
        return "unreadable", WAIT
    if thread.get("settled") or thread.get("archived"):
        return "already settled", KEEP
    if thread.get("pinned") or thread.get("snoozed"):
        return f"pinned or snoozed by {owner.called()}", KEEP
    if thread.get("parentThreadId"):
        return "a child thread", KEEP
    if thread.get("createdBy") == "user":
        return f"started by {owner.called()}", KEEP
    if int(thread.get("pendingRequestCount") or 0) or thread.get("waitingForInput"):
        return f"waits on {owner.called()}", WAIT
    run = latest_run(data)
    status = str(run.get("status") or thread.get("status") or "")
    if (thread.get("activeRunId") or threadstate.waits_on_itself(thread) or str(thread.get("status") or "") in BUSY
            or status in BUSY):
        return "still working", WAIT
    if status != "completed":
        return f"its last run ended {status or 'unknown'}", ASK
    return None


def messages_since(watch, since, most=MESSAGE_PAGES, chars=1):
    """The thread's messages newer than since, newest page first."""
    found, before = [], None
    for _ in range(most):
        page = t3link.call_tool(watch["env"], "t3_thread_read", {
            "threadId": watch["thread_id"], "limit": 50, "maxCharsPerItem": chars, "runLimit": 1,
            **({"beforePosition": before} if before is not None else {})}, 20)
        items = [i for i in (page or {}).get("items") or [] if isinstance(i, dict)]
        found += [i for i in items if _time(i.get("updatedAt")) > since]
        earlier = page.get("earlierPosition") if isinstance(page, dict) else None
        if not items or _time(items[0].get("updatedAt")) <= since or not isinstance(earlier, int) or earlier == before:
            break
        before = earlier
    return found


def owner_came_back(watch, data, since):
    """True when the owner wrote in the thread after since, when the hub last had it at rest: it is his again.
    A word of his while its work still ran only steered it, and the thread stays the hub's to finish."""
    since = float(since or 0)
    run = latest_run(data)
    if max(_time(run.get("requestedAt") or run.get("startedAt")), _time(run.get("completedAt"))) <= since:
        return False
    return any(i.get("type") == "user_message" and i.get("createdBy") == "user" for i in messages_since(watch, since))


def needs_owner(watch, data):
    """The question the thread put to him in the last words of its latest run, or an empty string."""
    began = _time(latest_run(data).get("requestedAt") or latest_run(data).get("startedAt"))
    items = messages_since(watch, began - 1, most=1, chars=20000)
    said = [i for i in items if i.get("type") == "assistant_message" and str(i.get("text") or "").strip()]
    last = max(said, key=lambda i: (_time(i.get("updatedAt")), i.get("position") or 0), default=None)
    found = NEEDS.findall(str(last["text"])) if last else []
    return found[-1].strip() if found else ""


def work_landed(watch, data):
    """Whether a thread whose last run broke off had its work merged all the same: every pull request it has is
    over, at least one of them merged, nobody gave it anything new since, and the run was not cut off in between.
    What fails after that, such as a finished background job that wakes the thread again, is nothing to ask
    him about. Raises pulls.Unknown."""
    merged = _time(pulls.landed(watch["env"], dict((data or {}).get("thread") or {}, threadId=watch["thread_id"])))
    if not merged:
        return False
    run = latest_run(data)
    began, ended = _time(run.get("requestedAt") or run.get("startedAt")), _time(run.get("completedAt"))
    if began < merged and not (ended and ended <= merged):
        return False
    return not any(i.get("type") == "user_message" for i in messages_since(watch, merged))


def _numbers(prs):
    repos = {p["repo"] for p in prs}
    names = [str(p["number"]) if len(repos) == 1 else f"{p['number']} in {p['repo'].split('/')[-1]}" for p in prs]
    noun = "pull request" if len(names) == 1 else "pull requests"
    return f"{noun} {names[0] if len(names) == 1 else ', '.join(names[:-1]) + ' and ' + names[-1]}"


def _open_prs(prs):
    return f"{_numbers(prs)} {'is' if len(prs) == 1 else 'are'}"


def _described(stuck):
    """The pull requests that need the thread, with their addresses, for the thread itself."""
    return "; ".join(f"{p['url']} is still open{' as a draft' if p['draft'] else ''} and {SAID[problem]}"
                     for p, problem in stuck)


def settle(env, thread_id):
    """Ask T3 to settle the thread and read it back: a queued message can leave it active."""
    t3link.call_tool(env, "t3_thread_organize", {"threadId": thread_id, "action": "settle"}, 15)
    data = t3link.call_tool(env, "t3_thread_read", {"threadId": thread_id, "limit": 1, "maxCharsPerItem": 1,
                                                    "runLimit": 1}, 15)
    return bool(((data or {}).get("thread") or {}).get("settled"))


def advance(watch, data, kind=None, now=None):
    """Take a watched thread whose run ended one step further. A Step: the watch's new state, and the question
    it put to the owner when that is held."""
    if not enabled():
        return _mark(watch, "done", record_of(watch))
    now = now or time.time()
    with _step:
        record = record_of(watch)
        record.setdefault("since", now)
        try:
            return _advance(watch, data, record, kind or (db.get_task(watch["thread_id"]) or {}).get("kind"), now)
        except Exception as error:
            logger.info("t3 thread %s on %s not carried further: %s", watch["thread_id"], watch["env"], error)
            return _later(watch, record, "other", data, now)


def _advance(watch, data, record, kind, now):
    thread, run = (data or {}).get("thread") or {}, latest_run(data)
    found = blocker(data)
    if found and found[0] == "already settled":
        return _finished(watch, "settled")
    if found and found[1] == KEEP:
        logger.info("t3 thread %s on %s stays unsettled: %s", watch["thread_id"], watch["env"], found[0])
        return _finished(watch, "kept", WORDS["step_taken"])
    if found and found[0] == f"waits on {owner.called()}":
        return _mark(watch, "open", record)
    if found and found[1] == WAIT:
        out = _stalled(watch, data, record, now) if found[0] == "still working" else None
        return out or _mark(watch, "done", dict(record, since=now))
    if record.get("mine_at") and owner_came_back(watch, data, record["mine_at"]):
        logger.info("t3 thread %s on %s is %s's again, left unsettled", watch["thread_id"], watch["env"], owner.called())
        return _finished(watch, "kept", WORDS["step_taken"])
    if record.get("let_go"):
        return _settle(watch, record, now)
    if found:
        try:
            if work_landed(watch, data):
                logger.info("t3 thread %s on %s broke off after its work was merged", watch["thread_id"], watch["env"])
                return _settle(watch, record, now, data)
        except pulls.Unknown as error:
            logger.info("t3 thread %s on %s waits, its pull requests are unclear: %s", watch["thread_id"], watch["env"], error)
            return _later(watch, record, "github", data, now)
        reason = "failed" if str(run.get("status") or thread.get("status")) == "failed" else "stopped"
        return hold(watch, record, reason, WORDS[reason].format(title=_title(watch, thread)), data, now)
    try:
        prs, asked = pulls.unfinished(watch["env"], dict(thread, threadId=watch["thread_id"]))
    except pulls.Unknown as error:
        logger.info("t3 thread %s on %s waits, its pull requests are unclear: %s", watch["thread_id"], watch["env"], error)
        return _later(watch, record, "github", data, now)
    _card_pr(watch, asked)
    question = needs_owner(watch, data)
    if question:
        return hold(watch, record, "thread", question, data, now, prs)
    if prs:
        return _unmerged(watch, data, record, prs, kind, now)
    finished = _time(run.get("completedAt"))
    if kind != "self_improvement" and finished and now - finished < PARTNER_GRACE_S:
        return _mark(watch, "done", record)
    return _settle(watch, record, now, data)


def _title(watch, thread=None):
    return str(watch["title"] or (thread or {}).get("title") or "A thread")[:80]


def _card_pr(watch, asked):
    """T3's missing or old state on the card's pull request gives way to GitHub's."""
    card = db.get_task(watch["thread_id"])
    links = (card or {}).get("links") or {}
    real = next((p for p in asked if p["number"] == links.get("pr_number") and p["url"] == links.get("pr")), None)
    if real and links.get("pr_state") != real["state"]:
        tasks.save(watch["thread_id"], {"links": {"pr_state": real["state"]}})


def _finished(watch, state, line=None):
    """The end of the hub's part: the record goes, and a card still running, waiting or failed is closed with it."""
    out = _mark(watch, state)
    card = db.get_task(watch["thread_id"])
    if out == state and card and card.get("state") != "done":
        tasks.save(watch["thread_id"], {"state": "done", "step": line or WORDS["step_settled"]})
    return out


def _settle(watch, record, now, data=None):
    try:
        if settle(watch["env"], watch["thread_id"]):
            logger.info("settled t3 thread %s on %s", watch["thread_id"], watch["env"])
            return _finished(watch, "settled", WORDS["step_let_go"] if record.get("let_go") else None)
        logger.info("t3 thread %s on %s did not settle, trying again later", watch["thread_id"], watch["env"])
    except Exception as error:
        logger.info("could not settle t3 thread %s on %s: %s", watch["thread_id"], watch["env"], error)
    if record.get("let_go"):
        if now - record["let_go"] > OVERDUE_S:
            return _finished(watch, "kept", WORDS["step_let_go"])
        return _mark(watch, "done", record)
    return _later(watch, record, "settle", data, now)


def _later(watch, record, why, data, now):
    """Nothing to do yet. After OVERDUE_S of that, the owner is asked instead of the thread being dropped."""
    if now - record["since"] <= OVERDUE_S:
        return _mark(watch, "done", record)
    thread = (data or {}).get("thread") or {}
    return hold(watch, record, "overdue", WORDS["overdue"].format(title=_title(watch, thread), why=WHY[why]), data, now)


def _stuck(prs, now):
    """(pull request, problem) for each open one that needs its thread: one that is merging by itself does not."""
    found = []
    for p in prs:
        problem = pulls.problem(p)
        merging = p["merging"] and problem == pulls.GREEN and now - _time(p["updated"]) < MERGING_S
        if problem != pulls.PENDING and not merging:
            found.append((p, problem))
    return found


def _seen(record, stuck, now):
    """When these pull requests were first seen needing the thread just as they do now."""
    sign = " ".join(sorted(f"{p['url']}@{p['head']}:{problem}" for p, problem in stuck))
    return _since(record, sign, now)


def _since(record, sign, now):
    if record.get("stuck") != sign:
        record.update(stuck=sign, stuck_at=now)
    return float(record["stuck_at"])


def _spent(record, stuck):
    sent = int(record.get("sent") or 0)
    return sent >= FOLLOW_UPS or bool(sent) and all(p["draft"] and problem == pulls.GREEN for p, problem in stuck)


def _unmerged(watch, data, record, prs, kind, now):
    """A finished run that left a pull request open: wait while GitHub is busy with it, follow up, or ask him."""
    thread = (data or {}).get("thread") or {}
    try:
        stuck = _stuck(prs, now)
    except pulls.Unknown as error:
        logger.info("t3 thread %s on %s waits, its checks are unclear: %s", watch["thread_id"], watch["env"], error)
        return _later(watch, record, "github", data, now)
    if not stuck:
        record.pop("stuck", None)
        return _later(watch, record, "merging", data, now)
    seen = _seen(record, stuck, now)
    ended = _time(latest_run(data).get("completedAt")) or _time(thread.get("updatedAt"))
    if _spent(record, stuck):
        if now - max(seen, ended) < FOLLOW_AFTER_S:
            return _mark(watch, "done", record)
        return _give_up(watch, data, record, stuck, now)
    readable = (kind != "self_improvement" and not record.get("sent")
                and all(problem == pulls.GREEN for _, problem in stuck))
    early = now - ended < (PARTNER_GRACE_S if readable else FOLLOW_AFTER_S)
    if early or any(p["watching"] for p, _ in stuck) and now - seen < WATCH_WAIT_S:
        return _mark(watch, "done", record)
    return _follow_up(watch, data, record, stuck, "follow", now) or _mark(watch, "done", record)


def _follow_up(watch, data, record, stuck, message, now):
    """Message the thread about what needs it. A Step, or None when the message did not go out."""
    sent, run = int(record.get("sent") or 0), latest_run(data).get("runId") or ""
    prs = [p for p, _ in stuck]
    request = f"finish-{watch['thread_id']}-{run}-{sent}"
    line = WORDS["step_finishing"].format(prs_short=_numbers(prs))
    if send(watch, record, MESSAGES[message].format(prs=_described(stuck)), line, now, request, run):
        logger.info("followed up t3 thread %s on %s, %s of %s: %s", watch["thread_id"], watch["env"], sent + 1,
                    FOLLOW_UPS, _described(stuck))
        return step("open")
    if int(record.get("unsent") or 0) >= SEND_TRIES:
        title = _title(watch, (data or {}).get("thread"))
        return hold(watch, record, "unsent", WORDS["unsent"].format(title=title), data, now, prs)
    return None


def _give_up(watch, data, record, stuck, now):
    """The tries are spent: ask him whether to merge what is green, or whether to try what is not once more."""
    title = _title(watch, (data or {}).get("thread"))
    broken = [(p, problem) for p, problem in stuck if problem != pulls.GREEN]
    if not broken:
        prs = [p for p, _ in stuck]
        return hold(watch, record, "ship", WORDS["ship"].format(title=title, prs=_open_prs(prs)), data, now, prs)
    prs = [p for p, _ in broken]
    why = WORDS["why_red" if any(problem == pulls.FAILED for _, problem in broken) else "why_conflicts"]
    return hold(watch, record, "stuck", WORDS["stuck"].format(title=title, prs=_open_prs(prs), why=why), data, now, prs)


def waits_on_a_watch(data):
    """How long a waiting thread gets to act on a pull request that needs it, or None when it waits on something
    that is still its own work: a subagent, a child thread, a running turn."""
    thread = (data or {}).get("thread") or {}
    if (str(thread.get("status") or "") != "waiting" or thread.get("activeRunId") or thread.get("blockedOnThreadWait")
            or not latest_run(data).get("completedAt")):
        return None
    jobs = [j for j in thread.get("pendingBackgroundTasks") or [] if isinstance(j, dict) and j.get("awaited") is not False]
    if not jobs or any(j.get("kind") not in ("monitor", "command") for j in jobs):
        return None
    return WATCH_WAIT_S if all(str(j.get("taskId") or "").startswith(WATCH_TASK) for j in jobs) else COMMAND_WAIT_S


def stalled(watch, data, now=None):
    """A thread that waits while GitHub is already done with its pull request. A Step when the hub messaged it
    or put a question to him, else None."""
    if not enabled() or waits_on_a_watch(data) is None:
        return None
    found = blocker(data)
    if not found or found[0] != "still working":
        return None
    now = now or time.time()
    with _step:
        record = record_of(watch)
        before = dict(record)
        try:
            out = _stalled(watch, data, record, now)
        except Exception as error:
            logger.info("t3 thread %s on %s waiting, not looked into: %s", watch["thread_id"], watch["env"], error)
            return None
        if out is None and record != before:
            keep_record(watch["thread_id"], record)
        return out


def _stalled(watch, data, record, now):
    grace = waits_on_a_watch(data)
    if grace is None or record.get("let_go") or now - float(record.get("looked_at") or 0) < LOOK_S:
        return None
    record["looked_at"] = now
    try:
        prs, asked = pulls.unfinished(watch["env"], dict(data["thread"], threadId=watch["thread_id"]))
        stuck = _stuck(prs, now)
    except pulls.Unknown as error:
        logger.info("t3 thread %s on %s waiting, GitHub is unclear: %s", watch["thread_id"], watch["env"], error)
        return None
    _card_pr(watch, asked)
    if asked and not prs and grace == WATCH_WAIT_S:
        return _landed(watch, data, record, asked, now)
    if not stuck:
        record.pop("stuck", None)
        return None
    since = max(_seen(record, stuck, now), _time(latest_run(data).get("completedAt")), float(record.get("mine_at") or 0))
    if now - since < grace:
        return None
    if record.get("mine_at") and owner_came_back(watch, data, record["mine_at"]):
        return _finished(watch, "kept", WORDS["step_taken"])
    question = needs_owner(watch, data)
    if question:
        return hold(watch, record, "thread", question, data, now, [p for p, _ in stuck])
    if _spent(record, stuck):
        return _give_up(watch, data, record, stuck, now)
    if not record.get("sent") and watch["state"] == "open":
        record["unreported"] = True
    return _follow_up(watch, data, record, stuck, "stalled" if grace == WATCH_WAIT_S else "waiting", now)


def _landed(watch, data, record, asked, now):
    """A thread on T3's watch whose pull requests are all over. One word to it, then it is settled."""
    run = latest_run(data)
    seen = _since(record, "over " + " ".join(sorted(p["url"] for p in asked)), now)
    if now - max(seen, _time(run.get("completedAt")), float(record.get("mine_at") or 0)) < WATCH_WAIT_S:
        return None
    if record.get("mine_at") and owner_came_back(watch, data, record["mine_at"]):
        return _finished(watch, "kept", WORDS["step_taken"])
    if record.get("landed"):
        return _settle(watch, record, now, data)
    if not record.get("sent") and watch["state"] == "open":
        record["unreported"] = True
    prs = "; ".join(f"{p['url']} is {p['state']}" for p in asked)
    line = WORDS["step_finishing"].format(prs_short=_numbers(asked))
    request = f"landed-{watch['thread_id']}-{run.get('runId') or ''}"
    if send(watch, dict(record, landed=True), MESSAGES["landed"].format(prs=prs), line, now, request, run.get("runId") or ""):
        return step("open")
    return None


def send(watch, record, message, line, now, request, run):
    """Give the thread its next message and watch it again. The count is kept before the message goes out, so a
    hub that dies in between, or cannot write it down, never sends more than it may, and the same try keeps the
    same request id. run is the thread's last run so far, so it is not taken for the answer to this message."""
    sent = int(record.get("sent") or 0)
    if not keep_record(watch["thread_id"], dict(record, sent=sent + 1, mine_at=now)):
        return False
    try:
        t3link.call_tool(watch["env"], "t3_thread_send", {"threadId": watch["thread_id"], "message": message, "mode": "auto",
                                                          "clientRequestId": request}, 30)
    except Exception as error:
        logger.warning("could not message t3 thread %s on %s: %s", watch["thread_id"], watch["env"], error)
        record["unsent"] = int(record.get("unsent") or 0) + 1
        keep_record(watch["thread_id"], record)
        return False
    store.add_watch(watch["thread_id"], watch["env"], watch["title"], watch["conv"])
    fresh = store.get_watch(watch["thread_id"])
    keep_record(watch["thread_id"], dict(record, created=fresh["created"], sent=sent + 1, mine_at=now, unsent=0,
                                          after=run))
    tasks.save(watch["thread_id"], {"state": "working", "step": line})
    return True


def followed_up(watch):
    """Whether the run the hub watches now is one it asked for itself, after the first one was reported. A thread
    messaged while it still waited was never reported, so the run that ends that is."""
    record = record_of(watch)
    if record.pop("unreported", None):
        keep_record(watch["thread_id"], record)
        return False
    return bool(record.get("sent"))


def not_begun(watch, data):
    """Whether the newest run is still the one from before the hub's message, with the next about to start."""
    after = record_of(watch).get("after")
    return bool(after) and latest_run(data).get("runId") == after and time.time() - watch["created"] < threadstate.REWATCH_S


def at_rest(data):
    """Whether a thread read back sits still: nothing runs, waits on the owner or is queued."""
    found = blocker(data)
    return not found or found[1] != WAIT


def unread_for(watch):
    """How long this watch's thread has not let the hub read it, counted from the first failed read."""
    record = record_of(watch)
    if not record.get("unread_since"):
        record["unread_since"] = time.time()
        keep_record(watch["thread_id"], record)
    return time.time() - record["unread_since"]


def read_again(watch):
    """The thread could be read, so nothing counts against its box any more."""
    record = record_of(watch)
    if record.pop("unread_since", None):
        keep_record(watch["thread_id"], record)


def hold(watch, record, reason, question, data, now, prs=()):
    """Put one question on the thread's card and wait for his answer."""
    asks = int(record.get("asks") or 0) + 1
    options = [WORDS[OPTION[reason]], WORDS["opt_let_go"]]
    ask = tasks.clean_ask({"id": f"finish-{int(now)}-{asks}", "header": "T3", "question": question, "options": options})
    record = dict(record, asks=asks, reason=reason, question=ask["question"], ask=ask, asked_at=now,
                  run=latest_run(data).get("runId") or "",
                  prs=[p["url"] for p in prs])
    out = _mark(watch, "held", record)
    if out != "held":
        return out
    logger.info("t3 thread %s on %s waits on %s (%s): %s", watch["thread_id"], watch["env"], owner.called(), reason, ask["question"])
    tasks.save(watch["thread_id"], {
        "state": "waiting", "step": WORDS["step_waiting"], "ask": ask, "machine": watch["env"],
        "source": f"t3:{watch['thread_id']}", **({"title": watch["title"]} if watch["title"] else {})})
    return step("held", ask, reason)


def lost(watch, now=None):
    """The thread's box has not let it be read for so long that its watch runs out: ask him once."""
    if not enabled():
        return _mark(watch, "expired")
    now = now or time.time()
    with _step:
        record = record_of(watch)
        record.setdefault("since", now)
        if record.get("let_go"):
            return _finished(watch, "kept", WORDS["step_let_go"])
        days = max(1, round((now - float(record.pop("unread_since", None) or watch["checked"] or watch["created"])) / 86400))
        text = WORDS["lost"].format(machine=watch["env"], title=_title(watch), days=days)
        return hold(watch, record, "lost", text.replace(" 1 days", " 1 day"), None, now)


def gone(watch):
    logger.info("t3 thread %s is no longer on %s", watch["thread_id"], watch["env"])
    return _finished(watch, "gone", tasks.UNWATCHED_STEP)


def holds(thread_id):
    """Whether the thread's card rightly waits on the owner with a question of the hub's."""
    watch = store.get_watch(thread_id)
    return bool(watch and watch["state"] == "held" and enabled())


def held(card, now):
    """Whether the card of a thread nobody watches any more rightly waits on him with a question of the hub's."""
    return str(card.get("source") or "").startswith("t3:") and watchlist.state(card["id"]) not in watchlist.OPEN \
        and holds(card["id"])


def let_go(thread_id, now=None):
    """Whether the hub held this thread for him and now leaves it be."""
    if not holds(thread_id):
        return False
    for quiet in parts.hooks("thread let go"):
        quiet(thread_id, now)
    answer(thread_id, WORDS["opt_let_go"], now)
    return True


def answered(text):
    """(watch, label) when a line is a tap on one of these cards, as the apps write it, else None. A title two
    waiting cards share names neither."""
    said = " ".join(str(text or "").split()).lower()
    if not said.startswith("about "):
        return None
    hits = []
    for watch in store.watches_in("held"):
        card = db.get_task(watch["thread_id"]) or {}
        ask = card.get("ask") or {}
        for option in ask.get("options") or []:
            lines = (f"About \"{card['title']}\": {option['label']}",
                     f"About the task \"{card['title']}\", asking \"{ask['question']}\": {option['label']}")
            if any(" ".join(line.split()).lower() == said for line in lines):
                hits.append((watch, option["label"]))
    return hits[0] if len(hits) == 1 else None


def answer(thread_id, label, now=None):
    """Carry his pick on a held card to its thread. The line to say back."""
    now = now or time.time()
    with _step:
        watch = store.get_watch(thread_id)
        if not watch or watch["state"] != "held":
            return WORDS["reply_failed"]
        record = record_of(watch)
        record.setdefault("since", now)
        ask = (db.get_task(thread_id) or {}).get("ask") or {}
        reason = record.get("reason") or next((r for r, key in OPTION.items() if WORDS[key] == label), "overdue")
        if questions.lets_go(label):
            record.update(let_go=now)
            _mark(watch, "done", record)
            tasks.save(thread_id, {"state": "done", "step": WORDS["step_let_go"]})
            try:
                _settle(watch, record, now)
            except Exception:
                logger.exception("could not settle %s after he let it go", thread_id)
            return WORDS["reply_let_go"]
        if reason == "lost":
            _mark(watch, "open", {"created": watch["created"]})
            tasks.save(thread_id, {"state": "working", "step": WORDS["opt_keep"]})
            return WORDS["reply_keep"]
        urls = ", ".join(record.get("prs") or []) or "its open pull requests"
        message = MESSAGES[SENDS[reason]].format(prs=urls, question=record.get("question") or ask.get("question") or "")
        fresh = {"created": watch["created"], "since": now, "asks": int(record.get("asks") or 0)}
        request = f"answer-{thread_id}-{float(record.get('asked_at') or 0):.0f}"
        if send(watch, fresh, message, WORDS["step_resumed"], now, request, record.get("run") or ""):
            keep = record_of(store.get_watch(thread_id))
            keep_record(thread_id, dict(keep, sent=0))
            return WORDS["reply_sent"]
        ask = dict(ask, id=f"finish-{int(now)}-retry")
        keep_record(thread_id, record)
        tasks.save(thread_id, {"state": "waiting", "ask": ask})
        return WORDS["reply_failed"]


def recheck(read, now=None):
    """Read the threads that are not at their end yet again, skipping a box that is down so one offline host
    never holds up the watch loop. Returns the (watch, Step) pairs that now wait on the owner."""
    if not enabled():
        return []
    now = now or time.time()
    clear(read, now)
    asked = revive(read, now)
    due = [w for w in store.watches_in("done", "held")
           if now - (w["checked"] or 0) >= (HELD_EVERY_S if w["state"] == "held" else RECHECK_S)]
    up = {env: t3link.is_up(env) for env in {w["env"] for w in due}}
    for listed in due:
        with _step:
            watch = store.get_watch(listed["thread_id"])
            if not watch or (watch["state"], watch["created"]) != (listed["state"], listed["created"]):
                continue
            if up[listed["env"]]:
                out = _again(watch, read, now)
            elif watch["state"] == "done" and now - (watch["checked"] or now) > OVERDUE_S:
                out = lost(watch, now)
            else:
                continue
        if out.ask:
            asked.append((watch, out))
    return asked


def _again(watch, read, now):
    record = record_of(watch)
    record.setdefault("since", now)
    since = record.get("asked_at") if watch["state"] == "held" else record.get("seen_at") or watch["checked"]
    try:
        data, _ = read(watch)
        if owner_came_back(watch, data, since):
            logger.info("t3 thread %s on %s is %s's again, left unsettled", watch["thread_id"], watch["env"], owner.called())
            return _finished(watch, "kept", WORDS["step_taken"])
    except Exception as error:
        if not_found(error):
            return gone(watch)
        logger.info("t3 thread %s on %s not readable for settling: %s", watch["thread_id"], watch["env"], error)
        return _out_of_reach(watch, record, now)
    if record.pop("unread_since", None):
        record.pop("seen_at", None)
        keep_record(watch["thread_id"], record)
    return _held(watch, data, record, now) if watch["state"] == "held" else advance(watch, data, now=now)


def _out_of_reach(watch, record, now):
    """A thread its running box will not let the hub read. It stays as it is until that has gone on too long, and
    the hub remembers when it last did read it."""
    record.setdefault("unread_since", now)
    record.setdefault("seen_at", watch["checked"])
    if watch["state"] == "done" and now - record["unread_since"] > OVERDUE_S:
        return lost(watch, now)
    return _mark(watch, watch["state"], record)


def _held(watch, data, record, now):
    """A thread waiting on his answer that moved on without it: settled, merged, or at work again."""
    found = blocker(data)
    if found and found[0] == "already settled":
        return _finished(watch, "settled")
    if found and found[1] == KEEP:
        return _finished(watch, "kept", WORDS["step_taken"])
    run = str(latest_run(data).get("runId") or "")
    waiting = bool(found) and found[0] == "still working" and waits_on_a_watch(data) is not None
    if record.get("reason") == "lost" or (found and found[1] == WAIT and not waiting) or (run and run != record.get("run")):
        return _resume(watch, record, now)
    if record.get("reason") in ("failed", "stopped") and now - float(record.get("landed_at") or 0) >= RECHECK_S:
        record["landed_at"] = now
        try:
            if work_landed(watch, data):
                return _settle_held(watch, record)
        except pulls.Unknown:
            return _mark(watch, "held", record)
    if record.get("prs"):
        try:
            prs, asked = pulls.unfinished(watch["env"], dict((data or {}).get("thread") or {}, threadId=watch["thread_id"]))
        except pulls.Unknown:
            return _mark(watch, "held", record)
        if not prs:
            _card_pr(watch, asked)
            return _resume(watch, record, now) if waiting else _settle_held(watch, record)
    _show_again(watch, record)
    return _mark(watch, "held", record)


def _resume(watch, record, now):
    """The thread moved on without his answer, so it is watched again."""
    fresh = {"created": watch["created"], "since": now, "sent": int(record.get("sent") or 0),
             "asks": int(record.get("asks") or 0), "mine_at": now,
             **({"unreported": True} if record.get("unreported") else {})}
    out = _mark(watch, "open", fresh)
    _card_works(watch)
    return out


def _show_again(watch, record):
    """The question goes back on its card when something else wrote over it."""
    card = db.get_task(watch["thread_id"]) or {}
    if record.get("ask") and (card.get("state") != "waiting" or not card.get("ask")):
        tasks.save(watch["thread_id"], {"state": "waiting", "step": WORDS["step_waiting"], "ask": record["ask"]})


def _settle_held(watch, record):
    try:
        if settle(watch["env"], watch["thread_id"]):
            return _finished(watch, "settled")
    except Exception as error:
        logger.info("could not settle t3 thread %s on %s: %s", watch["thread_id"], watch["env"], error)
    return _mark(watch, "held", record)


def _card_works(watch):
    tasks.save(watch["thread_id"], {"state": "working", "step": WORDS["step_resumed"]})


def clear(read, now):
    """Closes the failed cards of threads that are over: settled or archived in T3, gone from it, or with a later
    run that completed. A thread the hub still carries is left to that."""
    if now - _cleared[0] < RECHECK_S:
        return
    _cleared[0] = now
    for card in db.list_tasks(("failed",), limit=200):
        if not str(card.get("source") or "").startswith("t3:"):
            continue
        watch = store.get_watch(card["id"]) or {"thread_id": card["id"], "env": card.get("machine") or "", "state": ""}
        if watch["state"] in ("open", "asking", "done", "held"):
            continue
        try:
            if watch["state"] in ("settled", "gone") or (t3link.is_up(watch["env"]) and over(read, watch)):
                tasks.save(card["id"], {"state": "done", "step": WORDS["step_settled"]}, now)
        except Exception as error:
            logger.info("t3 thread %s on %s not readable for its card: %s", card["id"], watch["env"], error)


def over(read, watch):
    try:
        data, _ = read(watch)
    except Exception as error:
        if not_found(error):
            return True
        raise
    thread = (data or {}).get("thread") or {}
    if thread.get("settled") or thread.get("archived"):
        return True
    found = blocker(data)
    return bool(thread) and latest_run(data).get("status") == "completed" and not (found and found[1] == WAIT)


def unsettled(env):
    """The ids of every thread T3 on env still has in its sidebar."""
    found, cursor = set(), None
    for _ in range(LIST_PAGES):
        page = t3link.call_tool(env, "t3_thread_list", {"allProjects": True, "settled": False, "limit": 100,
                                                        **({"cursor": cursor} if cursor else {})}, 20)
        page = page if isinstance(page, dict) else {}
        found.update(str(t.get("threadId")) for t in page.get("threads") or [] if isinstance(t, dict))
        cursor = page.get("nextCursor")
        if not cursor:
            break
    return found


def revive(read, now):
    """A settled thread back in the sidebar is taken up again when something gave it new work, like a
    scheduled check after the merge. One that came back with no new run, or with a message of the owner's, is his. Returns the
    (watch, Step) pairs that now wait on him."""
    asked, by_env = [], {}
    if now - _revived[0] < RECHECK_S:
        return asked
    _revived[0] = now
    for watch in store.watches_in("settled"):
        by_env.setdefault(watch["env"], []).append(watch)
    for env, watches in by_env.items():
        if not t3link.is_up(env):
            continue
        try:
            back = unsettled(env)
        except Exception as error:
            logger.info("unsettled threads on %s not readable: %s", env, error)
            continue
        for watch in (w for w in watches if w["thread_id"] in back):
            try:
                data, _ = read(watch)
                thread, run = (data or {}).get("thread") or {}, latest_run(data)
                if thread.get("settled") or thread.get("archived"):
                    continue
                anew = _time(run.get("requestedAt") or run.get("startedAt")) > (watch["checked"] or 0)
                if anew and not owner_came_back(watch, data, watch["checked"]):
                    logger.info("settled t3 thread %s on %s has run again, taken up again", watch["thread_id"], env)
                    with _step:
                        keep_record(watch["thread_id"], {"created": watch["created"], "mine_at": watch["checked"]})
                        out = advance(watch, data, now=now)
                    if out.ask:
                        asked.append((watch, out))
                else:
                    _mark(watch, "kept")
            except Exception as error:
                logger.info("t3 thread %s on %s not readable again: %s", watch["thread_id"], env, error)
    return asked
