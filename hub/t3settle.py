"""Settle the T3 threads the hub watched once their work is over, so they leave Marcus's sidebar.

T3 settles a thread by itself only when its pull request merges after the thread's last message,
or after seven idle days. Hub threads usually get a message after the merge (a scheduled release
check, a follow-up from Diablo), so T3 keeps them in the sidebar for a week. The hub knows when
the work it watched is done, and settles the thread then: the last run completed, nothing runs,
waits or is queued, and no pull request is still open. A done watch whose pull request is still
open is checked again every RECHECK_S until it merges or closes, for up to KEEP_S.
"""

import logging
import time

from . import db, settings, t3link

logger = logging.getLogger(__name__)

ENABLED_KEY = "t3.auto_settle"
RECHECK_S = 600
KEEP_S = 7 * 86400
BUSY = {"running", "queued", "pending", "starting", "requested", "preparing", "waiting"}


def enabled():
    return str(settings.get(ENABLED_KEY) or "on").strip().lower() not in ("0", "off", "false", "no")


def open_prs(thread):
    count = int(thread.get("openPullRequestCount") or 0)
    links = [p for p in (thread.get("pullRequests") or []) + [thread.get("linkedPullRequest")] if isinstance(p, dict)]
    return count + sum(1 for p in links if str(p.get("state") or "").lower() == "open")


def blocker(data):
    """Why the thread must stay in the sidebar, or None when it can be settled."""
    thread = (data or {}).get("thread") or {}
    if not thread:
        return "unreadable"
    if thread.get("settled") or thread.get("archived"):
        return "already settled"
    if thread.get("pinned") or thread.get("snoozed"):
        return "pinned or snoozed by Marcus"
    if thread.get("parentThreadId"):
        return "a child thread"
    if int(thread.get("pendingRequestCount") or 0) or thread.get("waitingForInput"):
        return "waits on Marcus"
    if thread.get("activeRunId") or thread.get("blockedOnThreadWait") or thread.get("pendingBackgroundTasks"):
        return "still working"
    runs = (data or {}).get("recentRuns") or []
    status = str((runs[0] if runs else {}).get("status") or thread.get("status") or "")
    if str(thread.get("status") or "") in BUSY or status in BUSY:
        return "still working"
    if status != "completed":
        return f"its last run ended {status or 'unknown'}"
    if open_prs(thread):
        return "its pull request is still open"
    return None


def settle(env, thread_id):
    t3link.call_tool(env, "t3_thread_organize", {"threadId": thread_id, "action": "settle"}, 30)
    db.set_watch(thread_id, "settled")
    logger.info("settled t3 thread %s on %s", thread_id, env)


def try_settle(watch, data):
    """Settle a watched thread whose work is over. True when it was settled."""
    if not enabled():
        return False
    why = blocker(data)
    if why == "already settled":
        db.set_watch(watch["thread_id"], "settled")
        return True
    if why is not None:
        logger.info("t3 thread %s on %s stays unsettled: %s", watch["thread_id"], watch["env"], why)
        return False
    try:
        settle(watch["env"], watch["thread_id"])
    except Exception as error:
        logger.info("could not settle t3 thread %s on %s: %s", watch["thread_id"], watch["env"], error)
        return False
    return True


def recheck(read, now=None):
    """Watches that ended done but could not be settled yet (an open pull request, say), read again
    every RECHECK_S for up to KEEP_S. A watch that settles or ages out is left alone from then on."""
    if not enabled():
        return
    now = now or time.time()
    for watch in db.recent_watches(now - KEEP_S):
        if watch["state"] != "done" or now - (watch["checked"] or 0) < RECHECK_S:
            continue
        try:
            data, _ = read(watch)
        except Exception as error:
            logger.info("t3 thread %s on %s not readable for settling: %s", watch["thread_id"], watch["env"], error)
            db.set_watch(watch["thread_id"], "done")
            continue
        if not try_settle(watch, data):
            db.set_watch(watch["thread_id"], "done")
