#!/usr/bin/env python3
"""A hub for trying the web app: the real hub/server.py with a canned brain and canned panels.

Everything lives in a temporary directory and every name in it is invented. Nothing reaches a
model, a lamp, Telegram or another machine.

    uv run --no-project --with-requirements hub/requirements.txt web/dev/fakehub.py --port 8799

Then open http://127.0.0.1:8799/app/?token=<printed token>, or pair with a code from
`curl -X POST -H "X-Diablo-Token: <token>" http://127.0.0.1:8799/v1/pair/code`.
DIABLO_WEB picks the build it serves (web/dist by default).
"""

import argparse
import asyncio
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import types
from pathlib import Path

import httpx

REPO = Path(__file__).resolve().parents[2]
TOKEN = "fake-hub-master-token-0123456789abcdef"

parser = argparse.ArgumentParser()
parser.add_argument("--port", type=int, default=8799)
parser.add_argument("--host", default="127.0.0.1")
parser.add_argument("--core", action="store_true", help="a fresh hub with only the core set up, and nothing in it")
parser.add_argument("--data", help="data directory, a fresh temporary one by default")
parser.add_argument("--pace", type=float, default=1.0, help="how long the canned brain takes, 0.3 for a quick check")
args = parser.parse_args()

data = Path(args.data or tempfile.mkdtemp(prefix="diablo-fakehub-"))
data.mkdir(parents=True, exist_ok=True)
(data / "config.toml").write_text(f'hub_token = "{TOKEN}"\nhub_url = "http://{args.host}:{args.port}"\n')
os.environ.update({
    "DIABLO_HUB_DB": str(data / "diablo.db"),
    "DIABLO_HUB_CONFIG": str(data / "config.toml"),
    "DIABLO_HUB_FILES": str(data / "files"),
    "DIABLO_HOME": str(data / "home"),
    "DIABLO_CONNECTION_KEYS": str(data / "keys" / "connection-keys.json"),
    "DIABLO_LOCAL_ENV": "/nonexistent/diablo-local.env",
    **{f"DIABLO_{name}_STATE": str(data / f"{name.lower()}.json") for name in ("DUE_REMINDERS", "WAKE", "BEDTIME", "GATEKEEPER", "PROMISES")},
    "DIABLO_GATEKEEPER_LOG": str(data / "gatekeeper.jsonl"),
    "DIABLO_AUTOSHIP": "0",
    "DIABLO_MAIL": "0",
    "DIABLO_TAILNET": "tailnet.example.ts.net",
    "WORKOUT_DIR": str(data / "pushup"),
    "WORKOUT_INBOX": str(data / "pushup-inbox"),
})
if args.core:
    os.environ.update({"HOME": str(data / "home"), "PATH": "/nonexistent"})
os.environ.setdefault("DIABLO_WEB", str(REPO / "web" / "dist"))
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(Path(__file__).parent))

import fakeorders  # noqa: E402
import fakeschedules  # noqa: E402

fakeschedules.begin(data, f"http://{args.host}:{args.port}", TOKEN)

import fakegroup  # noqa: E402
import fakeartifacts  # noqa: E402
import fakechats  # noqa: E402
import fakebrowser  # noqa: E402
import fakecalendars  # noqa: E402
import fakeconnections  # noqa: E402
import fakecalls  # noqa: E402
import fakemeetings  # noqa: E402
import fakepictures  # noqa: E402
import fakepublish  # noqa: E402
import fakeskills  # noqa: E402
from hub import agent, brainlist, brains, components, db, devices, files, modules, questions, sections, selfrestart, server, settings, settingsinfo, standing, tasks, threads, usage  # noqa: E402
from hub.parts.t3 import t3threads, watch  # noqa: E402
from hub.parts.practice import store as practicestore  # noqa: E402


async def nothing(*_a, **_k):
    return None


# No skills, no idle reaper, no background readers of real machines.
brains.ensure_skills = lambda: None
brains.reap_idle = nothing
if not args.core:
    components.shown = lambda cid: cid in components.BY_ID and components.enabled(components.BY_ID[cid])
usage.warm = lambda: None
threads.migrate = nothing
threads.executable = lambda: None
watch.keep_links = nothing
watch.run = nothing
selfrestart.announce = nothing
t3threads.run = nothing
devices.hub_name = lambda: "hub.example"


async def offline(self, text):
    raise RuntimeError("no model in the fake hub")


threads.Quick.ask = offline

# What the settings page picks from: Claude Code's list, and one provider that takes the key "example-key".
if not args.core:
    brains.executable = lambda name: sys.executable if name == "claude" else None
    # Every part's settings are on the page until it is switched off there, while the parts themselves stay off.
    brainlist.components = settingsinfo.components = types.SimpleNamespace(
        BY_ID=components.BY_ID, on=lambda cid: str(settings.get(f"components.{cid}") or "on").lower() not in components.OFF, forget=components.forget, showing=components.showing)
LEVELS = ["low", "medium", "high", "xhigh", "max"]
brainlist._ask_claude = lambda binary: [
    {"resolvedModel": "claude-opus-5-6", "displayName": "Opus 5.6", "supportedEffortLevels": LEVELS},
    {"resolvedModel": "claude-fable-5-2", "displayName": "Fable 5.2", "supportedEffortLevels": LEVELS},
    {"resolvedModel": "claude-sonnet-5-6", "displayName": "Sonnet 5.6", "supportedEffortLevels": LEVELS},
    {"resolvedModel": "claude-opus-4-6", "displayName": "Opus 4.6", "overflow": True, "supportedEffortLevels": LEVELS[:3] + ["max"]},
    {"resolvedModel": "claude-sonnet-4-6", "displayName": "Sonnet 4.6", "overflow": True, "supportedEffortLevels": LEVELS[:3]},
]
MODELS = [{"id": f"example/{name.lower().replace(' ', '-')}", "name": name, "supported_parameters": takes}
          for name, takes in [("Thinker", ["tools", "reasoning"]), ("Plain", ["tools"])]
          + [(f"{kind} {n}", ["tools", "reasoning"]) for kind in ("Harbor", "Lantern", "Meadow", "Quarry") for n in range(1, 41)]]


def web(method, url, headers=None, **_):
    """Stands in for every service: a wrong key is refused, a right one gets the list or a one word reply."""
    time.sleep(0.6)
    sent = " ".join((headers or {}).values())
    body = {"choices": [{"message": {"content": "ready"}}]} if method == "POST" else {"data": MODELS}
    good = "example-key" in sent or "127.0.0.1" in url
    return httpx.Response(200 if good else 401, request=httpx.Request(method, url), json=body if good else {"error": "invalid key"})


httpx.get = lambda url, **kwargs: web("GET", url, **kwargs)
httpx.post = lambda url, **kwargs: web("POST", url, **kwargs)

# The brain: a short pause, a couple of steps, a canned answer.

running = {}
# The lines he had added to a reply still being written.
added = {}


async def fake_ask(conv, text, origin="web", images=None, on_step=None, typed=None, joins=None, **kwargs):
    if joins is not None and "apart" in text.lower():
        await asyncio.sleep(0.4 * args.pace)
        raise brains.Unjoined(alone=True)
    if joins is not None and not joins.over.is_set():
        added.setdefault(joins, []).append(typed)
        await joins.over.wait()
        if typed.into is not None:
            return brains.Turn(text="", backend="fake", folded=joins)
    if joins is not None:
        raise brains.Unjoined()
    try:
        turn = await fake_turn(conv, text, on_step, typed, **kwargs)
        turn.covered = [line for line in added.get(typed, ()) if not turn.error]
        for line in turn.covered:
            line.into = typed
        return turn
    finally:
        added.pop(typed, None)
        if typed is not None:
            typed.over.set()


async def fake_turn(conv, text, on_step, typed, **kwargs):
    stop = asyncio.Event()
    running[conv] = stop
    slow = "slow" in text.lower()
    writer = kwargs.get("on_text")
    steps = ["hue_light: desk lamp", "WebSearch: weather Sometown"] if "lamp" in text.lower() else ["brain_search: notes about the trip", "now"]
    try:
        if writer and "look" in text.lower():
            for word in "Let me look at the notes first.".split():
                writer.add(word + " ")
                await asyncio.sleep(0.08 * args.pace)
            writer.aside()
        for step in steps:
            try:
                await asyncio.wait_for(stop.wait(), timeout=(6 if slow else 0.7) * args.pace)
                return brains.Turn(text="", error="stopped", backend="fake", steps=[])
            except asyncio.TimeoutError:
                pass
            if on_step:
                await on_step(step)
        await asyncio.sleep(0.4 * args.pace)
        if "crash" not in text.lower() and "goes wrong" not in text.lower():
            made = await asyncio.to_thread(fakecalls.answer, text, conv) or await asyncio.to_thread(fakemeetings.answer, text, conv) or await asyncio.to_thread(fakepublish.answer, text, conv) or await asyncio.to_thread(fakepictures.answer, text, conv) or fakeartifacts.answer(text, kwargs.get("notes") if kwargs.get("needs") else None)
            reply = made[0] if made else "\n\n".join(answer(each) for each in [text] + [line.said for line in added.get(typed, ())])
            for word in re.findall(r"\S+\s*", reply) if writer else []:
                writer.add(word)
                await asyncio.sleep((0.3 if slow else 0.05) * args.pace)
                if stop.is_set():
                    return brains.Turn(text="", error="stopped", backend="fake", steps=steps)
    finally:
        running.pop(conv, None)
    if "crash" in text.lower():
        raise RuntimeError("the fake brain fell over")
    if "goes wrong" in text.lower():
        return brains.Turn(text="", error="rate limited", backend="fake", steps=steps)
    if text.startswith("[answer to question") and not made:
        return brains.Turn(text=reply, backend="fake", steps=[])
    return brains.Turn(text=reply, backend="fake", steps=steps,
                       objects=made[1] if made else [{"kind": "readout", "title": "Right now", "cells": [{"v": "21.5 C", "k": "Room"}, {"v": "40%", "k": "Desk lamp"}]}])


def answer(text):
    if text.startswith("[answer to question"):
        return "Good, then I book the **morning** train and tell Alex Example."
    long = "\n\n".join(f"Paragraph {n} of the long answer goes on for a while about the example tower and the garden behind it." for n in range(1, 13))
    return (
        f"You said: *{text.strip()[:120]}*\n\n"
        "Here is what I found:\n\n"
        "| Item | State |\n| --- | --- |\n| Desk lamp | on, 40% |\n| Window | closed |\n\n"
        "- [x] read the notes\n- [ ] book the table\n" + (f"\n{long}\n" if "long" in text.lower() else "")
    )


async def fake_stop(conv, persona=None):
    event = running.get(conv)
    if event is None:
        return False
    event.set()
    return True


def tone(text, *_a, **_k):
    """A quiet hum as long as the words would take, for reading a reply aloud."""
    import io
    import math
    import struct
    import wave

    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        count = int(16000 * min(20, 0.5 + len(str(text)) / 16))
        wav.writeframes(b"".join(struct.pack("<h", int(1500 * math.sin(i / 16))) for i in range(count)))
    return out.getvalue()


server.tts.available = lambda: True
server.tts.speak = tone
server.tts.around = lambda *_a, **_k: tone("a word")
server.tts.whole_wav = lambda audio: audio
brains.ask = fake_ask
brains.stop = fake_stop

# Panels: canned blocks per module, lamps that switch.

lamps = [
    {"id": "1", "name": "Desk lamp", "on": True, "level": 40, "color": "#ffd166", "ct": 2700, "caps": {"color": True, "ct": [2200, 6500]}},
    {"id": "2", "name": "Ceiling", "on": False, "level": 0, "color": None, "ct": None, "caps": {"color": False, "ct": [2200, 6500]}},
    {"id": "3", "name": "Shelf strip", "on": True, "level": 75, "color": "#74aaff", "ct": None, "caps": {"color": True, "ct": None}},
    {"id": "4", "name": "Hall", "on": False, "level": 0, "reachable": False, "caps": {"color": False, "ct": None}},
]
DAYS = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su", "Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]


def panel(module_id, section):
    if module_id == "today":
        return [{"kind": "stats", "module": "today", "items": [
            {"label": "Push-ups", "value": "62", "unit": "of 100", "icon": "dumbbell", "open": "workout"},
            {"label": "Lamps on", "value": str(sum(1 for l in lamps if l["on"])), "icon": "lightbulb", "open": "lights"},
            {"label": "Next reminder", "value": "16:00", "icon": "alarm"},
            {"label": "Unread mail", "value": "3", "icon": "mail"},
        ]}]
    if module_id == "workout":
        return real_panel(module_id, section)
    if module_id == "workout-canned":
        return [
            {"kind": "goal", "module": "workout", "title": "Push-ups today", "icon": "dumbbell", "value": 62, "max": 100,
             "caption": "On pace for 100 by 21:00",
             "badges": [{"icon": "flame", "label": "12 day streak"}, {"icon": "done", "label": "4 sets today"},
                        {"icon": "calendar", "label": "Day 12 of 30"}]},
            {"kind": "actions", "module": "workout", "items": [
                {"label": "Log 20 push-ups", "icon": "add", "say": "I did 20 push-ups"},
                {"label": "Plan tomorrow", "icon": "calendar", "say": "Plan tomorrow's session", "send": False}]},
            {"kind": "bars", "module": "workout", "title": "Sets a day", "caption": "Last two weeks", "icon": "trend",
             "labels": DAYS, "unit": "set",
             "series": [{"name": "Push", "tone": "accent", "values": [3, 4, 2, 5, 0, 6, 3, 4, 5, 2, 4, 6, 3, 4]},
                        {"name": "Pull", "tone": "ok", "values": [1, 0, 2, 1, 0, 2, 1, 2, 0, 1, 2, 1, 2, 1]}],
             "stacked": True},
            {"kind": "progress", "module": "workout", "label": "Week goal", "value": 21, "max": 30, "caption": "Sets this week"},
            {"kind": "list", "module": "workout", "title": "This week", "icon": "calendar", "items": [
                {"title": "Monday", "detail": "Push-ups, rows", "trailing": "5 sets"},
                {"title": "Tuesday", "detail": "Rest", "trailing": "0 sets"},
                {"title": "Wednesday", "detail": "Push-ups, squats", "trailing": "6 sets"}]},
        ]
    if module_id == "lights":
        return [
            {"kind": "lamps", "module": "lights", "title": "Lamps", "lamps": lamps},
            {"kind": "scenes", "module": "lights", "title": "Scenes", "items": [
                {"id": "s1", "name": "Reading", "colors": ["#ffd166", "#f2f1ee"]},
                {"id": "s2", "name": "Evening", "colors": ["#ff8a70", "#ffd166", "#8b67f2"]},
                {"id": "s3", "name": "Focus", "colors": ["#74aaff"]}]},
            {"kind": "actions", "module": "lights", "items": [
                {"label": "All off", "icon": "off", "act": {"module": "lights", "action": "scene", "args": {"name": "off"}}},
                {"label": "Bright", "icon": "bright", "act": {"module": "lights", "action": "scene", "args": {"name": "bright"}}},
                {"label": "Make it cosy", "icon": "cosy", "say": "Make the lights cosy"}]},
        ]
    if module_id == "network":
        return [{"kind": "devices", "module": "network", "title": "Devices", "items": [
            {"name": "alex-laptop", "kind": "laptop", "online": True, "how": "home network", "last_seen": "now", "os": "Linux"},
            {"name": "alex-phone", "kind": "phone", "online": True, "how": "direct", "last_seen": "now", "os": "Android"},
            {"name": "media-box", "kind": "server", "online": False, "how": "", "last_seen": "3 h ago", "os": "Linux"}]}]
    if module_id == "reminders":
        return [{"kind": "notice", "module": "reminders", "title": "Reminders", "tone": "fail", "retry": True,
                 "text": "The reminder service did not answer."}]
    return []


def act(module_id, action, args):
    if module_id == "workout":
        return real_act(module_id, action, args)
    if module_id != "lights":
        if action == "retry":
            return "Checked again"
        raise modules.ModuleError(module_id)
    if action == "toggle":
        for lamp in lamps:
            if lamp["id"] == args.get("lamp") or args.get("lamp") == "all":
                if lamp.get("reachable") is False:
                    raise modules.ActFailed(f"{lamp['name']} cannot be reached")
                lamp["on"] = not lamp["on"]
                lamp["level"] = lamp["level"] or 60 if lamp["on"] else lamp["level"]
                return f"{lamp['name']} {'on' if lamp['on'] else 'off'}"
    if action == "level":
        for lamp in lamps:
            if lamp["id"] == args.get("lamp"):
                lamp["level"] = int(args.get("level") or 0)
                lamp["on"] = lamp["level"] > 0
                return f"{lamp['name']} at {lamp['level']}%"
    if action == "scene":
        on = args.get("name") != "off"
        for lamp in lamps:
            if lamp.get("reachable") is not False:
                lamp["on"] = on
        return "All off" if not on else "Scene set"
    if action in ("color", "temperature"):
        return "Done"
    raise ValueError(f"unknown action {action}")


def seed_workout():
    """The real workout module over invented training: two sessions today and one still open."""
    import datetime as dt
    import json as _json
    from hub.parts.workout import workout
    now = time.time()
    day = workout.day_of(now)
    (data / "pushup").mkdir(exist_ok=True)
    (data / "pushup-inbox").mkdir(exist_ok=True)
    first = (dt.date.fromisoformat(day) - dt.timedelta(days=27)).isoformat()
    recent = [{"date": (dt.date.fromisoformat(day) - dt.timedelta(days=i)).isoformat(), "sets": n, "lines": [line] if line else []}
              for i, (n, line) in enumerate([(4, "squats in 3 sets, inverted rows"), (6, "push-ups in 3 sets, plank in 3 sets"), (0, ""),
                                             (5, "lunges in 3 sets, chin-ups in 2 sets"), (3, "push-ups in 3 sets")])]
    overview = {"schema": 1, "generated": now - 120, "day": day, "mode": "mixed",
                "today": {"sets": 3, "line": "36 squats in 3 sets", "trained": []}, "streak": 4,
                "last": {"ts": now - 5400, "exercise": "squats", "did": 12},
                "week": {"neglected": ["calves", "obliques", "biceps"], "work": {"chest": 0.8, "quads": 1.0, "lats": 0.5, "abs": 0.6}, "stretch": {}},
                "timeline": {"first": first, "days": 28, "recent": recent,
                             "sets": {"push": [0] * 24 + [3, 0, 6, 0], "pull": [0] * 24 + [2, 0, 0, 1], "legs": [0] * 24 + [0, 3, 0, 3], "core": [0] * 24 + [0, 0, 3, 0]}},
                "challenge": None}
    (data / "pushup" / "overview.json").write_text(_json.dumps(overview))
    lines = []
    for sid, exercise, sets, end, closed in (("s-demo1", "squats", [15, 12, 12], now - 5400, True),
                                             ("s-demo2", "inverted rows", [8, 8], now - 300, False)):
        for i, did in enumerate(sets):
            ts = end - 90 * (len(sets) - 1 - i)
            lines.append({"id": f"demo-{sid}-{i}", "ts": ts, "logged": ts, "result": "manual", "exercise": exercise,
                          "did": did, "session_id": sid, "set_no": i + 1, "source": "app"})
        if closed:
            lines.append({"id": f"demo-{sid}-close", "ts": end + 60, "logged": end + 60, "result": "close", "session_id": sid, "source": "app"})
    (data / "pushup-inbox" / "diablo-demo.jsonl").write_text("".join(_json.dumps(l) + "\n" for l in lines))


real_panel = modules.panel
real_act = modules.act
if not args.core:
    seed_workout()
    modules.panel = panel
    modules.act = act

# The sections and their history.

SECTIONS = [
    {"id": "diablo", "name": "Diablo", "icon": "flame", "accent": "#2d81ff", "brief": "", "position": 0, "panels": ["today"]},
    {"id": "workout", "name": "Workout", "icon": "dumbbell", "accent": "#3fd6b8", "brief": "Training: sets, reps and the next session.", "position": 1, "panels": ["workout"]},
    {"id": "home", "name": "Home", "icon": "lightbulb", "accent": "#f2c94c", "brief": "The lamps and the house.", "position": 2, "panels": ["lights", "network", "reminders"]},
    {"id": "projects", "name": "Projects", "icon": "folder", "accent": "#f2a516", "brief": "Code and projects.", "position": 3, "panels": []},
]

PICTURE = """<svg xmlns="http://www.w3.org/2000/svg" width="640" height="300" viewBox="0 0 640 300">
<rect width="640" height="300" fill="#15171a"/><g fill="none" stroke="#2d81ff" stroke-width="4">
<polyline points="20,250 120,200 220,220 320,120 420,150 520,60 620,90"/></g>
<g fill="#3fd6b8"><circle cx="320" cy="120" r="8"/><circle cx="520" cy="60" r="8"/></g>
<text x="20" y="40" fill="#f2f1ee" font-family="sans-serif" font-size="22">Steps a day, made up</text></svg>"""

REPLY = """Here is the plan for **Saturday**, as Alex Example asked:

1. Train to Sometown at 09:12
2. Lunch at the harbour, table for two
3. Back by 18:00

| Leg | Leaves | Arrives |
| --- | --- | --- |
| Out | 09:12 | 10:40 |
| Back | 16:25 | 17:55 |

- [x] tickets checked
- [ ] table booked

The booking page is at [example.com](https://example.com/booking). A quick script for the times:

```python
legs = {"out": ("09:12", "10:40"), "back": ("16:25", "17:55")}
for name, (leave, arrive) in legs.items():
    print(f"{name}: {leave} to {arrive}")
```

> Weather looks dry, 14 C at noon.
"""

DIFF = """diff --git a/trip.toml b/trip.toml
--- a/trip.toml
+++ b/trip.toml
@@ -1,4 +1,4 @@
 [saturday]
-train = "08:40"
+train = "09:12"
 seats = 2
+table = "harbour"
"""

PAGE = """<!doctype html><html><head><style>
body{padding:16px;font:15px var(--font-sans)} .row{display:flex;gap:8px;align-items:center;margin:6px 0}
.bar{height:14px;background:var(--accent)} .k{width:80px;color:var(--muted)}
</style></head><body><h3 style="margin:0 0 8px">Week at a glance</h3>
<div class="row"><span class="k">Monday</span><span class="bar" style="width:120px"></span></div>
<div class="row"><span class="k">Tuesday</span><span class="bar" style="width:60px"></span></div>
<div class="row"><span class="k">Wednesday</span><span class="bar" style="width:200px"></span></div>
<script>document.body.innerHTML = "scripts ran, the sandbox failed"</script></body></html>"""


def add(section, role, text, ts, meta=None):
    meta = dict(meta or {}, section=section)
    message_id = db.add_message("web" if role == "user" else "fleet", role, text, meta)
    with db._lock:
        db._conn.execute("UPDATE messages SET ts = ? WHERE id = ?", (ts, message_id))
        db._conn.commit()
    return message_id


def seed():
    stored = [dict(s, hidden=False, deleted=False, updated=time.time()) for s in SECTIONS]
    # The hub fills in every seed a stored list lacks; the fake shows only its own four.
    stored += [dict(seed, deleted=True, updated=time.time()) for seed in sections.seeds() if seed["id"] not in {s["id"] for s in SECTIONS}]
    settings.set_setting(sections.KEY, json.dumps(stored))
    now = time.time()
    day = 86400
    # Enough old lines to page backwards through.
    for i in range(70):
        ts = now - 3 * day + i * 600
        if i % 2 == 0:
            add("diablo", "user", f"Note {i // 2 + 1}: remember to water the plants", ts)
        else:
            add("diablo", "assistant", f"Noted, number {i // 2 + 1}.", ts)
    add("diablo", "user", "Plan Saturday with Alex Example, and show me what changed", now - 1800)
    picture = files.save(PICTURE.encode(), "steps.svg", "image/svg+xml")
    add("diablo", "assistant", REPLY, now - 1790, {
        "steps": [{"step": "brain_search: Saturday plans", "tool": "the vault"}, {"step": "WebSearch: trains Sometown", "tool": "the web"}],
        "objects": [
            {"kind": "readout", "title": "The trip", "cells": [{"v": "2", "k": "People"}, {"v": "09:12", "k": "Train"}, {"v": "14 C", "k": "Noon"}]},
            {"kind": "table", "title": "Costs", "head": ["What", "Price"], "rows": [["Train", "240 kr"], ["Lunch", "380 kr"]]},
            {"kind": "diff", "title": "trip.toml", "diff": DIFF},
            {"kind": "list", "title": "Mail about it", "icon": "mail", "items": [
                {"title": "Alex Example", "subject": "Saturday", "detail": "Sounds good, see you at the station", "trailing": "10:02",
                 "important": True, "url": "https://example.com/mail/1",
                 "facts": [{"label": "From", "value": "alex@example.com"}, {"label": "When", "value": "today 10:02"}],
                 "reply": "Reply to Alex: "},
                {"title": "Tickets", "detail": "Your booking 1234", "trailing": "yesterday"}]},
            {"kind": "image", "title": "Steps a day", "file": picture["id"], "name": "steps.svg", "caption": "A made up chart"},
            {"kind": "code", "title": "times.sh", "lang": "bash", "code": "for t in 09:12 16:25; do\n  echo \"train at $t\"\ndone"},
            {"kind": "html", "title": "Week at a glance", "html": PAGE, "height": 150},
            {"kind": "mystery", "note": "an unknown kind, skipped"},
        ]})
    add("diablo", "user", "Somewhere for coffee near the station?", now - 1760)
    add("diablo", "assistant", "Five close by, the roastery first.", now - 1750, {"objects": [{
        "kind": "places", "title": "Coffee and a short walk", "origin": {"lat": 50.0875, "lon": 14.4213, "label": "Example Station"},
        "places": [
            {"name": "Example Roasters", "lat": 50.0881, "lon": 14.423, "address": "Sample Street 4, Sometown", "kind_label": "Cafe",
             "note": "Quiet in the morning, good flat white", "price": "about 60 kr", "hours": "Open until 22:00",
             "url": "https://example.com/roasters", "distance_m": 140, "walk_min": 2,
             "maps_url": "https://www.google.com/maps/search/?api=1&query=Example%20Roasters%20Sample%20Street%204%2C%20Sometown"},
            {"name": "Sample Pottery Studio", "lat": 50.0902, "lon": 14.4181, "kind_label": "Workshop",
             "note": "Drop in and throw a bowl, no booking", "price": "about 250 kr", "distance_m": 380, "walk_min": 6},
            {"name": "Riverside Garden", "lat": 50.0838, "lon": 14.413, "kind_label": "Park", "note": "A long flat loop by the water",
             "price": "Free", "distance_m": 720, "walk_min": 11},
            {"name": "Fictional Book Barn", "address": "Example Square 2, Sometown", "kind_label": "Bookshop",
             "note": "Second hand, with a tea corner", "hours": "Open until 19:00"},
            {"name": "Imaginary Night Market", "lat": 50.0795, "lon": 14.4295, "kind_label": "Market",
             "note": "Street food stalls, busiest after eight", "distance_m": 3460, "walk_min": 52}]}]})
    add("diablo", "user", "And my flight, the new build and the exchange rate?", now - 1740)
    add("diablo", "assistant", "The way home moved an hour, the rest is as planned.", now - 1735, {"objects": [
        agent.clean_object({"kind": "flight", "title": "Sometown and back", "airline": "Example Air", "booking": "EXMPL1",
                            "passengers": ["Alex Example"], "status": "on_time", "legs": [
                                {"flight": "EX 1234", "date": "2030-05-03", "from": {"code": "AAA", "city": "Exampleburg", "terminal": "2", "gate": "B7"},
                                 "to": {"code": "BBB", "city": "Sometown"}, "depart": "09:10", "depart_tz": "Europe/Copenhagen", "arrive": "13:05", "arrive_tz": "America/Los_Angeles",
                                 "duration": "2h 55m", "seat": "14C", "status": "on_time"},
                                {"flight": "EX 1235", "date": "2030-05-10", "arrive_date": "2030-05-11", "from": {"code": "BBB", "city": "Sometown"},
                                 "to": {"code": "AAA", "city": "Exampleburg", "terminal": "2"}, "depart": "22:40", "was_depart": "21:40",
                                 "arrive": "00:35", "was_arrive": "23:35", "duration": "2h 55m", "status": "changed"}],
                            "notices": [{"title": "The flight home leaves an hour later", "tone": "warn", "deadline": "2030-04-20", "options": [
                                {"label": "Rebook free", "say": "Rebook my flight home for free"},
                                {"label": "See the booking", "url": "https://example.com/booking"}]}]}),
        {"kind": "artifact", "title": "Sample app", "version": "1.4.0", "facts": ["Signed, 24 MB", "Built in 6 min"]},
        {"kind": "converter", "title": "", "a": "US dollars", "b": "Danish kroner", "rate": "6.91"},
    ]})
    made = fakeartifacts.seed(now)
    add("diablo", "user", "Make the tea timer start by itself, and put the day in a chart", now - 1720)
    add("diablo", "assistant", "Both are done.", now - 1715, {"objects": [made["timer"], made["costs"]]})
    drawn = fakepictures.seed(data, now)
    fakecalls.seed(now)
    fakemeetings.seed(now)
    add("diablo", "user", "Draw a fox in the snow, make it smaller, and let it run in a video", now - 1712)
    add("diablo", "assistant", "The picture is there, and the video too.", now - 1710, {"objects": [drawn["fox"], drawn["runs"]]})
    question = questions.ask("main", {
        "header": "Which train", "question": "Morning or afternoon train on Saturday?",
        "options": [{"label": "Morning", "description": "09:12, back by 18:00"}, {"label": "Afternoon", "description": "13:40, back late"}],
        "recommended": 0, "multi": False, "allow_text": True, "harmless": True})
    add("diablo", "assistant", "One thing before I book:", now - 1700, {"objects": [questions.public(question)]})

    add("workout", "user", "I did 20 push-ups", now - 7200)
    add("workout", "assistant", "Logged **20 push-ups**. That is 62 today, 38 to go.", now - 7190,
        {"objects": [{"kind": "progress", "label": "Push-ups today", "value": 62, "max": 100}]})
    add("home", "user", "Is anything left on?", now - 3600)
    add("home", "assistant", "The desk lamp and the shelf strip are on.", now - 3590,
        {"objects": [{"kind": "lamps", "title": "On now", "lamps": [l for l in lamps if l["on"]]}]})

    # A pick-any question in another section, and one from an old web chat the hub refuses to take here.
    lights = questions.ask("fake-home", {
        "header": "Lights off", "question": "Which lamps should go off at midnight?",
        "options": [{"label": "Desk lamp", "description": "40% now"}, {"label": "Shelf strip"}, {"label": "Ceiling", "description": "already off"}],
        "recommended": 2, "multi": True, "allow_text": False, "harmless": True})
    add("home", "assistant", "Before I set the timer:", now - 900, {"objects": [questions.public(lights)]})
    questions.ask("web-old", {"header": "Old chat", "question": "This one belongs to an old web chat",
                              "options": ["Answer the old chat", "Leave the old chat alone"], "harmless": True})

    # A watched thread that waits on a question, and one that runs.
    tasks.save("thread-fake-1", {
        "title": "Fix the login screen", "kind": "partner", "machine": "box-one", "state": "waiting",
        "step": "Waiting on your answer", "links": {"thread": "https://example.com/thread/1"},
        "ask": {"kind": "question", "id": "req-1", "header": "Approach",
                "question": "Keep the old session cookie, or sign everyone out once?",
                "options": [{"label": "Keep it", "description": "no one notices"},
                            {"label": "Sign out once (recommended)", "description": "cleaner, one extra login"}],
                "more": 1}})
    tasks.save("thread-fake-2", {"title": "Tidy the build cache", "kind": "self_improvement", "machine": "box-two",
                                 "state": "working", "step": "Running the tests"})

    # How he said two words and a sentence in practice: one that came right after two tries, and one held too short.
    flat = json.loads("""[{"moras": [["と", 0], ["も", 1], ["だ", 1], ["ち", 1]], "drop": false, "his": [[[0.94, 0.38]], [[0.15, 0.67], [0.52, 1.12], [0.83, 1.06]], [[0.53, 1.03], [0.82, 0.94]], [[0.62, 0.94], [0.86, 0.97]]], "held": [0.15, 0.13, 0.11, 0.2], "off": []}]""")
    fell = json.loads("""[{"moras": [["と", 0], ["も", 1], ["だ", 1], ["ち", 1]], "drop": false, "his": [[[0.94, 0.91]], [[0.15, 1.2], [0.52, 1.64], [0.83, 1.46]], [[0.02, 1.0], [0.53, 0.24], [0.82, -0.0]], [[0.62, 0.07], [0.78, 0.03]]], "held": [0.15, 0.13, 0.11, 0.2], "off": [2, 3]}]""")
    held = [{"moras": [["お", 1], ["お", 0], ["き", 0], ["い", 0]], "drop": False, "held": [0.14, 0.05, 0.15, 0.16], "off": [1],
             "his": [[[0.2, 0.9], [0.8, 1.0]], [[0.4, 0.5]], [[0.5, 0.1]], [[0.2, 0.0], [0.8, -0.1]]]}]
    whole = json.loads("""[{"moras": [["きょ", 1], ["う", 0], ["と", 0], ["は", 0]], "drop": false, "his": [[[0.25, 0.9], [0.75, 1.02]], [[0.25, -0.05], [0.75, 0.04]], [[0.25, 0.05], [0.75, -0.17]], [[0.25, -0.19], [0.75, 0.13]]], "held": [0.14, 0.14, 0.14, 0.14], "off": []}, {"moras": [["あ", 0], ["し", 1], ["た", 1]], "drop": false, "his": [[[0.25, -0.1], [0.75, -0.11]], [[0.3, 0.35], [0.7, 0.15]], [[0.3, 0.05], [0.7, -0.05]]], "held": [0.14, 0.14, 0.14], "off": [1, 2]}, {"moras": [["あ", 1], ["め", 0], ["が", 0]], "drop": false, "his": [[[0.25, 1.06], [0.75, 0.86]], [[0.25, 0.05], [0.75, 0.15]], [[0.25, 0.01], [0.75, 0.1]]], "held": [0.14, 0.14, 0.14], "off": []}, {"moras": [["ふ", 0], ["り", 1], ["ま", 1], ["す", 0]], "drop": false, "his": [[[0.25, 0.07], [0.75, -0.17]], [[0.25, 1.1], [0.75, 1.04]], [[0.25, 0.92], [0.75, 0.81]], [[0.25, 0.15], [0.75, -0.01]]], "held": [0.14, 0.14, 0.14, 0.14], "off": []}]""")
    for word, kind, drawn, before in (("京都は明日雨が降ります", "early", whole, 900), ("友達", "fall", fell, 2 * day), ("友達", "fall", fell, day), ("友達", "", flat, 3600), ("大きい", "short", held, 1800)):
        practicestore.japanese_said_add({"word": word, "line": word, "reading": "", "at": now - before, "right": int(not kind), "problem": kind,
                              "detail": {"phrases": drawn, "kind": kind}})
    # What he remembers, at every stage, and what he may do without asking.
    heard = db.section_messages("diablo", 0, 4, server.MAIN_SOURCES)
    db.state_fact("Drinks his coffee black", ["food"], source=heard[0]["id"])
    db.state_fact("Alex Example is his neighbour and waters the plants in July", ["people", "home"], source=heard[0]["id"])
    db.heard_fact("Wants the train rather than the car for day trips", ["travel", "learned"], source=heard[0]["id"])
    for _ in range(3):
        db.heard_fact("Reads in bed until eleven", ["routine", "learned"], source=heard[2]["id"])
    newer = db.state_fact("The spare key is with Alex Example", ["home"])
    db.let_go(db.state_fact("The spare key is under the blue pot", ["home"]), "replaced", newer)
    db.let_go(db.heard_fact("Is learning the accordion", ["learned"]), "contradicted")
    standing.use(standing.add("merge_pr", "example/garden-plan"))
    standing.add("send_mail", "alex@example.com", name="Alex Example")
    # Claude's plan windows, so Usage shows when they start over.
    settings.set_setting("provider.openrouter.api_key", "example-key")
    settings.set_setting("provider.openrouter.model", "example/thinker")
    settings.set_setting("limits.claude", json.dumps({"at": now, "windows": {
        "five_hour": {"utilization": 0.41, "resetsAt": now + 3 * 3600 + 20 * 60},
        "seven_day": {"utilization": 0.78, "resetsAt": now + 4 * day}}}))


@server.app.on_event("startup")
async def seeded():
    fakegroup.ready(args.pace)
    fakeconnections.ready()
    fakechats.start()
    fakebrowser.ready()
    fakepictures.ready(data)
    fakecalls.ready()
    fakemeetings.ready()
    fakepublish.ready()
    fakecalendars.ready()
    fakeskills.ready()
    if not args.core:
        fakeorders.ready()
    if not args.core and not db.section_messages("diablo", 0, 1, server.MAIN_SOURCES):
        await asyncio.to_thread(seed)
        await asyncio.to_thread(fakeschedules.seed)
        await asyncio.to_thread(fakeskills.seed)
        await asyncio.to_thread(fakeconnections.seed)
        await asyncio.to_thread(fakeorders.seed)
        await asyncio.to_thread(fakebrowser.seed)
        await asyncio.to_thread(fakecalendars.seed)
    print(f"fake hub on http://{args.host}:{args.port}/app/?token={TOKEN}", flush=True)
    print(f"data in {data}", flush=True)


if __name__ == "__main__":
    import uvicorn

    # uvicorn sends itself the signal again once it has stopped, which would end the process before the finally below.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    scheduler = fakeschedules.start()
    try:
        uvicorn.run(server.app, host=args.host, port=args.port, log_level="warning")
    finally:
        scheduler.terminate()
        try:
            scheduler.wait(5)
        except subprocess.TimeoutExpired:
            scheduler.kill()
