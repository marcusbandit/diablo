"""What a thread as T3 gives it says about itself: how its work stands, its newest pull request and the link that opens it."""

import re
from urllib.parse import quote, unquote

WORKING = {"running", "queued", "pending", "starting", "requested", "preparing"}
STOPPED = {"interrupted", "cancelled", "rolled_back"}
LINK = re.compile(r"^(?:t3-thread://v2/|https://app\.t3\.codes/threads/)([^/]+)/(.+)$")
REWATCH_S = 300
REWATCH_GRACE_S = 120


def open_link(thread):
    """The t3code:// link that opens the thread in the T3 Code app, or empty."""
    found = LINK.match(str(thread.get("link") or "").strip().strip("<>"))
    if not found:
        return ""
    return f"t3code://threads/{quote(unquote(found.group(1)), safe='')}/{quote(unquote(found.group(2)), safe='')}"


def waits_on_itself(thread):
    """T3 says waiting while a thread waits on a background job it awaits or on a child thread:
    that is still work, not a question for the owner."""
    if str(thread.get("status") or "") != "waiting":
        return False
    jobs = [j for j in thread.get("pendingBackgroundTasks") or [] if isinstance(j, dict) and j.get("awaited") is not False]
    return bool(jobs or thread.get("blockedOnThreadWait"))


def state_of(thread, run):
    """waiting only while the thread holds a request for the owner."""
    if int(thread.get("pendingRequestCount") or 0):
        return "waiting"
    status = str((run or {}).get("status") or thread.get("status") or "")
    if thread.get("activeRunId") or status in WORKING or waits_on_itself(thread):
        return "working"
    if status == "failed":
        return "failed"
    if status in STOPPED:
        return "stopped"
    return "finished"


def newest_pr(thread):
    """The thread's newest pull request with a url, or None."""
    prs = [p for p in thread.get("pullRequests") or [] if isinstance(p, dict) and p.get("url")]
    linked = thread.get("linkedPullRequest")
    return prs[-1] if prs else linked if isinstance(linked, dict) and linked.get("url") else None
