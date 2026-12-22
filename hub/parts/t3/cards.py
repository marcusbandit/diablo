"""The task card of a watched T3 thread: its state, its latest step and what it asks him, read from T3."""

import logging
import re
import time

from ... import db, localenv, tasks, t3link, watchlist

logger = logging.getLogger(__name__)

SELF_SLUG = localenv.own_repo().lower()
SELF_REPO = f"github.com/{SELF_SLUG}" if SELF_SLUG else ""
QUEUED = {"queued", "pending", "requested"}
REWATCH_S = 300
REWATCH_GRACE_S = 120
UNREADABLE_RETRY_S = 600
APPROVAL_ASK = {"kind": "approval", "question": "It asks you to approve a step in T3"}
REQUEST_ASK = {"kind": "question", "question": "It asks you something in T3"}
STOPPED_STEP = "Stopped"
PATH = re.compile(r"(?:~|\.{0,2})?/[^\s\"']+")


def thread_state(thread, run):
    """A T3 thread's state as a task state, read the same way as /v1/t3/threads, and the step
    to show when the state says it all."""
    from ... import t3threads

    shown = t3threads.state_of(thread, run)
    status = str((run or {}).get("status") or thread.get("status") or "")
    if shown == "working":
        return ("queued" if not thread.get("activeRunId") and status in QUEUED else "working"), None
    if shown == "stopped":
        return "done", STOPPED_STEP
    if shown == "finished":
        return "done", None
    if shown in ("waiting", "failed"):
        return shown, None
    return "working", None


def short_paths(text):
    return PATH.sub(lambda m: m.group(0).rstrip("/").rsplit("/", 1)[-1] or m.group(0), str(text or ""))


def latest_step(items):
    """The newest thing a thread did, in one line: its last words to the user, else its last tool."""
    for item in reversed([i for i in items or [] if isinstance(i, dict)]):
        kind = item.get("type")
        text = str(item.get("text") or "").strip()
        if kind == "assistant_message" and text:
            first = re.split(r"(?<=[.!?])\s|\n", text, maxsplit=1)[0]
            return tasks.line(short_paths(first), tasks.STEP_CHARS)
        if kind == "dynamic_tool" and item.get("title"):
            return tasks.line(short_paths(item["title"]), tasks.STEP_CHARS)
        if kind == "command_execution" and text.startswith("$"):
            words = text[1:].split()
            if words:
                verb = "Running" if item.get("status") == "in_progress" else "Ran"
                return tasks.line(f"{verb} {short_paths(words[0])}", tasks.STEP_CHARS)
    return None


def kind_of_project(project):
    """self_improvement for the repo of Diablo's own code (localenv.own_repo), partner for anything else."""
    if not SELF_SLUG:
        return "partner"
    project = project or {}
    repo = str(((project.get("repositoryIdentity") or {}).get("canonicalKey")) or "").lower()
    root = str(project.get("workspaceRoot") or "").rstrip("/")
    if repo == SELF_REPO or repo.endswith(f"/{SELF_SLUG}"):
        return "self_improvement"
    if not repo and root.rsplit("/", 1)[-1] == "diablo":
        return "self_improvement"
    return "partner"


_kinds = {}
_unreadable = {}


def resolve_kind(env, project_id, timeout=10):
    """The kind of work in a T3 project, read once per project. None when it cannot be read,
    and then not asked again for UNREADABLE_RETRY_S."""
    if not project_id:
        return None
    key = (env, project_id)
    if key in _kinds:
        return _kinds[key]
    if time.time() - _unreadable.get(key, 0.0) < UNREADABLE_RETRY_S:
        return None
    try:
        project = t3link.call_tool(env, "t3_project_read", {"projectId": project_id}, timeout)
    except Exception as error:
        logger.info("project %s on %s not readable: %s", project_id, env, error)
        project = None
    if not isinstance(project, dict) or not (project.get("id") or project.get("workspaceRoot")):
        _unreadable[key] = time.time()
        return None
    _kinds[key] = kind_of_project(project)
    return _kinds[key]


def kind_at_watch(env, thread_id, timeout=10):
    """The kind for a thread being watched, from its project; ("partner", "guess") when unknown."""
    try:
        data = t3link.call_tool(env, "t3_thread_read", {"threadId": thread_id, "limit": 1, "maxCharsPerItem": 1, "runLimit": 1}, timeout)
        project_id = ((data or {}).get("thread") or {}).get("projectId") if isinstance(data, dict) else None
    except Exception as error:
        logger.info("thread %s on %s not readable at watch time: %s", thread_id, env, error)
        project_id = None
    kind = resolve_kind(env, project_id, timeout)
    return (kind, "project") if kind else ("partner", "guess")


def ask_of_request(request_id, body):
    """The first question of a T3 pending request read with t3_pending_request, as a card ask."""
    if isinstance(body, dict) and isinstance(body.get("request"), dict):
        body = body["request"]
    if not isinstance(body, dict):
        return None
    questions = body.get("questions")
    questions = [q for q in questions if isinstance(q, dict)] if isinstance(questions, list) else [body]
    if not questions:
        return None
    return tasks.clean_ask(dict(questions[0], id=request_id, kind="question", more=len(questions) - 1))


_asks = {}


def read_ask(env, thread, timeout=15):
    """What a thread waiting on the owner asks him. The pending requests are listed on every call and
    a request is read once. A request that is not a question (an approval) or that cannot be read
    still gets a question, so a waiting card never shows a bare line."""

    thread_id = thread.get("threadId") or thread.get("id") or ""
    known = _asks.get(thread_id)
    try:
        listed = t3link.call_tool(env, "t3_pending_request", {"action": "list", "threadId": thread_id}, timeout)
        ids = [str(i) for i in (listed or {}).get("requestIds") or []] if isinstance(listed, dict) else []
        if known and known[0] == tuple(ids):
            return known[1]
        if ids:
            body = t3link.call_tool(env, "t3_pending_request", {"action": "read", "threadId": thread_id, "requestId": ids[0]}, timeout)
            ask = ask_of_request(ids[0], body) or tasks.clean_ask(dict(REQUEST_ASK, id=ids[0]))
            ask["more"] += len(ids) - 1
        else:
            ask = tasks.clean_ask(APPROVAL_ASK)
    except Exception as error:
        logger.info("pending requests of %s on %s not readable: %s", thread_id, env, error)
        return (known[1] if known else None) or tasks.clean_ask(REQUEST_ASK)
    if len(_asks) > 200:
        _asks.clear()
    _asks[thread_id] = (tuple(ids), ask)
    return ask


def observe(watch, data, step=None, ask=None):
    """Bring a watched thread's task card up to date from a t3_thread_read answer, with what it
    asks when it waits on the owner (read here when not given). Returns the task."""
    from ... import t3threads, watch as watching

    known = db.get_task(watch["thread_id"])
    if known and watchlist.state(watch["thread_id"]) == "held":
        return tasks.public(known)
    thread = (data or {}).get("thread") or {}
    runs = (data or {}).get("recentRuns") or []
    run = runs[0] if runs and isinstance(runs[0], dict) else {}
    state, fixed = thread_state(thread, run)
    ended = watching.parse_time(run.get("completedAt"))
    began = watching.parse_time(run.get("startedAt") or run.get("requestedAt"))
    created = float(watch.get("created") or 0)
    stale = bool(state in tasks.FINISHED and known and known.get("state") in tasks.ACTIVE and began and created
                 and began < created - REWATCH_GRACE_S and time.time() - created < REWATCH_S)
    if stale:
        state, fixed = known["state"], None
    fields = {
        "title": watch.get("title") or thread.get("title") or (known or {}).get("title"),
        "machine": watch.get("env") or "",
        "state": state,
        "source": f"t3:{watch['thread_id']}",
    }
    pending = int(thread.get("pendingRequestCount") or 0)
    if state == "waiting":
        fields["step"] = f"Waits on {pending} request{'s' if pending != 1 else ''} from you" if pending else "Waits on you"
        if ask or pending:
            fields["ask"] = ask or read_ask(watch.get("env"), dict(thread, threadId=watch["thread_id"]))
    elif fixed:
        fields["step"] = fixed
    elif step:
        fields["step"] = step
    elif not known:
        fields["step"] = tasks.line(thread.get("title") or "", tasks.STEP_CHARS)
    elif known.get("state") == "waiting" or known.get("step") == STOPPED_STEP:
        fields["step"] = "Carrying on" if state in tasks.ACTIVE else ""
    if began and not stale:
        fields["started_at"] = began
    if state in tasks.FINISHED:
        finished = ended or watching.parse_time(thread.get("updatedAt"))
        if finished:
            fields["finished_at"] = finished
    pr = t3threads.newest_pr(thread)
    links = {"thread": t3threads.open_link(thread)} if thread.get("link") else {}
    if pr and pr.get("url"):
        links.update({"pr": pr["url"], "pr_number": pr.get("number"), "pr_state": str(pr.get("state") or "")})
    fields["links"] = links
    if not known or known.get("kind_source") == "guess":
        kind = resolve_kind(watch.get("env"), thread.get("projectId"))
        if kind:
            fields.update(kind=kind, kind_source="project")
        elif not known:
            fields.update(kind="partner", kind_source="guess")
    return tasks.save(watch["thread_id"], fields)


def held(card, now):
    """Whether the card of a thread nobody watches any more rightly waits on him with a question of the hub's."""
    from ... import t3settle

    return str(card.get("source") or "").startswith("t3:") and watchlist.state(card["id"]) not in watchlist.OPEN \
        and t3settle.holds(card["id"])
