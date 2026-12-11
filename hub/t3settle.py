"""Settle the T3 threads the hub watched once their work is over, so they leave the owner's sidebar.

T3 settles a thread by itself only when its pull request merges after the thread's last message,
or after seven idle days. Hub threads usually get a message after the merge (a scheduled release
check, a follow-up from Diablo), so T3 keeps them in the sidebar for a week. The hub knows when
the work it watched is done, and settles the thread then: the last run completed, nothing runs,
waits or is queued, and no pull request is still open. Partner work waits PARTNER_GRACE_S after
its run first, so the owner can read the result Diablo told him about.

A done watch that cannot settle yet (an open pull request, partner grace, a run still going) is
read again every RECHECK_S for up to KEEP_S. One that can never settle by itself (failed, stopped,
pinned) or that the owner took up again in the thread ends as "kept" and is left to him.
"""

import datetime
import logging
import time

from . import db, owner, settings, t3link

logger = logging.getLogger(__name__)

ENABLED_KEY = "t3.auto_settle"
RECHECK_S = 600
KEEP_S = 7 * 86400
PARTNER_GRACE_S = 3600
BUSY = {"running", "queued", "pending", "starting", "requested", "preparing"}
WAIT, KEEP = "wait", "keep"


def enabled():
    return str(settings.get(ENABLED_KEY) or "on").strip().lower() not in ("0", "off", "false", "no")


def _time(value):
    try:
        return datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp() if value else 0.0
    except ValueError:
        return 0.0


def open_prs(thread):
    count = int(thread.get("openPullRequestCount") or 0)
    links = [p for p in (thread.get("pullRequests") or []) + [thread.get("linkedPullRequest")] if isinstance(p, dict)]
    return count + sum(1 for p in links if str(p.get("state") or "").lower() == "open")


def latest_run(data):
    runs = (data or {}).get("recentRuns") or []
    return runs[0] if runs and isinstance(runs[0], dict) else {}


def blocker(data):
    """(why, outcome) when the thread must stay in the sidebar, or None when it can be settled.
    outcome WAIT means read it again later, KEEP means leave it to the owner for good."""
    from .t3threads import waits_on_itself

    thread = (data or {}).get("thread") or {}
    if not thread:
        return "unreadable", WAIT
    if thread.get("settled") or thread.get("archived"):
        return "already settled", KEEP
    if thread.get("pinned") or thread.get("snoozed"):
        return f"pinned or snoozed by {owner.called()}", KEEP
    if thread.get("parentThreadId"):
        return "a child thread", KEEP
    if int(thread.get("pendingRequestCount") or 0) or thread.get("waitingForInput"):
        return f"waits on {owner.called()}", WAIT
    run = latest_run(data)
    status = str(run.get("status") or thread.get("status") or "")
    if (thread.get("activeRunId") or waits_on_itself(thread) or str(thread.get("status") or "") in BUSY
            or status in BUSY):
        return "still working", WAIT
    if status != "completed":
        return f"its last run ended {status or 'unknown'}", KEEP
    if open_prs(thread):
        return "its pull request is still open", WAIT
    return None


def settle(env, thread_id):
    """Ask T3 to settle the thread and read it back: a queued message can leave it active."""
    t3link.call_tool(env, "t3_thread_organize", {"threadId": thread_id, "action": "settle"}, 15)
    data = t3link.call_tool(env, "t3_thread_read", {"threadId": thread_id, "limit": 1, "maxCharsPerItem": 1,
                                                    "runLimit": 1}, 15)
    return bool(((data or {}).get("thread") or {}).get("settled"))


def try_settle(watch, data, kind=None, now=None):
    """Settle a watched thread whose work is over. Returns the watch's new state:
    settled, kept (never again) or done (read it again later)."""
    if not enabled():
        return "done"
    now = now or time.time()
    found = blocker(data)
    if found and found[0] == "already settled":
        return _mark(watch, "settled")
    if found:
        logger.info("t3 thread %s on %s stays unsettled: %s", watch["thread_id"], watch["env"], found[0])
        return _mark(watch, "kept" if found[1] == KEEP else "done")
    kind = kind or (db.get_task(watch["thread_id"]) or {}).get("kind")
    finished = _time(latest_run(data).get("completedAt"))
    if kind != "self_improvement" and finished and now - finished < PARTNER_GRACE_S:
        return _mark(watch, "done")
    try:
        if not settle(watch["env"], watch["thread_id"]):
            logger.info("t3 thread %s on %s did not settle, trying again later", watch["thread_id"], watch["env"])
            return _mark(watch, "done")
    except Exception as error:
        logger.info("could not settle t3 thread %s on %s: %s", watch["thread_id"], watch["env"], error)
        return _mark(watch, "done")
    logger.info("settled t3 thread %s on %s", watch["thread_id"], watch["env"])
    return _mark(watch, "settled")


def _mark(watch, state):
    db.set_watch(watch["thread_id"], state)
    return state


def marcus_came_back(watch, data):
    """True when the owner wrote in the thread after the hub last read it: it is his again."""
    run = latest_run(data)
    if _time(run.get("requestedAt") or run.get("startedAt")) <= (watch["checked"] or 0):
        return False
    page = t3link.call_tool(watch["env"], "t3_thread_read", {"threadId": watch["thread_id"], "limit": 5,
                                                              "maxCharsPerItem": 1, "runLimit": 1}, 15)
    since = [i for i in (page or {}).get("items") or []
             if isinstance(i, dict) and i.get("type") == "user_message" and _time(i.get("updatedAt")) > (watch["checked"] or 0)]
    return any(i.get("createdBy") == "user" for i in since)


def recheck(read, now=None):
    """Read the done watches again that could not settle yet, every RECHECK_S for up to KEEP_S,
    skipping a box that is down so one offline host never holds up the watch loop."""
    if not enabled():
        return
    now = now or time.time()
    due = [w for w in db.recent_watches(now - KEEP_S) if w["state"] == "done" and now - (w["checked"] or 0) >= RECHECK_S]
    up = {env: t3link.is_up(env) for env in {w["env"] for w in due}}
    for watch in due:
        if not up.get(watch["env"]):
            continue
        try:
            data, _ = read(watch)
            if marcus_came_back(watch, data):
                logger.info(f"t3 thread %s on %s is {owner.called()}'s again, left unsettled", watch["thread_id"], watch["env"])
                _mark(watch, "kept")
                continue
        except Exception as error:
            logger.info("t3 thread %s on %s not readable for settling: %s", watch["thread_id"], watch["env"], error)
            _mark(watch, "done")
            continue
        try_settle(watch, data, now=now)
