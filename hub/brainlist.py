"""Which interfaces, models and reasoning levels can answer him, and how a pick of his is stored.

An interface is the way to a model: Claude Code on this box (the default), or a provider that speaks the
OpenAI API. Claude Code tells its own models and the levels each one takes, a provider lists its models at
/models. Both lists are kept for an hour and read again when asked.

A model he picks is the model that answers: picking one for Claude Code turns Auto (hub/route.py) off, and
picking a provider's model first gets one real reply out of it. The parts with a model of their own, such as
mail and scheduled tasks, are PARTS. hub/brainroutes.py serves all of it; docs/api.md, Interfaces and models.
"""

import json
import logging
import os
import re
import subprocess
import threading
import time
from dataclasses import dataclass, replace
from urllib.parse import urlsplit

import httpx

from . import brains, claudeauth, components, events, llm, mailbox, models, route, settings
from .modules import meals, pizza

logger = logging.getLogger(__name__)

CLAUDE = "claude"
DEFAULT = llm.DEFAULT_PROVIDER
LEVELS = ("none", "minimal", "low", "medium", "high", "xhigh", "max")
CLAUDE_LEVELS = ("low", "medium", "high", "xhigh", "max")
API_LEVELS = ("low", "medium", "high")
KEEP_S = 3600
RETRY_S = 300
CLAUDE_WAIT_S = 25
TIMEOUT_S = 20
MODEL_RE = re.compile(r"^[A-Za-z0-9~@][\w.:/@~+\[\]-]{0,199}$")
CLAUDE_RE = re.compile(r"^claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?(?:-\d{8})?$")
# What a provider lists beside its chat models.
NOT_CHAT = re.compile(r"embed|whisper|transcri|\btts\b|-tts|speech|moderation|rerank|dall-e|image|imagen|veo|sora|realtime|audio|guard|\bocr\b|-ocr|aqa",
                      re.I)
ALIASES = {"opus": models.OPUS}


class Problem(Exception):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status, self.detail = status, detail


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    page: str = ""
    keyless: bool = False
    # A page that answers only a good key, for a provider whose list of models is open to all.
    key_check: str = ""


PROVIDERS = (
    Provider("openrouter", "OpenRouter", "https://openrouter.ai/settings/keys", key_check="/key"),
    Provider("openai", "OpenAI", "https://platform.openai.com/api-keys"),
    Provider("gemini", "Gemini", "https://aistudio.google.com/apikey"),
    Provider("groq", "Groq", "https://console.groq.com/keys"),
    Provider("mistral", "Mistral", "https://console.mistral.ai/api-keys"),
    Provider("ollama", "Ollama", keyless=True),
)
# Who answers at an address, for a provider kept under another name.
HOSTS = {"api.fireworks.ai": Provider("", "Fireworks", "https://app.fireworks.ai/settings/users/api-keys"),
         "api.anthropic.com": Provider("", "Anthropic", "https://platform.claude.com/settings/keys"),
         **{urlsplit(settings.DEFAULTS[f"provider.{p.id}.base_url"]).hostname: p for p in PROVIDERS if not p.keyless}}
STORED_RE = re.compile(r"^provider\.([\w-]+)\.base_url$")

_lock = threading.Lock()
_claude = {"at": 0.0, "of": None, "models": [], "ok": False}
_listed = {}


# =========================================================== interfaces
def _host(base):
    return urlsplit(base).hostname or ""


def _address(provider):
    return str(settings.get(llm.provider_key(provider, "base_url")) or "").rstrip("/")


def _key(provider):
    return str(settings.get(llm.provider_key(provider, "api_key")) or "")


def _at(pid, name):
    """A provider stored under pid, as what its address says it is. A server nobody knows may need no key."""
    known = HOSTS.get(_host(_address(pid)))
    return replace(known, id=pid) if known else Provider(pid, name, keyless=True)


def providers():
    """Every provider the hub knows: the one under llm_base_url, the presets, and any other stored by name."""
    base, used = _address(DEFAULT), llm.provider()
    found = [_at(DEFAULT, _host(base) or "Other server")]
    found += [p for p in PROVIDERS if _address(p.id) != base or p.id == used]
    known = {p.id for p in PROVIDERS} | {DEFAULT}
    for row in settings.stored():
        match = STORED_RE.match(row["key"])
        if match and match[1] not in known and row["value"] and (_address(match[1]) != base or match[1] == used):
            found.append(_at(match[1], match[1].capitalize()))
    return found


def provider(interface):
    found = next((p for p in providers() if p.id == interface), None)
    if found is None:
        raise Problem(404, "no such interface")
    return found


def current():
    """The id of the interface that answers him now."""
    return CLAUDE if brains.backend() == CLAUDE else llm.provider()


def _claude_problem():
    if not brains.executable("claude"):
        return "not_installed"
    return "signed_out" if claudeauth.needed() else ""


def _problem(row):
    if not _address(row.id):
        return "no_address"
    return "" if row.keyless or _key(row.id) else "no_key"


def interfaces():
    problem = _claude_problem()
    rows = [{"id": CLAUDE, "name": "Claude Code", "kind": "claude", "ready": not problem, "problem": problem or None,
             "model": brains.model_for(CLAUDE), "effort": brains.effort(), "keyless": True, "key_set": False,
             "key": None, "address": None, "address_key": None, "page": None}]
    for row in providers():
        problem = _problem(row)
        rows.append({"id": row.id, "name": row.name, "kind": "api", "ready": not problem, "problem": problem or None,
                     "model": llm.model_of(row.id), "effort": llm.effort(), "keyless": row.keyless,
                     "key_set": bool(_key(row.id)), "key": llm.provider_key(row.id, "api_key"),
                     "address": _address(row.id), "address_key": llm.provider_key(row.id, "base_url"), "page": row.page or None})
    return rows


# =========================================================== models
def pretty(model):
    """A model's name for a screen, from its id alone."""
    text = str(model or "")
    match = CLAUDE_RE.match(text)
    if match:
        return f"{match[1].capitalize()} {match[2]}" + (f".{match[3]}" if match[3] else "")
    return text.rsplit("/", 1)[-1] or text


def name_of(interface, model):
    """The name the interface itself gives the model when its list is held, else one made from the id."""
    return next((row["name"] for row in _held(interface) if row["id"] == model), "") or pretty(model)


def _row(mid, name, levels, default=None, more=False):
    levels = [level for level in LEVELS if level in levels]
    if default not in levels:
        default = "medium" if "medium" in levels else (levels[0] if levels else None)
    return {"id": mid, "name": name or pretty(mid), "levels": levels, "default_level": default, "more": more}


# What the list falls back to on a box where Claude Code does not tell its own.
CLAUDE_KNOWN = tuple(_row(mid, "", CLAUDE_LEVELS) for mid in (models.OPUS, "claude-fable-5-2", "claude-sonnet-5-6"))


def _ask_claude(binary):
    """Claude Code's own list, from the handshake its SDK starts a session with. No message goes to a model."""
    env = claudeauth.env()
    env.pop("CLAUDECODE", None)
    proc = subprocess.Popen(
        [binary, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--tools", "",
         "--setting-sources", "", "--strict-mcp-config", "--no-session-persistence"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=str(brains.home()), env=env,
        text=True, start_new_session=True)
    stop = threading.Timer(CLAUDE_WAIT_S, proc.kill)
    stop.start()
    try:
        proc.stdin.write(json.dumps({"type": "control_request", "request_id": "models",
                                     "request": {"subtype": "initialize"}}) + "\n")
        proc.stdin.flush()
        for line in proc.stdout:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict) and event.get("type") == "control_response":
                return ((event.get("response") or {}).get("response") or {}).get("models") or []
        return []
    finally:
        stop.cancel()
        proc.kill()
        proc.wait()
        proc.stdin.close()
        proc.stdout.close()


def read_claude(rows):
    """The rows of Claude Code's list as the hub shows them: each model once, without the ones it never uses."""
    found = {}
    for row in rows if isinstance(rows, list) else []:
        mid = str((row.get("resolvedModel") or row.get("value") or "") if isinstance(row, dict) else "")
        if not mid or row.get("value") == "default" or mid in found or models.current(mid) != mid:
            continue
        found[mid] = _row(mid, str(row.get("displayName") or ""), row.get("supportedEffortLevels") or [],
                          more=bool(row.get("overflow")))
    return list(found.values())


def claude_models(refresh=False):
    binary = brains.executable("claude")
    try:
        of = (os.path.realpath(binary), os.stat(binary).st_mtime) if binary else None
    except OSError:
        of = (binary, 0)
    with _lock:
        keep = KEEP_S if _claude["ok"] else RETRY_S
        if _claude["models"] and _claude["of"] == of and not refresh and time.time() - _claude["at"] < keep:
            return list(_claude["models"])
        found = []
        if binary:
            try:
                found = read_claude(_ask_claude(binary))
            except (OSError, ValueError) as error:
                logger.warning("claude did not tell its models: %s", error)
        held = _claude["models"] if _claude["ok"] else []
        _claude.update(at=time.time(), of=of, ok=bool(found or held), models=found or held or list(CLAUDE_KNOWN))
        return list(_claude["models"])


def _slot(interface):
    return (_address(interface), hash(_key(interface)))


def read_listed(rows):
    """The chat models of a provider's /models. What it says about tools and levels counts; what it leaves out is guessed."""
    found = []
    for row in rows if isinstance(rows, list) else []:
        mid = str(row.get("id") or "") if isinstance(row, dict) else ""
        mid = mid.removeprefix("models/")
        takes = row.get("supported_parameters") if mid else None
        if not mid or not MODEL_RE.match(mid) or models.current(mid) != mid:
            continue
        if row.get("supports_chat") is False or row.get("supports_tools") is False:
            continue
        if isinstance(takes, list):
            if "tools" not in takes:
                continue
        elif NOT_CHAT.search(mid):
            continue
        reasoning = row.get("reasoning") if isinstance(row.get("reasoning"), dict) else {}
        levels = reasoning.get("supported_efforts")
        if not isinstance(levels, list):
            told = isinstance(takes, list)
            levels = API_LEVELS if not told or "reasoning_effort" in takes or "reasoning" in takes else ()
        found.append(_row(mid, str(row.get("name") or ""), levels, reasoning.get("default_effort")))
    return sorted(found, key=lambda each: each["name"].lower())


def _why(error, name):
    if isinstance(error, httpx.HTTPStatusError):
        status = error.response.status_code
        if status in (400, 401, 403):
            return Problem(400, f"{name} refused the key.")
        return Problem(502, f"{name} answered with an error ({status}).")
    return Problem(502, f"{name} could not be reached.")


def fetch(base, key, path, name):
    """One GET from a provider, or a Problem that says in plain words what went wrong."""
    try:
        reply = httpx.get(f"{base}{path}", headers=llm.headers(key), timeout=TIMEOUT_S)
        reply.raise_for_status()
        return reply.json()
    except ValueError:
        raise Problem(502, f"{name} gave an answer the hub could not read.") from None
    except (httpx.HTTPError, httpx.InvalidURL) as error:
        raise _why(error, name) from None


def api_models(interface, refresh=False):
    row = provider(interface)
    slot = _slot(interface)
    held = _listed.get(slot)
    if held and not refresh and time.time() - held["at"] < KEEP_S:
        return list(held["models"])
    if _problem(row):
        raise Problem(409, f"{row.name} has no key yet." if _problem(row) == "no_key" else f"{row.name} has no address yet.")
    if row.key_check:
        fetch(_address(interface), _key(interface), row.key_check, row.name)
    body = fetch(_address(interface), _key(interface), "/models", row.name)
    found = read_listed(body.get("data") if isinstance(body, dict) else body)
    _listed[slot] = {"at": time.time(), "models": found}
    return list(found)


def listing(interface, refresh=False):
    """The models of one interface. The one in use is always on it."""
    found = claude_models(refresh) if interface == CLAUDE else api_models(interface, refresh)
    used = brains.model_for(CLAUDE) if interface == CLAUDE else llm.model_of(interface)
    if used and all(row["id"] != used for row in found):
        found.insert(0, _row(used, "", CLAUDE_LEVELS if interface == CLAUDE else API_LEVELS))
    return found


# =========================================================== his pick
def read():
    """What answers him now, for GET /v1/brain."""
    interface = current()
    model = brains.model_for(CLAUDE) if interface == CLAUDE else llm.model_of(interface)
    effort = brains.effort() if interface == CLAUDE else llm.effort()
    return {
        "backend": brains.backend(), "interface": interface, "model": model, "name": name_of(interface, model),
        "effort": "" if _held_levels(interface, model) == [] else effort,
        "router": interface == CLAUDE and route.enabled(), "describe": brains.describe(),
    }


def _checked_model(interface, model):
    model = str(model).strip()
    if not MODEL_RE.match(model):
        raise Problem(400, "that is not a model name")
    if models.current(model) != model:
        raise Problem(400, "this hub does not use that model")
    return ALIASES.get(model, model) if interface == CLAUDE else model


def _held(interface):
    return _claude["models"] if interface == CLAUDE else (_listed.get(_slot(interface)) or {}).get("models") or []


def _held_levels(interface, model):
    """The levels the model takes, none for one that takes no level, or None when no list held says."""
    return next((row["levels"] for row in _held(interface) if row["id"] == model), None)


def _levels(interface, model):
    """The same, reading the list first when it is not held."""
    if not _held(interface):
        try:
            claude_models() if interface == CLAUDE else api_models(interface)
        except Problem as problem:
            logger.info("the levels of %s are not known: %s", model, problem.detail)
    return _held_levels(interface, model)


def _checked_effort(interface, model, effort):
    effort = str(effort).strip().lower()
    if effort not in LEVELS or interface == CLAUDE and effort not in CLAUDE_LEVELS:
        raise Problem(400, "that is not a reasoning level")
    levels = _levels(interface, model)
    if levels is not None and effort not in levels:
        raise Problem(400, f"{name_of(interface, model)} does not take that reasoning level")
    return effort


def _fitting(interface, model, effort):
    """The level to keep when only the model changes: the one in use, or the nearest one the model takes."""
    levels = _levels(interface, model)
    if not levels or effort in levels or effort not in LEVELS:
        return effort
    return min(levels, key=lambda level: abs(LEVELS.index(level) - LEVELS.index(effort)))


# Every turn hands the model tools, so one that refuses them has to fail its trial.
TRIAL_TOOL = {"type": "function", "function": {"name": "now", "description": "The time.",
                                               "parameters": {"type": "object", "properties": {}}}}


def try_out(interface, model, effort):
    """One real reply from a provider's model before it becomes his brain."""
    try:
        llm.chat([{"role": "user", "content": "Reply with the word ready."}], tools=[TRIAL_TOOL],
                 brain=llm.resolve_brain(f"{interface}|{model}"), effort=effort, timeout=60)
    except llm.LLMError as error:
        logger.warning("%s on %s did not answer: %s", model, interface, error)
        raise Problem(502, f"{provider(interface).name} did not respond with {pretty(model)}. Nothing was changed.") from None


def pick(interface=None, model=None, effort=None, auto=None, backend=None):
    """Stores his pick, checked first, and answers read(). It counts from his next message."""
    if backend and backend not in brains.BACKENDS:
        raise Problem(400, f"backend must be one of {', '.join(brains.BACKENDS)}")
    target = interface or (CLAUDE if backend == CLAUDE else llm.provider() if backend else current())
    if auto and (model or effort):
        raise Problem(400, "Auto picks the model and the level itself")
    if target == CLAUDE:
        writes = _pick_claude(model, effort, auto)
    elif backend and not interface and not auto:
        writes = _switch_api(target, model, effort)
    else:
        if auto:
            raise Problem(400, "Auto works with Claude Code only")
        writes = _pick_api(target, model, effort)
    for key, value in writes.items():
        settings.set_setting(key, value)
    events.publish({"kind": "brain"})
    return read()


def _pick_claude(model, effort, auto):
    if _claude_problem() == "not_installed":
        raise Problem(409, "Claude Code is not installed on the hub.")
    writes = {"brain.backend": CLAUDE}
    if auto:
        return {**writes, "route.enabled": "on"}
    if effort and not model and auto is None and route.enabled():
        raise Problem(409, "Auto picks the level too. Pick a model first.")
    chosen = _checked_model(CLAUDE, model) if model else brains.model_for(CLAUDE)
    if model:
        writes["brain.claude.model"] = chosen
    level = _checked_effort(CLAUDE, chosen, effort) if effort else _fitting(CLAUDE, chosen, brains.effort())
    if effort or level != brains.effort():
        writes["brain.claude.effort"] = level
    if model or auto is False:
        writes["route.enabled"] = "off"
    return writes


def _switch_api(target, model, effort):
    """The older switch, backend "api" with no interface: stored as it comes, since he may set it up before the key."""
    writes = {"brain.backend": "api"}
    if model:
        writes[llm.provider_key(target, "model")] = _checked_model(target, model)
    if effort:
        writes["brain.api.effort"] = _checked_effort(target, writes.get(llm.provider_key(target, "model")) or llm.model_of(target), effort)
    return writes


def _pick_api(target, model, effort):
    row = provider(target)
    problem = _problem(row)
    if problem:
        raise Problem(409, f"{row.name} has no key yet." if problem == "no_key" else f"{row.name} has no address yet.")
    chosen = _checked_model(target, model) if model else llm.model_of(target)
    if not chosen:
        raise Problem(400, f"pick a model of {row.name}")
    level = _checked_effort(target, chosen, effort) if effort else _fitting(target, chosen, llm.effort())
    if (target, chosen) != (current(), llm.model_of(target)) or effort:
        try_out(target, chosen, level)
    return {"brain.backend": "api", "brain.api.provider": target, llm.provider_key(target, "model"): chosen,
            "brain.api.effort": level}


# =========================================================== parts with a model of their own
@dataclass(frozen=True)
class Part:
    id: str
    group: str
    label: str
    # One setting holds "model|effort", or the model and the effort each have their own.
    key: str
    effort_key: str = ""
    model: str = models.OPUS
    effort: str = models.EFFORT
    # The stored value that means the part has no model of its own; None when it must have one.
    same: str = None
    part: str = ""


def _tier(tier, label):
    model, _, effort = route.TIER_DEFAULTS[tier].partition("|")
    return Part(f"tier.{tier}", "auto", label, f"route.tier.{tier}", model=model, effort=effort)


def _both(value):
    model, _, effort = value.partition("|")
    return {"model": model, "effort": effort}


PARTS = (
    _tier("fast", "Quick commands"),
    _tier("voice", "Short questions"),
    _tier("standard", "Everyday work"),
    _tier("chat", "Longer work"),
    _tier("deep", "Hard problems"),
    Part("spoken.quick", "auto", "Quick voice requests", "route.spoken_quick", **_both(route.SPOKEN_QUICK_DEFAULT)),
    Part("spoken.think", "auto", "Longer voice requests", "route.spoken", **_both(route.SPOKEN_DEFAULT)),
    Part("scheduled", "work", "Scheduled tasks", brains.SCHEDULED_KEY, model="", effort="", same=""),
    Part("mail.people", "work", "Mail from people", "mail.model.priority", "mail.effort.priority",
         mailbox.DEFAULTS["mail.model.priority"], mailbox.DEFAULTS["mail.effort.priority"], part="mail"),
    Part("mail.machines", "work", "Automated mail", "mail.model.default", "mail.effort.default",
         mailbox.DEFAULTS["mail.model.default"], mailbox.DEFAULTS["mail.effort.default"], part="mail"),
    Part("mail.replies", "work", "Mail replies", "mail.model.reply", "mail.effort.reply",
         mailbox.DEFAULTS["mail.model.reply"], mailbox.DEFAULTS["mail.effort.reply"], part="mail"),
    Part("meals.photos", "work", "Meal photos", "meals.photo_model", "meals.photo_effort", meals.MODEL, meals.EFFORT, part="phone"),
    Part("food.orders", "work", "Food orders", "food.pizza_model", "food.pizza_effort", pizza.MODEL, pizza.EFFORT, part="purchases"),
    Part("selftest.fixes", "work", "Fixing himself", "selftest.fix_model", "selftest.fix_effort",
         settings.DEFAULTS["selftest.fix_model"], settings.DEFAULTS["selftest.fix_effort"], part="selftest"),
)
BY_ID = {part.id: part for part in PARTS}


def _part_value(part):
    """(model, effort) as the part runs, or None when it has no model of its own."""
    stored = str(settings.get(part.key) or "").strip()
    model, _, effort = stored.partition("|")
    if part.effort_key:
        effort = str(settings.get(part.effort_key) or "").strip()
    if not stored and part.same == "":
        return None
    if stored.lower() in ("0", "off", "false", "no", "tier"):
        return None
    model = model.strip() or part.model
    return ALIASES.get(model, model), effort.strip() or part.effort


def part_row(part):
    value = _part_value(part)
    default = {"model": ALIASES.get(part.model, part.model), "name": pretty(ALIASES.get(part.model, part.model)),
               "effort": part.effort} if part.model else None
    return {"id": part.id, "group": part.group, "label": part.label, "can_follow": part.same is not None,
            "model": value[0] if value else None, "name": name_of(CLAUDE, value[0]) if value else None,
            "effort": value[1] if value else None, "default": default}


def parts():
    return [part_row(part) for part in PARTS if not part.part or components.on(part.part)]


def set_part(pid, model=None, effort=None):
    """Gives a part its own model and level, both always of Claude Code. Without a model it goes back to its default."""
    part = BY_ID.get(pid)
    if part is None:
        raise Problem(404, "no such part")
    if not model:
        writes = {part.key: ""} | ({part.effort_key: ""} if part.effort_key else {})
    else:
        model = _checked_model(CLAUDE, model)
        now = _part_value(part)
        kept = (now[1] if now else "") or part.effort or models.EFFORT
        level = _checked_effort(CLAUDE, model, effort) if effort else _fitting(CLAUDE, model, kept)
        writes = {part.key: model, part.effort_key: level} if part.effort_key else {part.key: f"{model}|{level}"}
    for key, value in writes.items():
        settings.set_setting(key, value)
    return part_row(part)


# =========================================================== who answers when Claude cannot
FALLBACKS = {"failed": "brain.fallback", "signed_out": "brain.fallback.gemini"}


def fallbacks():
    """For each case the interface and model that answer instead, None for nobody."""
    out = {}
    for case, brain in (("failed", brains.fallback_name()), ("signed_out", brains.signed_out_name())):
        interface, _, model = brain.partition("|")
        out[case] = {"interface": interface, "model": model, "name": name_of(interface, model)} if brain else None
    return out


def set_fallback(case, interface=None, model=None):
    if case not in FALLBACKS:
        raise Problem(404, "no such case")
    if not interface:
        settings.set_setting(FALLBACKS[case], "off")
        return fallbacks()
    if interface == CLAUDE:
        raise Problem(400, "Claude Code cannot stand in for itself")
    row = provider(interface)
    if _problem(row):
        raise Problem(409, f"{row.name} has no key yet." if _problem(row) == "no_key" else f"{row.name} has no address yet.")
    model = _checked_model(interface, model or llm.model_of(interface))
    try_out(interface, model, _fitting(interface, model, llm.effort()))
    settings.set_setting(FALLBACKS[case], f"{interface}|{model}")
    return fallbacks()


def choices():
    """Everything the settings page shows about his brain, for GET /v1/brain/choices. No provider is asked."""
    return {**read(), "interfaces": interfaces(), "parts": parts(), "fallbacks": fallbacks()}
