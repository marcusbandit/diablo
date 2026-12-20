"""Plain names for the phone's app hooks: android.intent.action.SEND on a notes app is "Share text into a note".

The app's hook audit lists each app's hooks under a name a person can read, with the raw name
under it. When an app's page opens, the app sends that app's hooks; the ones without a name go to
Opus at medium effort through the claude CLI (threads.Quick), one call per app, and the names
are kept in phone/phone-hook-names.json beside the database, keyed by package and hook id, so a
hook is named once and never again. docs/api.md, Hook names.
"""

import asyncio
import json
import logging
import re
import time

from . import models, standby, threads
from .modules import phone

logger = logging.getLogger("diablo.hooknames")

NAMES_FILE = "phone-hook-names.json"
MODEL = models.OPUS
EFFORT = models.EFFORT
TIMEOUT_S = 120
CHUNK = 80
PARALLEL = 2
HOOKS_MAX = 800
HOOKS_READ = 5000
ID_MAX = 1000
LINE_MAX = 200
LINES_MAX = 6
NAME_MAX = 60
KINDS = ("activity", "service", "receiver", "provider", "shortcut", "action")

SYSTEM = (
    "You name an Android app's hooks in plain words for a person who is not a programmer. A hook is "
    "something another app can reach: an activity, service, receiver or provider with its intent "
    "filters, a shortcut, or an App Action. For each one, say what it lets someone do or what it "
    "reacts to, as a short phrase in sentence case: \"Share text into a note\", \"Open a note from a "
    "link\", \"Starts after the phone boots\", \"Plays the next song\". Three to seven words. Use the "
    "app's name only when it helps. No class names, no package names, no jargon such as intent, "
    "activity, receiver or provider, no quotes, no dashes, no full stop. When a hook gives too little "
    "to go on, describe it from its name as well as you can.\n\n"
    "Each hook comes as one line: number | kind | raw name | details. Answer with one JSON object and "
    "nothing else, each hook's number mapped to its name: {\"1\": \"<name>\", \"2\": \"<name>\"}"
)

_quick = None
_cache = {}
_running = {}
_gate = {}


def quick():
    global _quick
    if _quick is None:
        _quick = threads.Quick(SYSTEM, model=MODEL, effort=EFFORT)
    return _quick


def path():
    return phone.folder() / NAMES_FILE


def load():
    """Every saved name, as {package: {hook id: name}}."""
    where = path()
    try:
        stamp = where.stat().st_mtime_ns
    except OSError:
        return {}
    held = _cache.get("held")
    if held and held[0] == stamp:
        return held[1]
    try:
        raw = json.loads(where.read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict) or not isinstance(raw.get("apps"), dict):
        return {}
    names = {pkg: {str(k): str(v) for k, v in hooks.items() if isinstance(v, str)}
             for pkg, hooks in (raw.get("apps") or {}).items() if isinstance(pkg, str) and isinstance(hooks, dict)}
    _cache["held"] = (stamp, names)
    return names


def names(package=None):
    """The saved names of one app, or of every app when no package is given."""
    saved = load()
    if package is None:
        return saved
    return dict(saved.get(package) or {})


def _save(package, fresh, now=None):
    if not fresh:
        return
    saved = {pkg: dict(hooks) for pkg, hooks in load().items()}
    saved.setdefault(package, {}).update(fresh)
    body = {"updated": time.time() if now is None else now, "apps": saved}
    phone.write_atomic(path(), json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode())
    _cache.pop("held", None)


def _line(value, limit):
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def clean_hooks(hooks):
    """The hooks a request may name: id exactly as sent, kind, raw name and a few lines of detail each."""
    if not isinstance(hooks, list):
        raise ValueError("hooks must be a list")
    out, seen = [], set()
    for hook in hooks[:HOOKS_READ]:
        if not isinstance(hook, dict):
            continue
        ident = hook.get("id")
        if not isinstance(ident, str) or not ident.strip() or len(ident) > ID_MAX or ident in seen:
            continue
        seen.add(ident)
        kind = hook.get("kind") if hook.get("kind") in KINDS else "activity"
        lines = [_line(x, LINE_MAX) for x in (hook.get("lines") if isinstance(hook.get("lines"), list) else [])]
        out.append({"id": ident, "kind": kind, "name": _line(hook.get("name"), LINE_MAX) or _line(ident, LINE_MAX),
                    "lines": [x for x in lines if x][:LINES_MAX]})
    return out


def tidy(name):
    """A name as the app shows it: one line, no dashes or quotes, no full stop, capped."""
    text = re.sub(r"\s*[\u2012-\u2015]\s*", ", ", str(name or ""))
    text = re.sub(r"\s+", " ", text).strip().strip("\"'`").strip()
    text = text.rstrip(".").strip()
    if len(text) > NAME_MAX:
        text = text[:NAME_MAX].rsplit(" ", 1)[0].rstrip(",;:")
    return text[:1].upper() + text[1:] if text else ""


def parse(raw):
    """The JSON object in a model's answer, or {}."""
    found = re.search(r"\{.*\}", str(raw or ""), re.S)
    if not found:
        return {}
    try:
        out = json.loads(found.group(0))
    except ValueError:
        return {}
    return out if isinstance(out, dict) else {}


def prompt(package, label, hooks):
    rows = [" | ".join([str(n), h["kind"], h["name"], "; ".join(h["lines"]) or "-"]) for n, h in enumerate(hooks, 1)]
    return f"App: {label or package} ({package})\nHooks:\n" + "\n".join(rows)


async def _chunk(package, label, hooks, ask, gate):
    async with gate:
        try:
            raw = await asyncio.wait_for(ask(prompt(package, label, hooks)), TIMEOUT_S)
        except Exception as error:
            logger.warning("naming %d hooks of %s failed: %s", len(hooks), package, error)
            return {}
    numbered = {str(n): h["id"] for n, h in enumerate(hooks, 1)}
    got = {numbered[str(k).strip()]: tidy(v) for k, v in parse(raw).items() if str(k).strip() in numbered and isinstance(v, str)}
    fresh = {k: v for k, v in got.items() if v}
    _save(package, fresh)
    return fresh


def gate():
    """One limit on naming calls for the whole hub, made on the loop that uses it."""
    loop = asyncio.get_running_loop()
    if _gate.get("loop") is not loop:
        _gate.update(loop=loop, gate=asyncio.Semaphore(PARALLEL))
    return _gate["gate"]


async def _name(package, label, missing, ask):
    parts = [missing[i:i + CHUNK] for i in range(0, len(missing), CHUNK)]
    await asyncio.gather(*(_chunk(package, label, part, ask, gate()) for part in parts))


async def name_app(package, label, hooks, ask=None):
    """Names for an app's hooks, naming the ones not named yet: {package, names, missing}.

    Saved names answer at once. Up to HOOKS_MAX of the rest go to the model, at most CHUNK hooks a
    call, so a huge app is named over a few visits. A request for an app whose run is going waits
    for it, then names what that run did not cover. The standby only answers what it has, so the
    Pi's file stays the one that names.
    """
    package = _line(package, LINE_MAX)
    if not package:
        raise ValueError("package is required")
    hooks = clean_hooks(hooks)
    saved = names(package)
    tried = set()
    while not standby.is_standby():
        missing = [h for h in hooks if h["id"] not in saved and h["id"] not in tried][:HOOKS_MAX]
        if not missing:
            break
        held = _running.get(package)
        if held is None:
            ids = {h["id"] for h in missing}
            task = asyncio.ensure_future(_name(package, _line(label, LINE_MAX), missing, ask or quick().ask))
            held = (task, ids)
            _running[package] = held
            task.add_done_callback(lambda done, pkg=package, mine=held: _running.pop(pkg, None) if _running.get(pkg) is mine else None)
        await asyncio.shield(held[0])
        tried |= held[1]
        saved = names(package)
        if held[1] >= {h["id"] for h in missing}:
            break
    wanted = {h["id"] for h in hooks}
    out = {k: v for k, v in saved.items() if k in wanted}
    return {"package": package, "names": out, "missing": len(wanted) - len(out)}
