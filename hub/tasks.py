"""Live task cards: what Diablo runs or watches, kept by the hub with no model turn.

A watched T3 thread is a task whose id is the thread id; hub/parts/t3/watch.py and hub/parts/t3/t3threads.py
update it from the thread's state. Other work is a task made with the update_task tool.
Every change publishes {"kind": "task", "change", "task"} on /v1/events.
"""
import asyncio
import logging
import re
import secrets
import threading
import time

from . import db, events, fleet, needs, owner, parts, questions, watchlist

logger = logging.getLogger(__name__)

KINDS = ("self_improvement", "partner")
STATES = ("queued", "working", "waiting", "done", "failed")
ACTIVE = ("queued", "working", "waiting")
FINISHED = ("done", "failed")
LINK_KEYS = ("pr", "pr_number", "pr_state", "issue", "thread")
WINDOW_S = 12 * 3600
FAILED_KEPT_S = 7 * 86400
STALE_S = 48 * 3600
PRUNE_S = 30 * 86400
MOST = 50
STEP_CHARS = 120
RESULT_CHARS = 200
TITLE_CHARS = 120
TIDY_EVERY_S = 45
PRUNE_EVERY_S = 3600
UNTRACKED_S = 6 * 3600
LET_GO = "Let go"
UNWATCHED_STEP = "No longer watched"
UNTRACKED_STEP = "No update in a while"
EXPIRED_STEP = "Expired: nothing was asked"
UNANSWERED_STEP = "Expired: no answer came"
WAITING_BARE_S = 3600
ASKED_KEPT_S = 12 * 3600
ASK_KINDS = ("question", "approval")
QUESTION_CHARS = 300
HEADER_CHARS = 24
LABEL_CHARS = 48
DESCRIPTION_CHARS = 140
OPTIONS_MAX = 4
RECOMMENDED = re.compile(r"\s*\(recommended\)\s*$", re.IGNORECASE)

_write = threading.Lock()
_pruned = [0.0]


def new_id():
    return f"task-{secrets.token_hex(4)}"


def line(text, most):
    text = " ".join(str(text or "").split())
    if len(text) <= most:
        return text
    return text[: most - 3].rstrip() + "..."


def blank_links():
    return {"pr": "", "pr_number": None, "pr_state": "", "issue": "", "thread": ""}


def public(task):
    links = blank_links()
    links.update({k: v for k, v in (task.get("links") or {}).items() if k in LINK_KEYS})
    return {
        "id": task["id"],
        "title": task.get("title") or "Untitled",
        "kind": task.get("kind") if task.get("kind") in KINDS else "partner",
        "machine": task.get("machine") or "",
        "state": task.get("state") if task.get("state") in STATES else "working",
        "step": task.get("step") or "",
        "started_at": task.get("started_at"),
        "finished_at": task.get("finished_at"),
        "seen_at": task.get("seen_at"),
        "updated_at": task.get("updated_at"),
        "links": links,
        "result": task.get("result") or "",
        "source": task.get("source") or "tool",
        "ask": task.get("ask") if task.get("state") == "waiting" and task.get("ask") else None,
    }


def clean_ask(ask):
    """A question as its card carries it, or None: kind, request id, header, the question, up to
    OPTIONS_MAX options with a label, a description and whether it is the recommended one, whether
    more than one may be picked, and how many more questions wait behind this one."""
    if not isinstance(ask, dict):
        return None
    question = line(ask.get("question") or ask.get("prompt") or ask.get("text") or "", QUESTION_CHARS)
    if not question:
        return None
    wanted = ask.get("recommended")
    wanted_name = RECOMMENDED.sub("", wanted).strip().lower() if isinstance(wanted, str) else None
    held = str(ask.get("id") or "").startswith("finish-")
    options, pick = [], None
    for raw in ask.get("options") or ask.get("choices") or []:
        if len(options) == OPTIONS_MAX:
            break
        if isinstance(raw, str):
            raw = {"label": raw}
        if not isinstance(raw, dict):
            continue
        full = str(raw.get("label") or raw.get("title") or raw.get("value") or "")
        marked = bool(RECOMMENDED.search(full)) or raw.get("recommended") is True
        full = " ".join(RECOMMENDED.sub("", full).split())
        label = line(full, LABEL_CHARS)
        if not label:
            continue
        if pick is None and (marked or (wanted_name and wanted_name == full.lower())):
            pick = len(options)
        options.append({"label": label, "description": line(raw.get("description") or "", DESCRIPTION_CHARS),
                        **({"dismiss": True} if held and questions.lets_go(label) else {})})
    if pick is None and isinstance(wanted, int) and not isinstance(wanted, bool) and 0 <= wanted < len(options):
        pick = wanted
    for index, option in enumerate(options):
        option["recommended"] = index == pick
    try:
        more = max(0, int(ask.get("more") or 0))
    except (TypeError, ValueError):
        more = 0
    return {
        "kind": ask.get("kind") if ask.get("kind") in ASK_KINDS else "question",
        "id": line(ask.get("id") or ask.get("requestId") or "", 120),
        "header": line(ask.get("header") or "", HEADER_CHARS),
        "question": question,
        "options": options,
        "multi": ask.get("multi") is True or ask.get("multiSelect") is True,
        "more": more,
    }


def ask_line(ask):
    """The question and its options in one line, the recommended one marked."""
    if not ask:
        return ""
    labels = [o["label"] + (" (recommended)" if o.get("recommended") else "") for o in ask.get("options") or []]
    text = ask["question"]
    if labels:
        text += " Options: " + "; ".join(labels) + "."
    if ask.get("more"):
        text += f" {ask['more']} more after this."
    return text


def clean(fields):
    """Only the fields a caller may set, each trimmed to its shape; unknown or bad values are dropped."""
    out = {}
    if fields.get("title") is not None and str(fields["title"]).strip():
        out["title"] = line(fields["title"], TITLE_CHARS)
    if fields.get("kind") in KINDS:
        out["kind"] = fields["kind"]
        out["kind_source"] = fields.get("kind_source") or "arg"
    if fields.get("state") in STATES:
        out["state"] = fields["state"]
    for key, most in (("step", STEP_CHARS), ("result", RESULT_CHARS)):
        if fields.get(key) is not None:
            out[key] = line(fields[key], most)
    if fields.get("machine") is not None:
        out["machine"] = line(fields["machine"], 40)
    if fields.get("source"):
        out["source"] = line(fields["source"], 300)
    if "ask" in fields:
        out["ask"] = clean_ask(fields["ask"])
    links = fields.get("links")
    if isinstance(links, dict):
        kept = {}
        for key in LINK_KEYS:
            if key not in links:
                continue
            value = links[key]
            if key == "pr_number":
                try:
                    kept[key] = int(value) if value not in (None, "") else None
                except (TypeError, ValueError):
                    continue
            else:
                kept[key] = line(value, 300)
        if kept.get("pr") and "pr_number" not in kept:
            found = re.search(r"/pull/(\d+)", kept["pr"])
            if found:
                kept["pr_number"] = int(found.group(1))
        out["links"] = kept
    return out


def _compare(task):
    return {k: v for k, v in public(task).items() if k != "updated_at"} | {"kind_source": task.get("kind_source")}


def save(task_id, fields, now=None):
    """Create or update one task and publish the change. Returns the public task."""
    with _write:
        return _save(task_id, fields, now)


def _save(task_id, fields, now=None):
    now = time.time() if now is None else now
    task_id = str(task_id or "").strip() or new_id()
    before = db.get_task(task_id)
    changes = clean(fields)
    task = dict(before) if before else {
        "id": task_id, "title": "Untitled", "kind": "partner", "kind_source": "guess", "machine": "",
        "state": "working", "step": "", "started_at": now, "finished_at": None, "seen_at": None,
        "updated_at": now, "links": blank_links(), "result": "", "source": "tool", "ask": None,
    }
    links = dict(task.get("links") or {})
    links.update(changes.pop("links", {}))
    task.update(changes)
    task["links"] = links
    if before and changes.get("state") and changes["state"] != before.get("state"):
        task["seen_at"] = None
        if changes["state"] in ACTIVE:
            task["finished_at"] = None
            if before.get("state") in FINISHED:
                task["started_at"] = fields.get("started_at") or now
    for key in ("started_at", "finished_at"):
        if fields.get(key):
            task[key] = float(fields[key])
    if task["state"] != "waiting":
        task["ask"] = None
    if task["state"] in FINISHED and not task.get("finished_at"):
        task["finished_at"] = now
    if not task.get("started_at"):
        task["started_at"] = now
    if before and _compare(before) == _compare(task):
        return public(before)
    task["updated_at"] = now
    db.put_task(task)
    shown = public(task)
    events.publish({"kind": "task", "change": "updated" if before else "created", "task": shown})
    if "waiting" in (task["state"], (before or {}).get("state")):
        needs.announce()
    return shown


def let_go(task_id, now=None):
    """He lets a waiting card rest: his own is done with, and work elsewhere is for the part that does it."""
    card = db.get_task(task_id)
    if card is None:
        raise questions.Problem(404, "no such task")
    if card.get("state") != "waiting":
        raise questions.Problem(409, "This is no longer waiting on you.")
    if not str(card.get("source") or "").startswith("t3:"):
        save(task_id, {"state": "done", "step": LET_GO}, now)
    elif not parts.ask("let go", task_id, now):
        raise questions.Problem(409, "This can only be answered in T3.")
    needs.announce()


def seen(task_id, now=None):
    now = time.time() if now is None else now
    with _write:
        task = db.get_task(task_id)
        if not task:
            return None
        if task.get("seen_at"):
            return public(task)
        task["seen_at"] = now
        task["updated_at"] = now
        db.put_task(task)
    shown = public(task)
    events.publish({"kind": "task", "change": "seen", "task": shown})
    return shown


RANK = {"waiting": 0, "failed": 1, "working": 2, "queued": 3}


def listing(states=None, since=None, now=None):
    """Active tasks, failed ones not yet seen, and the rest that finished since `since`."""
    now = time.time() if now is None else now
    since = now - WINDOW_S if since is None else since
    shown = []
    for task in db.list_tasks(states or None, limit=500):
        state = task.get("state")
        ended = task.get("finished_at") or task.get("updated_at") or 0
        if state in ACTIVE:
            asked = state == "waiting" and task.get("ask")
            keep = bool(asked) or (task.get("updated_at") or 0) >= now - STALE_S
        elif state == "failed" and not task.get("seen_at"):
            keep = ended >= now - FAILED_KEPT_S
        else:
            keep = ended >= since
        if keep:
            shown.append(public(task))

    def order(task):
        rank = RANK.get(task["state"], 4)
        if task["state"] == "failed" and task["seen_at"]:
            rank = 4
        when = task["finished_at"] if rank == 4 else task["updated_at"]
        return rank, -(when or 0)

    return sorted(shown, key=order)[:MOST]


def taken(task, now):
    """How long a task has run, or ran, in words."""
    start = task.get("started_at") or 0
    end = task.get("finished_at") if task.get("state") in FINISHED and task.get("finished_at") else now
    seconds = max(0, int(end - start)) if start else 0
    if seconds < 60:
        return f"{seconds} s"
    minutes = seconds // 60
    return f"{minutes} min" if minutes < 60 else f"{minutes // 60} h {minutes % 60} min"


def spoken_listing(state=None, now=None):
    """The task cards as the list_tasks tool answers them: one line each, waiting ones first."""
    now = time.time() if now is None else now
    if state and state not in STATES:
        return f"state is one of {', '.join(STATES)}"
    shown = listing([state] if state else None, now=now)
    open_ones = needs.listed(now)
    his = {need["id"] for need in open_ones} | {card for need in open_ones for card in need.get("cards", ())}
    asks = [] if state and state != "waiting" else [
        f"waiting: {need['title'] or 'Question'}: {line(need['text'], QUESTION_CHARS)} [{need['id']}]"
        for need in open_ones if need["kind"] == "question"]
    if not shown and not asks:
        return f"no {state} tasks" if state else "no tasks"
    rows = []
    for task in shown:
        idle = task["state"] == "waiting" and task["id"] not in his
        parts = [f"{'paused, nothing for him' if idle else task['state']}: {task['title']}"]
        if task["ask"]:
            parts.append("asks: " + ask_line(task["ask"]))
        elif task["step"]:
            parts.append(task["step"])
        elif task["state"] == "waiting":
            parts.append(f"waits on {owner.called()}")
        parts.append(("took " if task["state"] in FINISHED else "for ") + taken(task, now))
        if task["machine"]:
            parts.append(f"on {task['machine']}")
        rows.append(f"{', '.join(parts)} [{task['id']}]")
    head = f"{len(open_ones)} waiting on {owner.called()}" if open_ones else f"nothing waiting on {owner.called()}"
    return "\n".join([head, *asks, *rows])


def prune(now=None):
    """Drops finished tasks older than PRUNE_S, at most once every PRUNE_EVERY_S."""
    now = time.time() if now is None else now
    if now - _pruned[0] >= PRUNE_EVERY_S:
        _pruned[0] = now
        db.prune_tasks(now - PRUNE_S)


RUNNING = ("queued", "working")


def bare_wait_s():
    from . import settings
    try:
        return max(60.0, float(settings.get("tasks.waiting_bare_s") or WAITING_BARE_S))
    except (TypeError, ValueError):
        return float(WAITING_BARE_S)


def sweep(now=None):
    """Finishes the cards nothing keeps true any more, so none stays working or waiting forever:
    a T3 thread's card whose watch is closed (one that asks him what to do with the thread stays until
    he answers, hub/parts/t3/t3settle.py), a card made with update_task that has had no update
    for UNTRACKED_S, a card that has waited on the owner with no question on it for bare_wait_s, and
    an update_task card whose question has gone unanswered for ASKED_KEPT_S. One a part has still to
    ask him aloud stays until then.
    Each card is read again under the write lock, so one rewritten meanwhile (a new watch, a fresh
    update) stays. A running card's finish time is its last update, so an old card does not show
    as just finished; a waiting card that expires finishes now, so list_tasks reports it.
    Returns the finished cards; the waiting ones that expired carry expired=True."""
    now = time.time() if now is None else now
    bare = bare_wait_s()
    finished = []
    for listed in db.list_tasks(RUNNING + ("waiting",), limit=500):
        with _write:
            task = db.get_task(listed["id"])
            if not task or task.get("state") != listed.get("state") or task.get("updated_at") != listed.get("updated_at"):
                continue
            last = float(task.get("updated_at") or now)
            from_t3 = str(task.get("source") or "").startswith("t3:")
            watched = from_t3 and watchlist.state(task["id"]) in watchlist.OPEN
            if task["state"] == "waiting":
                waited = taken({"started_at": last}, now)
                if any(held(task, now) for held in parts.hooks("card held")):
                    continue
                if not from_t3 and any(keeps(task, now) for keeps in parts.hooks("still to ask")):
                    continue
                if from_t3 and not watched:
                    fields, expired = {"step": UNWATCHED_STEP, "result": "It waited on you when its watch closed"}, False
                elif not task.get("ask") and now - last >= bare:
                    fields, expired = {"step": EXPIRED_STEP, "result": f"Waited {waited} with no question on it"}, True
                elif not from_t3 and now - last >= ASKED_KEPT_S:
                    fields, expired = {"step": UNANSWERED_STEP, "result": f"Waited {waited} with no answer"}, True
                else:
                    continue
                shown = _save(task["id"], dict(fields, state="done", finished_at=now), now)
                finished.append(dict(shown, expired=expired))
                continue
            if from_t3:
                if watched:
                    continue
                step = UNWATCHED_STEP
            elif now - last >= UNTRACKED_S:
                step = UNTRACKED_STEP
            else:
                continue
            finished.append(_save(task["id"], {"state": "done", "step": step, "finished_at": min(last, now)}, now))
    return finished


TOOLS = owner.fill_all([
    {
        "name": "update_task",
        "description": "Create or update a task card for work that is not a watched T3 thread, like an errand that takes a while or a job on another machine. {owner} sees every card live in his apps, so the card is the report: never narrate the same thing in your reply. Without id it creates a card and answers its id; with id it updates that card. Watched T3 threads keep their own cards, do not make one for them. A card that waits on him carries its question and options; one left waiting with no question expires within the hour.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string", "description": "the task id from an earlier call, to update it"},
                "title": {"type": "string", "description": "a few words naming the work; needed to create"},
                "kind": {"type": "string", "enum": ["self_improvement", "partner"], "description": "self_improvement for work on yourself, partner for his projects or anything he asked for"},
                "state": {"type": "string", "enum": ["queued", "working", "waiting", "done", "failed"]},
                "step": {"type": "string", "description": "the current step in one short line"},
                "result": {"type": "string", "description": "the outcome in one line, mostly for partner work"},
                "machine": {"type": "string", "description": f"where it runs, like {' or '.join(host for host in (fleet.work_host(), fleet.by_role('desktop')) if host) or 'the name of a machine'}"},
                "pr": {"type": "string", "description": "a pull request url"},
                "issue": {"type": "string", "description": "an issue url"},
                "thread": {"type": "string", "description": "a link that opens the work"},
                "question": {"type": "string", "description": "what you wait on him for, needed with state waiting; the apps show it with its options as buttons"},
                "options": {"type": "array", "description": "two to four short option labels for the question", "items": {"type": "string"}},
                "recommended": {"type": "string", "description": "the label of the option you recommend"},
            },
        },
    },
    {
        "name": "list_tasks",
        "description": "Read everything that waits on him, the same list as Needs you in his apps (questions, due reminders, approvals, waiting cards), and the task cards he sees in his apps and in the central card on his desktop: every running watched T3 thread and update_task card, plus the ones that finished in the last 12 hours and failures he has not seen, with state, current step, time taken and machine. The central card drops finished ones after a few minutes, so a done card here may no longer be on his screen. Use it when he asks what is running, what waits on him, or how a piece of work is going, and answer in a line or two.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "state": {"type": "string", "enum": ["queued", "working", "waiting", "done", "failed"], "description": "only cards in this state; leave out for all"},
            },
        },
    },
])


def update_tool(arguments, ctx):
    """The update_task tool: checks what the brain gave and writes the card, through the hub when the caller runs beside it."""
    writer = ctx.save_task or save
    task_id = str(arguments.get("id") or "").strip()
    if not task_id and not str(arguments.get("title") or "").strip():
        return "a new task needs a title"
    if task_id and db.get_task(task_id) is None and not str(arguments.get("title") or "").strip():
        return f"no task {task_id}; give a title to create one"
    if arguments.get("kind") and arguments["kind"] not in KINDS:
        return f"kind is one of {', '.join(KINDS)}"
    if arguments.get("state") and arguments["state"] not in STATES:
        return f"state is one of {', '.join(STATES)}"
    fields = {key: arguments[key] for key in ("title", "kind", "state", "step", "result", "machine") if arguments.get(key) is not None}
    links = {key: arguments[key] for key in ("pr", "issue", "thread") if arguments.get(key)}
    if links:
        fields["links"] = links
    if arguments.get("question"):
        options = arguments.get("options")
        if not isinstance(options, list) or not 2 <= len(options) <= OPTIONS_MAX:
            return "a question needs a list of two to four options"
        if fields.get("state", "waiting") != "waiting":
            return "a question goes on a waiting card; leave state out or give waiting"
        try:
            questions.plain_question(arguments["question"])
            questions.plain_options(str(each.get("label") if isinstance(each, dict) else each) for each in options)
        except ValueError as why:
            return str(why)
        ask = clean_ask({"question": arguments["question"], "options": options,
                               "recommended": arguments.get("recommended")})
        if not ask or len(ask["options"]) != len(options):
            return "a question needs two to four options, each a short label"
        fields["ask"] = ask
        fields["state"] = "waiting"
    known = db.get_task(task_id) if task_id else None
    state = fields.get("state") or (known or {}).get("state")
    if state == "waiting" and not fields.get("ask") and not (known or {}).get("ask"):
        return "a waiting card needs the question it waits on: give question, options and recommended"
    if not task_id:
        fields.setdefault("kind", "partner")
        fields.setdefault("source", "tool")
    task = writer(task_id or new_id(), fields)
    return f"task {task['id']} saved: {task['state']}, {task['kind']}. Its card shows it; no need to tell him"


def list_tool(arguments):
    return spoken_listing(arguments.get("state"))


still = asyncio.Lock()


async def tidy():
    """Drops the old finished tasks and finishes the cards nothing keeps true any more. Whoever closes a
    watch and then writes its card holds `still` meanwhile, so no card is swept in between."""
    async with still:
        await _tidy()


async def _tidy():
    prune()
    try:
        for card in await asyncio.to_thread(sweep):
            if card.get("expired"):
                logger.warning("waiting task card %s (%s) expired: %s, %s", card["id"], card["title"], card["step"], card["result"])
            elif card.get("result"):
                logger.info("task card %s (%s) finished: %s, %s", card["id"], card["title"], card["step"], card["result"])
    except Exception:
        logger.exception("task sweep failed")


async def run():
    while True:
        try:
            await tidy()
        except Exception:
            logger.exception("task tidying failed")
        await asyncio.sleep(TIDY_EVERY_S)
