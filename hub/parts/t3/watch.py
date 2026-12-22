import asyncio
import json
import logging
import time

from ... import brains, clock, components, fleet, happened, loops, owner, parts, settings, tasks
from . import cards, store, t3link, t3settle, threadstate

logger = logging.getLogger(__name__)

POLL_SECONDS = 45
REFRESH_SECONDS = 6 * 3600
GRACE_SECONDS = 120
EXPIRE_SECONDS = 36 * 3600
GONE_AFTER_S = 300
ACTIVE = {"running", "queued", "pending", "starting", "requested", "preparing"}


def judge(watch, data):
    thread = (data or {}).get("thread") or {}
    runs = (data or {}).get("recentRuns") or []
    pending = int(thread.get("pendingRequestCount") or 0)
    if pending and watch["state"] == "asking":
        return None, None
    if pending:
        return "asking", f"it waits on {pending} pending request{'s' if pending != 1 else ''} (an approval or a question)"
    busy = bool(thread.get("activeRunId")) or str(thread.get("status") or "") in ACTIVE or threadstate.waits_on_itself(thread)
    if watch["state"] == "asking" and busy:
        return "open", None
    if busy or not runs:
        return None, None
    latest = runs[0]
    status = str(latest.get("status") or thread.get("status") or "")
    if status in ACTIVE:
        return None, None
    finished = clock.parse(latest.get("completedAt"))
    began = clock.parse(latest.get("startedAt") or latest.get("requestedAt"))
    if began and began < watch["created"] - threadstate.REWATCH_GRACE_S and time.time() - watch["created"] < threadstate.REWATCH_S:
        return None, None
    if finished and finished >= watch["created"] - GRACE_SECONDS:
        return "done", f"its run ended with status {status or 'unknown'}"
    return None, None


def wakes(kind, state):
    """Whether a task change is worth a model turn and a message in the app. Otherwise its card says it all."""
    if state in ("waiting", "failed"):
        return True
    if state == "done":
        return kind != "self_improvement"
    return False


def broke_off(task):
    """Whether the card says the run failed or was stopped."""
    return (task or {}).get("state") == "failed" or (task or {}).get("step") == cards.STOPPED_STEP


ASKS = owner.fill_all({
    "waiting": "Read what it asks with t3_thread_read, tell {owner} in one short line, and wait for his answer before you respond to it.",
    "failed": "Read it with t3_thread_read and tell {owner} in one short line what failed and what you will do about it.",
    "done": "Tell {owner} in one short line that it is done, with its pull request link if it made one.",
    "stopped": "Tell {owner} in one short line that it stopped before it finished, and why if the thread says.",
    "held": ("Tell {owner} in one short line what it needs from him, with no question card of your own, and do nothing "
             "to the thread before he answers: the hub asks him aloud at his desk and carries his answer, or a tap on its "
             "card, to the thread. If he answers you in his own words, pass them on with t3_thread_send, or settle the thread "
             "with t3_thread_organize if he lets it go."),
})
SPOKEN_WAITING = owner.fill("Tell {owner} in one short line what it asks, with no question card of your own: the hub asks him aloud at "
                            "his desk and answers it from his spoken pick. If he answers you instead, respond to it.")
TAIL = 8
TAIL_PAGES = 3


def event_text(watch, what, state="done", ask=None):
    title = watch["title"] or "untitled"
    asked = f" It asks: {tasks.ask_line(ask)}" if state in ("waiting", "held") and ask else ""
    return (
        f"[t3 event] The thread \"{title}\" ({watch['thread_id']}) on {watch['env']}: {what}.{asked} "
        f"Its task card already shows this to {owner.called()}. {instruction(state)}"
    )


def instruction(state):
    checkins = parts.other("desktop", "checkins")
    if checkins and state == "waiting" and checkins.config()["t3"]:
        return SPOKEN_WAITING
    return ASKS.get(state, ASKS["done"])


def read_thread(watch):
    """The thread with its latest run, and the newest step it took while it works."""
    data = t3link.call_tool(watch["env"], "t3_thread_read",
                            {"threadId": watch["thread_id"], "limit": 1, "maxCharsPerItem": 1, "runLimit": 1}, 30)
    if not isinstance(data, dict):
        return {}, None
    thread = data.get("thread") or {}
    count = int(thread.get("itemCount") or 0) if isinstance(thread, dict) else 0
    if not count or not thread.get("activeRunId"):
        return data, None
    items, after = [], max(0, count - TAIL * 2)
    try:
        for _ in range(TAIL_PAGES):
            page = t3link.call_tool(watch["env"], "t3_thread_read", {
                "threadId": watch["thread_id"], "view": "activity", "afterPosition": after,
                "limit": TAIL * 2, "maxCharsPerItem": 240, "runLimit": 1,
            }, 30)
            if not isinstance(page, dict):
                break
            items = (items + [i for i in page.get("items") or [] if isinstance(i, dict)])[-TAIL:]
            following = page.get("nextPosition")
            if not page.get("hasMore") or not isinstance(following, int) or following <= after:
                break
            after = following
    except Exception as error:
        logger.info("watch %s steps not readable: %s", watch["thread_id"], error)
    return data, cards.latest_step(items)


async def check_once(deliver):
    if not components.on("t3"):
        return
    async with tasks.still:
        await _check_watches(deliver)
        for watch, step in await asyncio.to_thread(t3settle.recheck, read_thread):
            await tell_held(deliver, watch, step)


BROKE_OFF = ("failed", "stopped")
HELD = {
    "ship": "its run ended with a pull request still open",
    "stuck": "it was told several times and its pull request still does not get through",
    "thread": "its run ended and it needs his word to go on",
    "failed": "its run failed",
    "stopped": "its run was stopped before it finished",
    "overdue": "it has been left undone for a week",
    "unsent": "its run ended with a pull request still open and the hub could not message it",
    "lost": "its machine has not let the hub read it for a long time",
}


async def tell_held(deliver, watch, step):
    """One turn for a thread that now waits on the owner's answer to the hub's question."""
    await tell(deliver, watch, HELD.get(step.reason, "it needs his answer"), "held", step.ask)


async def tell(deliver, watch, what, card, ask=None):
    logger.info("t3 event for %s: %s", watch["thread_id"], what)
    try:
        turn = await brains.ask(watch["conv"] or brains.MAIN, event_text(watch, what, card, ask), origin="t3 watcher", machine=True)
    except Exception:
        logger.exception("event turn failed")
        return
    await deliver(turn.text.strip() or f"{watch['title'] or 'A thread'} on {watch['env']}: {what}.", {**watch, "kind": "t3"})


async def _unread(deliver, watch, error):
    """An open watch whose thread could not be read: gone from T3, out of reach too long, or tried again."""
    logger.info("watch %s on %s not readable yet: %s", watch["thread_id"], watch["env"], error)
    if t3settle.not_found(error) and time.time() - watch["created"] > GONE_AFTER_S:
        await asyncio.to_thread(t3settle.gone, watch)
    elif await asyncio.to_thread(t3settle.unread_for, watch) > EXPIRE_SECONDS:
        step = await asyncio.to_thread(t3settle.lost, watch)
        if step.ask:
            await tell_held(deliver, watch, step)


async def _check_watches(deliver):
    for watch in store.open_watches():
        old = time.time() - watch["created"] > EXPIRE_SECONDS
        if old and not t3settle.enabled():
            store.set_watch(watch["thread_id"], "expired", watch["created"])
            continue
        try:
            data, step = await asyncio.to_thread(read_thread, watch)
        except Exception as error:
            await _unread(deliver, watch, error)
            continue
        await asyncio.to_thread(t3settle.read_again, watch)
        try:
            task = await asyncio.to_thread(cards.observe, watch, data, step)
        except Exception:
            logger.exception("task card for %s failed", watch["thread_id"])
            task = None
        state, what = judge(watch, data)
        if state is None and old and t3settle.at_rest(data):
            state, what = "done", "it came to rest"
        if state is None:
            out = await asyncio.to_thread(t3settle.stalled, watch, data)
            if out and out.ask:
                await stopped(watch, data, out.ask, HELD.get(out.reason, "it needs his answer"), "asking")
                await tell_held(deliver, watch, out)
            continue
        if state == "done" and t3settle.not_begun(watch, data):
            continue
        kind = (task or {}).get("kind") or "partner"
        if state == "done":
            followed = t3settle.followed_up(watch)
            out = await asyncio.to_thread(t3settle.advance, watch, data, (task or {}).get("kind"))
            if out.ask:
                await stopped(watch, data, out.ask, HELD.get(out.reason, "it needs his answer"), "failed" if out.reason in BROKE_OFF else "asking")
                await tell_held(deliver, watch, out)
                continue
            if out == "open" or (followed and (task or {}).get("state") == "done"):
                logger.info("t3 thread %s is being finished, no turn", watch["thread_id"])
                continue
            if broke_off(task) and t3settle.enabled() and out in ("settled", "done"):
                logger.info("t3 thread %s broke off but its work is merged or not known yet, no turn", watch["thread_id"])
                continue
        else:
            store.set_watch(watch["thread_id"], state, watch["created"])
        if what is None:
            continue
        card = "waiting" if state == "asking" else (task or {}).get("state") or "done"
        await stopped(watch, data, (task or {}).get("ask"), what, "asking" if state == "asking" else "failed" if broke_off(task) else "done")
        if not wakes(kind, card):
            logger.info("t3 %s for %s (%s): card only, no turn", card, watch["thread_id"], kind)
            continue
        if card == "done" and broke_off(task):
            card = "stopped"
        await tell(deliver, watch, what, card, (task or {}).get("ask"))


async def stopped(watch, data, ask, what, state):
    """Tells of it as something that happened (hub/happened.py), once for each run of the thread that stopped and once for
    each thing it asks while one goes."""
    runs = (data or {}).get("recentRuns") or []
    latest = runs[0] if runs else {}
    run = latest.get("runId") or latest.get("completedAt") or watch["created"]
    if state == "asking":
        run = f"{run}:{(ask or {}).get('id') or ((data or {}).get('thread') or {}).get('updatedAt') or ''}"
    await happened.tell(happened.Event(
        "t3.thread", key=f"{watch['thread_id']}:{run}:{state}", title=f"{watch['title'] or 'A thread'}: {what}",
        text=f"Thread {watch['thread_id']} on {watch['env']}", fields={"state": state, "title": watch["title"]}, about=watch["thread_id"]))


WAKE_KEY = "wake.pending"
WAKE_GIVE_UP_S = 300


async def check_wakes(deliver):
    """Carry on with orders that waited for the desktop to wake."""
    pending = json.loads(settings.get(WAKE_KEY) or "[]")
    if not pending:
        return
    desktop = fleet.by_role("desktop")
    up = bool(desktop) and await asyncio.to_thread(t3link.is_up, desktop, True)
    late = [job for job in pending if time.time() - job["created"] > WAKE_GIVE_UP_S]
    if not up and not late:
        return
    settings.set_setting(WAKE_KEY, "[]" if up else json.dumps([j for j in pending if j not in late]))
    for job in (pending if up else late):
        if up:
            text = f"[wake event] {desktop} is awake and its T3 is up, the t3-{desktop} tools are loaded. Carry on with this order: {job['then']}"
        else:
            instead = fleet.work_host()
            offer = f", and offer to run this order on {instead} instead" if instead and instead != desktop else ""
            text = (f"[wake event] {desktop or 'the desktop'} did not wake within {WAKE_GIVE_UP_S // 60} minutes. Tell {owner.called()}{offer}: "
                    f"{job['then']}")
        try:
            turn = await brains.ask(job.get("conv") or brains.MAIN, text, origin="wake watcher", machine=True)
        except Exception:
            logger.exception("wake turn failed")
            continue
        if turn.text.strip():
            await deliver(turn.text.strip(), {"conv": job.get("conv") or brains.MAIN, "thread_id": "wake", "kind": "wake"})


async def run():
    from ... import deliver

    while True:
        try:
            if components.on("t3"):
                await check_wakes(deliver.event)
        except Exception:
            logger.exception("wake check failed")
        try:
            await check_once(deliver.event)
        except Exception:
            logger.exception("watch loop failed")
        if not await loops.rest(POLL_SECONDS):
            return


async def keep_links():
    while True:
        try:
            report = await asyncio.to_thread(t3link.refresh)
            logger.info("t3 links: %s", report)
        except Exception:
            logger.exception("t3 link refresh failed")
        if not await loops.rest(REFRESH_SECONDS):
            return
