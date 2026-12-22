"""Spend watch: the owner hears that a paid service is running low before it runs out.

The owner on 2026-12-11, after Cartesia's own mail was the first he heard of his voice credits being
gone: "we can audit it without having to receive a mail, you should have warned me that we are
running low."

Every usage.watch_min minutes the hub reads usage.report() and looks at every limit a service
has (Cartesia plan credits, OpenRouter credits and key limit, the Fireworks spend cap, Groq's
rate limits, Claude's plan windows). A limit warns:

    steps   when its use crosses 75% and again at 90% (the five hour Claude window only at 90%),
            and when it is used up
    pace    when the use so far, spread over the time it took, runs it out before it renews; a
            limit that never renews (OpenRouter credits) warns when it runs out within PACE_DAYS

Each step and the pace warning are told once per period of the limit, so a new month or a top-up
starts over. A limit that refills within REFILL_S is left alone: it is back before a notice helps. So is
Claude's daily share, which the hub works out itself (hub/dailylimit.py) and nothing enforces.
A service that refused a call for want of credits (usage.mark_out) is told once per period too.

All new notices of one pass go out as one app message, and as one short spoken line when he is at
the desk (never for an out voice, which could not say it). State lives in
~/.local/state/diablo/spendwatch.json. Never on the standby.
"""

import asyncio
import datetime as dt
import hashlib
import json
import logging
import os
import time
from pathlib import Path

from . import settings

logger = logging.getLogger(__name__)

STATE = Path(os.environ.get("DIABLO_SPENDWATCH_STATE") or Path.home() / ".local" / "state" / "diablo" / "spendwatch.json")
STEPS = (0.75, 0.9)
START_DELAY_S = 180
REFILL_S = 3600
PACE_MIN_FRACTION = 0.25
PACE_MIN_ELAPSED_S = 86400
PACE_DAYS = 7
KEEP_S = 120 * 86400


def config():
    try:
        every = max(1.0, float(settings.get("usage.watch_min") or 15))
    except ValueError:
        every = 15.0
    on = str(settings.get("usage.watch") or "on").strip().lower() not in ("off", "0", "false", "no")
    return {"enabled": on, "every_min": every}


def _day(moment):
    return dt.datetime.fromtimestamp(moment).strftime("%a %d %b")


def _amount(value, unit):
    from . import usage

    if unit == "usd":
        return usage._money(float(value))
    if unit == "percent":
        return f"{float(value):.0f}%"
    return usage._amount(float(value), unit)


def run_out(limit, now):
    """When the limit is used up at the pace so far, as a timestamp, or None when it cannot tell."""
    fraction, maximum = limit.get("fraction"), limit.get("max")
    if fraction is None or not maximum or fraction >= 1:
        return None
    rate = limit.get("rate")
    if rate is None:
        starts = limit.get("starts_at")
        if not starts or now - float(starts) < PACE_MIN_ELAPSED_S or fraction <= 0:
            return None
        rate = float(limit["used"] or 0) / (now - float(starts))
    if not rate or rate <= 0:
        return None
    return now + (float(maximum) - float(limit["used"] or 0)) / float(rate)


def _period(limit, now):
    return str(limit.get("period") or dt.datetime.fromtimestamp(now).strftime("%Y-%m"))


def check(services, now, told):
    """New notices for this pass: [{"key", "keys", "service", "line", "spoken", "out"}]. `told` is the
    set of keys already told; a notice carries every key it covers, to be marked told once sent."""
    found = []
    for service in services:
        if service.get("status") == "off":
            continue
        sid, name = service["id"], service["name"]
        limits = [*(service.get("limits") or []), *(service.get("watch") or [])]
        if service.get("out"):
            starts = next((l.get("period") for l in limits if l.get("period")), None)
            key = f"{sid}:out:{starts or _period({}, now)}"
            if key not in told:
                renews = next((l.get("resets_at") for l in limits if l.get("resets_at")), None)
                until = f" until it renews on {_day(renews)}" if renews else ""
                after = (" His voice switches to the next one in his list." if service.get("falls_back")
                         else f" Spoken replies come as text{until}.")
                found.append({"key": key, "keys": [key], "service": sid, "out": True,
                              "line": f"{name} is out of credits and refused a call.{after}",
                              "spoken": ""})
            continue
        for limit in limits:
            notice = _limit_notice(service, limit, now, told)
            if notice:
                found.append(notice)
    return found


def _limit_notice(service, limit, now, told):
    fraction = limit.get("fraction")
    if fraction is None or not limit.get("max") or limit.get("renews") or limit.get("derived"):
        return None
    resets = limit.get("resets_at")
    if resets and float(resets) - now < REFILL_S:
        return None
    sid, name = service["id"], service["name"]
    base = f"{sid}:{limit['label']}:{_period(limit, now)}"
    steps = tuple(limit.get("steps") or STEPS)
    crossed = [step for step in steps if fraction >= step]
    if fraction >= 1:
        crossed.append(1.0)
    new_steps = [step for step in crossed if f"{base}:{step:g}" not in told]
    pace_key = f"{base}:pace"
    ends = run_out(limit, now) if limit.get("pace", True) and fraction >= PACE_MIN_FRACTION else None
    early = False
    if ends is not None:
        early = ends < float(resets) - REFILL_S if resets else ends - now < PACE_DAYS * 86400
    new_pace = early and pace_key not in told
    if not new_steps and not new_pace:
        return None
    keys = [f"{base}:{step:g}" for step in crossed]
    if early:
        keys.append(pace_key)
    used = f"{_amount(limit['used'], limit['unit'])} of {_amount(limit['max'], limit['unit'])}"
    what = limit["label"].lower()
    if fraction >= 1:
        head = f"{name}: {what} used up ({used})"
    else:
        head = f"{name}: {what} at {fraction * 100:.0f}% ({used})"
    tail = ""
    if early:
        tail = f". At this pace it runs out about {_day(ends)}"
        if resets:
            tail += f", before it renews on {_day(resets)}"
    elif resets and fraction < 1:
        tail = f", renews {_day(resets)}"
    spoken = f"{name} is at {min(fraction, 1) * 100:.0f} percent of its {_spoken_what(limit)}"
    if early:
        spoken += f", and runs out around {dt.datetime.fromtimestamp(ends).strftime('%A')}"
    return {"key": keys[-1], "keys": keys, "service": sid, "out": False, "line": head + tail + ".", "spoken": spoken + "."}


def _spoken_what(limit):
    label = limit["label"].lower()
    for cut in (" this period", " this month", " used"):
        label = label.replace(cut, "")
    return label


def message(notices):
    lines = [n["line"] for n in notices]
    if len(lines) == 1:
        return lines[0]
    return "Running low:\n\n" + "\n".join(f"- {line}" for line in lines)


def spoken(notices):
    said = [n for n in notices if n.get("spoken") and not n.get("out")]
    if not said:
        return ""
    line = "Heads up: " + said[0]["spoken"]
    if len(said) > 1:
        line = line[:-1] + f", and {len(said) - 1} more in the app."
    return line


# ---------------------------------------------------------------- state
def load(path=None):
    try:
        data = json.loads(Path(path or STATE).read_text())
    except (OSError, ValueError):
        data = {}
    told = data.get("told") if isinstance(data, dict) else None
    return {"told": told if isinstance(told, dict) else {}}


def save(data, path=None):
    path = Path(path or STATE)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, sort_keys=True))
    tmp.replace(path)


def mark(keys, now, path=None):
    data = load(path)
    data["told"] = {k: v for k, v in data["told"].items() if now - float(v or 0) < KEEP_S}
    for key in keys:
        data["told"][key] = now
    save(data, path)


def once(now=None, report=None, path=None):
    from . import usage

    now = now or time.time()
    services = (report or usage.report(now=now, wait=True))["services"]
    return check(services, now, set(load(path)["told"]))


async def tell(notices, deliver, desk=None, say=None):
    """One app message for the new notices, and one spoken line when he is at the desk."""
    from . import proactive, selftest

    if not notices:
        return False
    text = message(notices)
    client = "spend-" + hashlib.sha1("|".join(sorted(n["key"] for n in notices)).encode()).hexdigest()[:16]
    await deliver(text, "usage", client_id=client)
    line = spoken(notices)
    if line and await asyncio.to_thread(desk or selftest.at_desk):
        said = await asyncio.to_thread(say or (lambda: proactive.desk_call(["tell", line])))
        if not said.get("ok"):
            logger.info("spend line not said: %s", said.get("why"))
    return True


_wake = {"loop": None, "event": None}


def request_run():
    """Asks the loop for a pass now, from any thread. False when the loop is not running."""
    loop, event = _wake["loop"], _wake["event"]
    if loop is None or event is None:
        return False
    loop.call_soon_threadsafe(event.set)
    return True


async def run():
    """The loop the hub starts: once START_DELAY_S after a start, then every usage.watch_min."""
    from . import deliver

    _wake["loop"], _wake["event"] = asyncio.get_running_loop(), asyncio.Event()
    delay = START_DELAY_S
    while True:
        try:
            await asyncio.wait_for(_wake["event"].wait(), delay)
        except asyncio.TimeoutError:
            pass
        _wake["event"].clear()
        cfg = config()
        delay = cfg["every_min"] * 60
        if not cfg["enabled"]:
            continue
        try:
            now = time.time()
            notices = await asyncio.to_thread(once, now)
            if await tell(notices, deliver.deliver):
                await asyncio.to_thread(mark, [k for n in notices for k in n["keys"]], now)
        except Exception:
            logger.exception("spend watch pass failed")
