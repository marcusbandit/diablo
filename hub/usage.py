"""What the paid services behind Diablo have used, for GET /v1/usage and the Usage panel.

Every call the hub makes to one of them writes one row through record(), at the place the
call is made. Providers with a usage API (OpenRouter, Fireworks) are read on a thread of
their own at most every PROVIDER_TTL seconds; report() only reads what is cached, so a turn
or a request never waits on a provider. No key ever leaves this module.
"""

import datetime
import hashlib
import json
import re
import logging
import threading
import time
from urllib.parse import urlparse

import httpx

from . import claudeusage, dailylimit, db, fishaudio, settings, sttbackends, usagesetup, usageview

logger = logging.getLogger(__name__)

PROVIDER_TTL = 300
FIRST_WAIT = 8
TIMEOUT = 10
DAYS = 14
KEEP_DAYS = 400
NEAR = 0.8
RECHECK_WAIT = 20
SERVICES = ("claude", "openrouter", "fireworks", "groq", "cartesia", "fish")
LOCAL = ("kokoro",)
UNITS = ("calls", "tokens", "seconds", "characters", "bytes")
GROQ_PRICE_HOUR = {"whisper-large-v3-turbo": 0.04, "whisper-large-v3": 0.111}
GROQ_MIN_SECONDS = 10
STT_ONLY = ("elevenlabs",)
SETTABLE = ("cartesia",)
MOST_LEFT = 1_000_000_000
NEEDS_PERMISSION = ("cartesia", "fireworks")
ELEVENLABS_PRICE_HOUR = {"scribe_v3": 0.20 * 1.2}
OPENROUTER = "https://openrouter.ai/api/v1"
FIREWORKS = "https://api.fireworks.ai/v1"
CARTESIA = "https://api.cartesia.ai"
CARTESIA_VERSION = "2026-08-14"
OUT_SKIP_S = 600
# Cartesia's plan renews once a month, so it is left alone longer (the desk does the same, voice/tts.py).
OUT_SKIPS = {"cartesia": 6 * 3600}
CREDIT_WORDS = ("credit", "overage")
WINDOWS = {
    "five_hour": "5 hour window", "seven_day": "This week", "seven_day_opus": "This week, Opus",
    "seven_day_sonnet": "This week, Sonnet", "seven_day_oauth_apps": "This week, apps",
}
FREE = [
    {"name": "Telegram", "why": "the bot API is free"},
    {"name": "Hue", "why": "the bridge is on the home network"},
    {"name": "gvoice", "why": "dictation on the desktop, no key"},
]

_cache = {}
_running = {}
_guard = threading.Lock()


def service_for(base_url):
    host = (urlparse(str(base_url or "")).hostname or "").lower()
    for name in ("fireworks", "openrouter", "groq", "cartesia", "fish", "elevenlabs", "anthropic", "openai"):
        if name in host:
            return name
    return host or "unknown"


def record(service, model="", unit="calls", units=1, tokens_in=0, tokens_out=0, cost=None, origin="hub", ok=True):
    try:
        db.add_usage(time.time(), str(service), str(model or "")[:120], unit, float(units or 0),
                     int(tokens_in or 0), int(tokens_out or 0), cost, str(origin or "")[:40], ok)
    except Exception as error:
        logger.warning("could not log a %s call: %s", service, type(error).__name__)
    if ok and float(units or 0) > 0 and service in OUT_TRACKED:
        clear_out(service)


OUT_TRACKED = ("cartesia", "fish")


def credit_error(status, body=""):
    """True when a provider refused a call because the plan's credits or quota ran out."""
    if status == 402:
        return True
    if status in (403, 429):
        text = str(body or "").lower()
        return any(word in text for word in CREDIT_WORDS)
    return False


def refused_for_credits(error):
    """credit_error() for an httpx.HTTPStatusError, reading a streamed body first."""
    answer = getattr(error, "response", None)
    if answer is None:
        return False
    try:
        answer.read()
        body = answer.text
    except Exception:
        body = ""
    return credit_error(getattr(answer, "status_code", None), body)


def _out_key(service):
    return f"usage.out.{service}"


def out_state(service):
    """{"at", "origin"} of the last refusal for want of credits, or None while the service works."""
    try:
        found = json.loads(settings.get(_out_key(service)) or "null")
    except ValueError:
        return None
    return found if isinstance(found, dict) and found.get("at") else None


def is_out(service, now=None, within=None):
    """True for a while after the service said it is out of credits, so callers skip it."""
    found = out_state(service)
    within = within or OUT_SKIPS.get(service, OUT_SKIP_S)
    return bool(found) and (now or time.time()) - float(found["at"]) < within


def mark_out(service, origin="hub"):
    first = out_state(service) is None
    try:
        settings.set_setting(_out_key(service), json.dumps({"at": time.time(), "origin": str(origin or "")[:40]}))
    except Exception:
        logger.exception("could not mark %s out of credits", service)
        return
    if first:
        logger.warning("%s is out of credits (seen from %s)", service, origin)
        try:
            from . import parts

            for look in parts.hooks("out of credits"):
                look()
        except Exception:
            logger.exception("could not wake the spend watch")


def clear_out(service):
    try:
        if settings.get(_out_key(service)):
            settings.set_setting(_out_key(service), "")
    except Exception:
        logger.exception("could not clear the %s out mark", service)


def record_chat(base_url, model, body, ok=True, origin="hub"):
    """One chat completion against an OpenAI style provider; tokens, and the cost where the provider
    sends one, from its usage block."""
    used = (body or {}).get("usage") or {} if isinstance(body, dict) else {}
    tokens_in = int(used.get("prompt_tokens") or 0)
    tokens_out = int(used.get("completion_tokens") or 0)
    cost = used.get("cost")
    record(service_for(base_url), model, "tokens", tokens_in + tokens_out, tokens_in, tokens_out,
           float(cost) if isinstance(cost, (int, float)) else None, origin, ok)


def record_decision(model, answer, origin="jev"):
    """One Jev decision, with the tokens and the cost OpenRouter sends back with it."""
    used = {}
    if answer.is_success:
        try:
            used = answer.json().get("usage") or {}
        except (ValueError, AttributeError):
            used = {}
    cost = used.get("cost")
    record("openrouter", model, "calls", 1, used.get("input_tokens"), used.get("output_tokens"),
           float(cost) if isinstance(cost, (int, float)) else None, origin, answer.is_success)


def audio_seconds(data, filename=""):
    """Length of an Ogg Opus or WAV clip from its own headers; 0 when it cannot tell."""
    try:
        if data[:4] == b"OggS":
            last = data.rfind(b"OggS")
            granule = int.from_bytes(data[last + 6:last + 14], "little", signed=True)
            return max(0.0, granule / 48000)
        if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
            channels = int.from_bytes(data[22:24], "little")
            rate = int.from_bytes(data[24:28], "little")
            bits = int.from_bytes(data[34:36], "little")
            at = data.find(b"data", 12)
            if at < 0 or not (channels and rate and bits):
                return 0.0
            size = int.from_bytes(data[at + 4:at + 8], "little")
            size = min(size, len(data) - at - 8)
            return size / (rate * channels * bits / 8)
    except (TypeError, ValueError, IndexError):
        pass
    return 0.0


def transcription_cost(service, model, seconds):
    if service == "elevenlabs":
        price = ELEVENLABS_PRICE_HOUR.get(str(model))
        return None if price is None else seconds / 3600 * price
    price = GROQ_PRICE_HOUR.get(str(model)) if service == "groq" else None
    if price is None:
        return None
    return max(seconds, GROQ_MIN_SECONDS) / 3600 * price


def record_transcription(base_url, model, data, filename="", headers=None, ok=True, origin="hub", service=None):
    service = service or service_for(base_url)
    seconds = round(audio_seconds(data, filename), 1)
    record(service, model, "seconds", seconds, cost=transcription_cost(service, model, seconds) if ok else None,
           origin=origin, ok=ok)
    if headers is not None:
        keep_limits(service, headers)


def record_speech(model, text, ok=True, origin="hub"):
    record("cartesia", model or "sonic-latest", "characters", len(str(text or "")), origin=origin, ok=ok)


def record_fish(model, text, ok=True, origin="hub"):
    """One Fish Audio line, counted the way Fish bills it: UTF-8 bytes of the text, priced at the
    S3 Pro list price."""
    units = fishaudio.bytes_of(text)
    model = model or fishaudio.MODEL
    record("fish", model, "bytes", units, cost=fishaudio.cost(units, model) if ok else None, origin=origin, ok=ok)


def call_cost(service, model, unit, units):
    """The list price of one call reported from outside the hub, or None when there is none."""
    if unit == "seconds":
        return transcription_cost(service, model, units)
    if service == "fish" and unit == "bytes":
        return fishaudio.cost(units, model)
    return None


def record_claude(previous, result_event):
    """The new share of one claude CLI turn. modelUsage and total_cost_usd add up over the
    life of the process, so each model's row is its growth since `previous`; returns the
    snapshot to keep for the next turn."""
    models = result_event.get("modelUsage") or {}
    snapshot = {}
    for model, seen in models.items():
        if not isinstance(seen, dict):
            continue
        now = {
            "in": int(seen.get("inputTokens") or 0) + int(seen.get("cacheCreationInputTokens") or 0),
            "read": int(seen.get("cacheReadInputTokens") or 0),
            "out": int(seen.get("outputTokens") or 0),
            "cost": float(seen.get("costUSD") or 0.0),
        }
        snapshot[model] = now
        before = previous.get(model) or {}
        grew = {key: now[key] - before.get(key, 0) for key in now}
        if any(value < 0 for value in grew.values()):
            grew = now
        if not any(grew.values()):
            continue
        record("claude", model, "tokens", grew["in"] + grew["read"] + grew["out"], grew["in"], grew["out"],
               round(grew["cost"], 6), "claude")
    if not models:
        used = result_event.get("usage") or {}
        fresh = int(used.get("input_tokens") or 0) + int(used.get("cache_creation_input_tokens") or 0)
        out = int(used.get("output_tokens") or 0)
        if fresh or out:
            record("claude", "", "tokens", fresh + int(used.get("cache_read_input_tokens") or 0) + out, fresh, out,
                   None, "claude")
    return snapshot


def keep_limits(service, headers):
    found = {str(k).lower(): str(v) for k, v in dict(headers).items() if str(k).lower().startswith("x-ratelimit-")}
    if not found:
        return
    try:
        settings.set_setting(f"usage.limits.{service}", json.dumps({"headers": found, "at": time.time()}))
    except Exception:
        logger.exception("could not keep the %s rate limits", service)


def _flag(key):
    return str(settings.get(key) or "").strip()


def _fetch_openrouter():
    key = _flag("provider.openrouter.api_key")
    if not key:
        return None
    headers = {"Authorization": f"Bearer {key}"}
    info = httpx.get(f"{OPENROUTER}/key", headers=headers, timeout=TIMEOUT)
    info.raise_for_status()
    data = info.json().get("data") or {}
    out = {
        "today": data.get("usage_daily"), "week": data.get("usage_weekly"), "month": data.get("usage_monthly"),
        "total": data.get("usage"), "limit": data.get("limit"), "limit_remaining": data.get("limit_remaining"),
        "limit_reset": data.get("limit_reset"), "free_tier": bool(data.get("is_free_tier")),
        "free_requests": data.get("free_model_daily_requests") if isinstance(data.get("free_model_daily_requests"), dict) else None,
        "credits": None, "credits_used": None,
    }
    manager = _flag("usage.openrouter.management_key")
    try:
        credits = httpx.get(f"{OPENROUTER}/credits", headers={"Authorization": f"Bearer {manager or key}"},
                            timeout=TIMEOUT)
        if credits.status_code == 200:
            body = credits.json().get("data") or {}
            out["credits"] = body.get("total_credits")
            out["credits_used"] = body.get("total_usage")
            out["credits_read"] = time.time()
        elif credits.status_code in (401, 403):
            out["needs"] = usagesetup.NO_PERMISSION
            if manager:
                out["needs"], out["manager_refused"] = usagesetup.REFUSED, True
        elif credits.status_code != 404:
            credits.raise_for_status()
    except (httpx.HTTPError, ValueError) as error:
        logger.warning("usage read of openrouter credits failed: %s", type(error).__name__)
        old = (_cache.get("openrouter") or _last_read("openrouter")).get("data") or {}
        out.update(needs=usagesetup.UNREACHABLE, credits=old.get("credits"), credits_used=old.get("credits_used"),
                   credits_read=old.get("credits_read"))
    return out


def _nanos(value):
    if not isinstance(value, dict):
        return 0.0
    return float(value.get("units") or 0) + float(value.get("nanos") or 0) / 1e9


def _stamp(moment):
    return moment.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _fireworks_account(headers):
    owner = hashlib.sha256(headers["Authorization"].encode()).hexdigest()
    known = _cache.get("fireworks.account")
    if known and known[0] == owner:
        return known[1]
    answer = httpx.get(f"{FIREWORKS}/accounts", headers=headers, timeout=TIMEOUT)
    answer.raise_for_status()
    accounts = answer.json().get("accounts") or []
    if not accounts:
        raise RuntimeError("the key sees no account")
    _cache["fireworks.account"] = (owner, accounts[0]["name"])
    return accounts[0]["name"]


def _fireworks_bill(headers, account, start, end):
    answer = httpx.get(f"{FIREWORKS}/{account}/billing/summary", headers=headers, timeout=TIMEOUT,
                       params={"startTime": _stamp(start), "endTime": _stamp(end)})
    answer.raise_for_status()
    cost, tokens, models = 0.0, 0, {}
    for item in answer.json().get("lineItems") or []:
        spent = _nanos(item.get("totalCost"))
        cost += spent
        if str(item.get("category") or "").startswith("LLM"):
            tokens += int(float(item.get("quantity") or 0))
        name = str(item.get("groupingValue") or "other")
        models[name] = models.get(name, 0.0) + spent
    return {"cost": cost, "tokens": tokens, "models": models}


def _fetch_fireworks():
    key = _flag("llm_api_key")
    if not key or service_for(settings.get("llm_base_url")) != "fireworks":
        return None
    headers = {"Authorization": f"Bearer {key}"}
    account = _fireworks_account(headers)
    now = datetime.datetime.now().astimezone()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    month = midnight.replace(day=1)
    out = {"month": _fireworks_bill(headers, account, month, now), "today": _fireworks_bill(headers, account, midnight, now),
           "spend_cap": None, "spend_used": None}
    try:
        quotas = httpx.get(f"{FIREWORKS}/{account}/quotas", headers=headers, timeout=TIMEOUT)
        if quotas.status_code == 200:
            for quota in quotas.json().get("quotas") or []:
                if str(quota.get("name") or "").endswith("/monthly-spend-usd"):
                    cap = float(quota.get("value") or 0)
                    if 0 < cap < 1e6:
                        out["spend_cap"] = cap
                        out["spend_used"] = float(quota.get("usage") or 0)
    except (httpx.HTTPError, ValueError):
        pass
    return out


def renews_day():
    try:
        day = int(_flag("usage.cartesia.renews_day") or 0)
    except ValueError:
        return 0
    return day if 1 <= day <= 31 else 0


def _on_day(year, month, day):
    while month > 12:
        year, month = year + 1, month - 12
    while month < 1:
        year, month = year - 1, month + 12
    last = (datetime.date(year + (month == 12), month % 12 + 1, 1) - datetime.timedelta(days=1)).day
    return datetime.datetime(year, month, min(day, last))


def billing_period(now, day=0):
    """(start, end) of the plan's month around `now`, local time: from the renewal day when it is
    known (usage.cartesia.renews_day), else the calendar month."""
    moment = datetime.datetime.fromtimestamp(now)
    day = day or 1
    start = _on_day(moment.year, moment.month, day)
    if start > moment:
        start = _on_day(moment.year, moment.month - 1, day)
    end = _on_day(start.year, start.month + 1, day)
    return start, end


def _fetch_cartesia():
    key = _flag("usage.cartesia.admin_key")
    if not key:
        return None
    start, end = billing_period(time.time(), renews_day())
    answer = httpx.get(f"{CARTESIA}/usage/credits", timeout=TIMEOUT,
                       headers={"Authorization": f"Bearer {key}", "Cartesia-Version": CARTESIA_VERSION},
                       params={"start_ts": _stamp(start.astimezone()), "end_ts": _stamp(datetime.datetime.now().astimezone())})
    answer.raise_for_status()
    buckets = answer.json().get("data") or []
    return {"credits": sum(int(b.get("credits") or 0) for b in buckets if isinstance(b, dict)),
            "since": start.timestamp()}


def _fetch_fish():
    key = fishaudio.key(settings.get, keyring=False)
    if not key:
        return None
    return fishaudio.account(key, timeout=TIMEOUT)


FETCHERS = {"openrouter": _fetch_openrouter, "fireworks": _fetch_fireworks, "cartesia": _fetch_cartesia,
            "fish": _fetch_fish}


def _why(error):
    if isinstance(error, httpx.HTTPStatusError):
        return f"answered {error.response.status_code}"
    if isinstance(error, httpx.TimeoutException):
        return "did not answer in time"
    if isinstance(error, httpx.HTTPError):
        return "could not be reached"
    return "gave an answer we could not read"


def _cause(name, error):
    status = error.response.status_code if isinstance(error, httpx.HTTPStatusError) else None
    if status == 403 and name in NEEDS_PERMISSION:
        return usagesetup.NO_PERMISSION
    return usagesetup.REFUSED if status in (401, 403) else usagesetup.UNREACHABLE


def _last_read(name):
    """The last good read, kept across restarts so an outage still has the last live figure."""
    try:
        found = json.loads(settings.get(f"usage.read.{name}") or "{}")
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def _keep_read(name, data, at):
    try:
        settings.set_setting(f"usage.read.{name}", json.dumps({"data": data, "read": at}) if data else "")
    except Exception as error:
        logger.warning("could not keep the %s usage read: %s", name, type(error).__name__)


def _current(name, data, read, now=None):
    """An old read with the figures of a day, week or month that has since ended taken out."""
    if not data or not read:
        return data
    then, today = datetime.datetime.fromtimestamp(read), datetime.datetime.fromtimestamp(now or time.time())
    new_day = then.date() != today.date()
    new_week = then.isocalendar()[:2] != today.isocalendar()[:2]
    new_month = (then.year, then.month) != (today.year, today.month)
    if name == "fireworks":
        return None if new_month else {**data, "today": None} if new_day else data
    if name == "openrouter":
        ended = [field for field, over in (("today", new_day), ("free_requests", new_day), ("week", new_week),
                                           ("month", new_month)) if over]
        reset = data.get("limit_reset")
        if reset and _reset_period(reset, read) != _reset_period(reset, today.timestamp()):
            ended.append("limit")
        return {**data, **dict.fromkeys(field for field in ended if field in data)}
    return data


def _refresh(name):
    try:
        data = FETCHERS[name]()
        entry = {"at": time.time(), "data": data, "error": "", "cause": ""}
    except Exception as error:
        logger.warning("usage read from %s failed: %s", name, type(error).__name__)
        cause = _cause(name, error)
        old = (_cache.get(name) or _last_read(name)) if cause == usagesetup.UNREACHABLE else {}
        entry = {"at": time.time(), "data": _current(name, old.get("data"), old.get("read")), "error": _why(error),
                 "read": old.get("read"), "cause": cause}
    else:
        entry["read"] = entry["at"]
    with _guard:
        if _running.get(name) is not threading.current_thread():
            return
        if not entry["cause"]:
            _keep_read(name, entry["data"], entry["at"])
        _cache[name] = entry
        _running.pop(name, None)


def _start(name):
    """A read on its own thread, the only one whose answer is kept from now on. Call under _guard."""
    worker = _running[name] = threading.Thread(target=_refresh, args=(name,), name=f"usage-{name}", daemon=True)
    worker.start()
    return worker


def provider(name, wait=False):
    """The cached read of a provider, refreshed on a thread once it is PROVIDER_TTL old."""
    with _guard:
        entry = _cache.get(name)
        stale = entry is None or time.time() - entry["at"] > PROVIDER_TTL
        worker = _running.get(name)
        if stale and worker is None:
            worker = _start(name)
    if wait and entry is None and worker is not None:
        worker.join(FIRST_WAIT)
    with _guard:
        return _cache.get(name)


def recheck(name):
    """Reads a provider again at once, for a key or permission that was just put right."""
    if name not in SERVICES:
        raise KeyError(name)
    if name not in FETCHERS:
        return
    with _guard:
        worker = _start(name)
    worker.join(RECHECK_WAIT)


def reread(name):
    """The same without waiting for the answer, for a key that was just checked."""
    if name in FETCHERS:
        with _guard:
            _start(name)


def _figure(live, left=None, unit="usd", since=None, typed=False, editable=False):
    """Where a service's amount left comes from: live from the provider, or our own estimate, since
    a moment when the owner set it. editable says he may set it, which a live figure never allows."""
    return {"live": live, "left": None if left is None else round(left, 4), "unit": unit, "since": since,
            "set": typed, "editable": editable}


def typed_left(service):
    """{"value", "at"} of what the owner last said is left on a service, or None."""
    try:
        found = json.loads(settings.get(f"usage.left.{service}") or "null")
        return {"value": float(found["value"]), "at": float(found["at"])}
    except (ValueError, TypeError, KeyError):
        return None


def _midnight(now):
    return datetime.datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0)


def _span(row, unit):
    row = row or {}
    return {
        "calls": int(row.get("calls") or 0),
        "units": round(float(row.get("units") or 0), 1),
        "unit": unit,
        "tokens_in": int(row.get("tokens_in") or 0),
        "tokens_out": int(row.get("tokens_out") or 0),
        "cost": round(float(row["cost"]), 6) if row.get("cost") is not None and row.get("priced") else None,
        "failed": int(row.get("failed") or 0),
        "unpriced": int(row.get("unpriced") or 0),
    }


def _history(days, service, field, start, count=DAYS):
    by_day = {row["day"]: row for row in days if row["service"] == service}
    out = []
    for n in range(count):
        day = (start + datetime.timedelta(days=n)).strftime("%Y-%m-%d")
        row = by_day.get(day) or {}
        value = row.get(field)
        out.append({"day": day, "value": round(float(value or 0), 4), "calls": int(row.get("calls") or 0),
                    "cost": round(float(row["cost"]), 6) if row.get("cost") is not None else None,
                    "tokens": int(row.get("tokens") or 0), "unpriced": int(row.get("unpriced") or 0)})
    return out


def _hours(rows, service, midnight, now):
    by_hour = {row["hour"]: row for row in rows if row["service"] == service}
    out = []
    for n in range(int((now - midnight) // 3600) + 1):
        row = by_hour.get(n) or {}
        out.append({"at": midnight + n * 3600, "calls": int(row.get("calls") or 0),
                    "cost": round(float(row["cost"]), 6) if row.get("cost") is not None else None,
                    "tokens": int(row.get("tokens") or 0), "unpriced": int(row.get("unpriced") or 0)})
    return out


def _status(limits, configured=True, out=False):
    if not configured:
        return "off"
    limits = [limit for limit in limits if not limit.get("renews") and not limit.get("derived")]
    if out or any((limit.get("fraction") or 0) >= 1 for limit in limits):
        return "out"
    if any((limit.get("fraction") or 0) >= NEAR for limit in limits):
        return "near"
    return "ok"


def _limit(label, used, maximum, unit, resets=None, note="", starts=None, period=None, steps=None, pace=True,
           rate=None, renews=False, derived=False, overuse=0.0):
    """One limit of a service. starts and resets bound its period, period names it for the spend
    watch (one notice per step per period), steps are the fractions it warns at, pace says whether
    a run-out projection is worth telling, and rate is its use per second when the period alone
    cannot give one. renews marks credit that tops itself up, so running low is nothing to tell.
    derived marks a share the hub worked out itself, which no provider enforces: it is shown, and never
    warned about or counted in the status. overuse is how many of its periods it is overrun by."""
    fraction = None
    if maximum:
        fraction = round(max(0.0, float(used or 0)) / float(maximum), 4)
    return {"label": label, "used": used, "max": maximum, "unit": unit, "fraction": fraction, "resets_at": resets,
            "note": note, "starts_at": starts, "period": period, "steps": list(steps) if steps else None,
            "pace": pace, "rate": rate, "renews": renews, "derived": derived, "overuse": overuse}


def _number(key):
    try:
        return max(0.0, float(_flag(key) or 0))
    except ValueError:
        return 0.0


def topped_up(start, spent, at, adds):
    """(left, level) of credit that began at start, with adds put in each time it falls to at:
    level is what the last top-up, or the start, brought it to."""
    left, level = start - spent, start
    if adds > 0 and left <= at:
        left += (int((at - left) / adds) + 1) * adds
        level = at + adds
    return left, level


def _credit_limit(left, level, bought):
    level = max(left, level)
    return _limit("Credit used", round(level - left, 4), round(level, 4), "usd", pace=False, renews=True,
                  period=f"credits-{bought:.2f}")


def _setup(service, name, has_key, code):
    if not has_key:
        code = usagesetup.NO_KEY
    return usagesetup.problem(service, code, name) if code else None


def _claude_day(window, resets, now):
    """Today's share of the weekly window as a list of one limit, empty when it cannot be worked out.
    It counts from the provider's whole percent when there is one, the figure other clients see."""
    used = window.get("percent")
    if used is None:
        used = round(float(window["utilization"]) * 100, 1)
    day = dailylimit.from_weekly(used, resets, now)
    if not day:
        return []
    return [_limit("Daily", day["used"], 100, "percent", day["resets_at"], starts=day["resets_at"] - dailylimit.DAY_S,
                   period=f"daily-{int(day['resets_at'] // 3600)}", pace=False, derived=True, overuse=day["overuse"])]


def _claude(now):
    claudeusage.refresh(now)
    try:
        stored = json.loads(settings.get("limits.claude") or "{}")
    except ValueError:
        stored = {}
    limits, watch, rejected = [], [], False
    for name, window in sorted((stored.get("windows") or {}).items()):
        if not isinstance(window, dict):
            continue
        resets = window.get("resetsAt")
        utilization = window.get("utilization")
        note = ""
        if resets and float(resets) < now:
            utilization, note = 0.0, "reset since the last turn"
        elif window.get("status") == "rejected":
            rejected = True
        if utilization is None:
            continue
        short = name == "five_hour"
        length = 5 * 3600 if short else 7 * 86400
        starts = float(resets) - length if resets and not note else None
        period = f"{name}-{int(float(resets) // 3600)}" if resets and not note else None
        if name == "seven_day":
            limits += _claude_day(window, resets if not note else None, now)
        (watch if short else limits).append(
            _limit(WINDOWS.get(name, name.replace("_", " ")), round(float(utilization) * 100, 1), 100,
                   "percent", resets if not note else None, note, starts=starts, period=period,
                   steps=(0.9,) if short else None, pace=not short))
    on = settings.brain_backend() == "claude"
    return {
        "id": "claude", "name": "Claude Code", "does": "the warm session that answers him",
        "source": "both", "unit": "tokens",
        "source_note": "Plan windows from the Claude CLI, tokens and model mix counted by us. Cost is the API value; the subscription covers it.",
        "cost_kind": "api value", "limits": limits, "watch": watch,
        "status": _status(limits + watch, on, rejected),
        "plan_month": _number("usage.claude.plan_month") or None,
        "checked": stored.get("at"), "provider": None, "error": "",
    }


def _reset_period(reset, now):
    moment = datetime.datetime.fromtimestamp(now)
    if reset == "daily":
        return moment.strftime("%Y-%m-%d")
    if reset == "weekly":
        year, week, _ = moment.isocalendar()
        return f"{year}-W{week:02d}"
    return moment.strftime("%Y-%m")


def _openrouter(wait=False, now=None):
    now = now or time.time()
    entry = provider("openrouter", wait) or {}
    data = entry.get("data")
    limits, balance, out = [], None, False
    if data:
        if data.get("credits") is not None and data.get("credits_used") is not None:
            left = float(data["credits"]) - float(data["credits_used"])
            balance = {"label": "Credit left", "value": round(left, 4), "unit": "usd"}
            out = left <= 0 and not data.get("free_tier")
            at, adds = _number("usage.openrouter.topup_at"), _number("usage.openrouter.topup_adds")
            if adds and left > 0:
                limits.append(_credit_limit(left, min(float(data["credits"]), at + adds), float(data["credits"])))
            elif data["credits"]:
                week = float(data.get("week") or 0)
                limits.append(_limit("Credits used", round(float(data["credits_used"]), 4), float(data["credits"]), "usd",
                                     period=f"credits-{float(data['credits']):.2f}",
                                     rate=week / 7 / 86400 if week > 0 else None))
        if data.get("limit"):
            limits.append(_limit(f"Key limit{', ' + data['limit_reset'] if data.get('limit_reset') else ''}",
                                 round(float(data["limit"]) - float(data.get("limit_remaining") or 0), 4),
                                 float(data["limit"]), "usd", pace=False,
                                 period=f"key-{_reset_period(data.get('limit_reset'), now)}"))
        free = data.get("free_requests")
        if free and free.get("limit"):
            limits.append(_limit("Free model requests today", free.get("used"), free.get("limit"), "requests",
                                 period=_reset_period("daily", now), pace=False))
    return {
        "id": "openrouter", "name": "OpenRouter", "does": "Jev, who reads each line before the brain",
        "source": "both", "unit": "calls",
        "source_note": "Spend and credits from OpenRouter, calls counted by us.",
        "cost_kind": "provider", "limits": limits, "balance": balance,
        "status": _status(limits, bool(_flag("provider.openrouter.api_key")), out),
        "checked": _credits_read(entry, data), "error": entry.get("error", ""),
        "provider": {"today": data.get("today"), "month": data.get("month"), "week": data.get("week"),
                     "total": data.get("total")} if data else None,
        "setup": _openrouter_setup(entry.get("cause"), data or {}),
    }


def _credits_read(entry, data):
    """When the figure shown was read, which is earlier than the rest when only the credits could not be."""
    if (data or {}).get("needs") == usagesetup.UNREACHABLE and data.get("credits_read"):
        return data["credits_read"]
    return entry.get("read")


def _openrouter_setup(cause, data):
    keyed = bool(_flag("provider.openrouter.api_key"))
    if keyed and not cause and data.get("manager_refused"):
        return usagesetup.problem("openrouter.admin", usagesetup.REFUSED, "OpenRouter")
    return _setup("openrouter", "OpenRouter", keyed, cause or data.get("needs"))


def _fireworks(wait=False, now=None):
    entry = provider("fireworks", wait) or {}
    data = entry.get("data")
    limits = []
    if data and data.get("spend_cap"):
        start, end = billing_period(now or time.time())
        limits.append(_limit("Monthly spend cap", round(data["spend_used"] or data["month"]["cost"], 4), data["spend_cap"],
                             "usd", resets=end.timestamp(), starts=start.timestamp(), period=start.strftime("%Y-%m")))
    on = bool(_flag("llm_api_key")) and service_for(settings.get("llm_base_url")) == "fireworks"
    return {
        "id": "fireworks", "name": "Fireworks", "does": "the API brain when Claude Code fails, and the pool",
        "source": "both", "unit": "tokens",
        "source_note": "Spend and tokens from the Fireworks bill, hub calls counted by us.",
        "cost_kind": "provider", "limits": limits, "status": _status(limits, on),
        "checked": entry.get("read"), "error": entry.get("error", ""),
        "provider": {
            "today": round(data["today"]["cost"], 4) if data["today"] else None, "month": round(data["month"]["cost"], 4),
            "today_tokens": data["today"]["tokens"] if data["today"] else None, "month_tokens": data["month"]["tokens"],
            "models": [{"model": k, "cost": round(v, 4)} for k, v in sorted(data["month"]["models"].items(), key=lambda kv: -kv[1])],
        } if data else None,
        "setup": None if not on and _taken("llm", "fireworks") else _setup("fireworks", "Fireworks", on, entry.get("cause")),
    }


def _taken(slot, service):
    """True when the key setting a service would go in belongs to another provider, so no step may say to
    put this one's key there."""
    base = settings.get(f"{slot}_base_url")
    return bool(_flag(f"{slot}_api_key")) or bool(base) and service_for(base) != service


def _rate_limits(service, now):
    try:
        stored = json.loads(settings.get(f"usage.limits.{service}") or "{}")
    except ValueError:
        stored = {}
    headers = stored.get("headers") or {}
    limits = []
    for key, maximum in sorted(headers.items()):
        if not key.startswith("x-ratelimit-limit-"):
            continue
        what = key[len("x-ratelimit-limit-"):]
        remaining = headers.get(f"x-ratelimit-remaining-{what}")
        try:
            maximum, remaining = float(maximum), float(remaining)
        except (TypeError, ValueError):
            continue
        reset = headers.get(f"x-ratelimit-reset-{what}", "")
        window = reset_seconds(reset)
        at = float(stored.get("at") or 0)
        if window is None or at + window <= now:
            continue
        limits.append(_limit(what.replace("-", " ").capitalize(), maximum - remaining, maximum, what,
                             resets=at + window, note="as of the last call",
                             period=datetime.datetime.fromtimestamp(at).strftime("%Y-%m-%d"), pace=False))
    return limits, stored.get("at")


def reset_seconds(text):
    """Seconds in a reset header like 7m59.5s, 2h, 120ms or 30; None when it cannot tell."""
    text = str(text or "").strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        pass
    parts = re.findall(r"([\d.]+)(ms|h|m|s)", text)
    if not parts or "".join(n + u for n, u in parts) != text:
        return None
    scale = {"h": 3600, "m": 60, "s": 1, "ms": 0.001}
    return sum(float(n) * scale[u] for n, u in parts)


def _groq(now):
    limits, at = _rate_limits("groq", now)
    on = any(service_for(b["base_url"]) == "groq" for b in sttbackends.configured())
    return {
        "id": "groq", "name": "Groq", "does": "Whisper for Telegram voice notes", "source": "ours", "unit": "seconds",
        "source_note": "No usage API, counted by us. Cost is our estimate from the Whisper price per hour, and the rate limits are what Groq said on the last call.",
        "cost_kind": "estimate", "limits": limits, "status": _status(limits, on), "checked": at, "provider": None,
        "error": "", "setup": None if not on and _taken("transcription", "groq") else _setup("groq", "Groq", on, ""),
    }


def _gemini():
    """Pictures made with his Gemini key. It is there only once something was, since the key is mostly there for chat."""
    return {
        "id": "gemini", "name": "Gemini", "does": "pictures made with his key", "source": "ours", "unit": "calls",
        "source_note": "Counted by us, at Google's list price for each picture.", "cost_kind": "estimate", "limits": [],
        "status": _status([], bool(_flag("provider.gemini.api_key"))), "checked": None, "provider": None, "error": "", "setup": None,
    }


def month_or_window(month, window, service):
    return bool(month.get(service) or window.get(service))


def _tts_taken():
    return bool(_flag("tts_api_key")) or _flag("tts_provider") not in ("", "none", "cartesia")


def _cartesia(now, wait=False):
    day = renews_day()
    start, end = billing_period(now, day)
    ours = db.usage_totals(start.timestamp()).get("cartesia") or {}
    entry = provider("cartesia", wait) or {}
    data = entry.get("data")
    theirs = data if data and abs(float(data.get("since") or 0) - start.timestamp()) < 1 else None
    used = float(theirs["credits"]) if theirs else float(ours.get("units_ok") or 0)
    try:
        credits = float(_flag("usage.cartesia.monthly_credits") or 0)
    except ValueError:
        credits = 0
    live = bool(theirs and credits)
    typed = None if live else typed_left("cartesia")
    if typed and typed["at"] < start.timestamp():
        typed = None
    left, most, period = None, credits, start.strftime("%Y-%m-%d")
    if typed:
        since = db.usage_totals(typed["at"]).get("cartesia") or {}
        left = max(0.0, typed["value"] - float(since.get("units_ok") or 0))
        most = max(credits, typed["value"]) if credits else 0
        used = max(0.0, most - left)
        period = f"{period}-{int(typed['at'])}"
    elif credits:
        left = max(0.0, credits - used)
    limits, balance = [], None
    if most:
        limits.append(_limit("Plan credits this period" if day else "Plan credits this month", used, most,
                             "characters", resets=end.timestamp(), starts=start.timestamp(), period=period))
    elif typed:
        balance = {"label": "Credit left", "value": round(left, 4), "unit": "characters"}
    voice = _flag("tts_provider") == "cartesia" and bool(_flag("tts_api_key"))
    on = voice
    admin = bool(_flag("usage.cartesia.admin_key"))
    cause = entry.get("cause") if admin else usagesetup.NO_PERMISSION
    figure = None
    if on or left is not None:
        figure = _figure(live, left, "characters", typed["at"] if typed else None, bool(typed), not live)
    out = out_state("cartesia")
    if out and float(out["at"]) < start.timestamp():
        out = None
    renews = f", the plan renews on {end.strftime('%a %d %b')}" if day else ""
    if theirs:
        note = f"Credits from Cartesia's usage API since the plan renewed{renews}."
    else:
        note = ("No admin key for Cartesia's usage API (usage.cartesia.admin_key), so counted by us: one credit per "
                f"character spoken, everywhere his voice is made{renews}.")
    if typed:
        note = f"What is left was set by hand, and every character spoken since is taken off it{renews}."
    elif not credits:
        note += " Set usage.cartesia.monthly_credits to the plan size to see what is left."
    if out:
        note += " The last call was refused for want of credits."
    return {
        "id": "cartesia", "name": "Cartesia", "does": "his voice, at the desk, on the phone and in voice notes",
        "source": "both" if theirs else "ours", "unit": "characters", "source_note": note,
        "cost_kind": "credits", "limits": limits, "balance": balance, "figure": figure,
        "setup": None if not (voice or admin) and _tts_taken() else _setup("cartesia", "Cartesia", voice or admin, cause),
        "status": _status(limits, on, bool(out) or left == 0 and not most),
        "checked": entry.get("read") if theirs else None, "provider": {"credits": theirs["credits"]} if theirs else None,
        "error": entry.get("error", ""), "out": out, "period_start": start.timestamp(),
        "span": "since the plan renewed" if day else "this month",
    }


def _fish(now, wait=False):
    entry = provider("fish", wait) or {}
    data = entry.get("data") or {}
    wallet, own = data.get("wallet"), data.get("key")
    limits, balance = [], None
    week = db.usage_totals(now - 7 * 86400).get("fish") or {}
    spent_week = float(week.get("cost") or 0)
    rate = spent_week / 7 / 86400 if spent_week > 0 else None
    watch = []
    if wallet:
        credit, topped = float(wallet.get("credit") or 0), float(wallet.get("topped_up") or 0)
        balance = {"label": "Credit left", "value": round(credit, 4), "unit": "usd"}
        at, adds = _number("usage.fish.topup_at"), _number("usage.fish.topup_adds")
        if adds and credit > 0:
            limits.append(_credit_limit(credit, min(topped or credit, at + adds), topped))
        elif topped > 0:
            limits.append(_limit("API credit used", round(max(0.0, topped - credit), 4), round(topped, 4), "usd",
                                 period=f"credits-{topped:.2f}", rate=rate))
    start = _number("usage.fish.credit_start")
    if not wallet and start:
        spent = float((db.usage_totals(0).get("fish") or {}).get("cost") or 0) + _number("usage.fish.spent_before")
        left, level = topped_up(start, spent, _number("usage.fish.topup_at"), _number("usage.fish.topup_adds"))
        left = max(0.0, left)
        watch.append(_credit_limit(left, level, left + spent) if _number("usage.fish.topup_adds") else
                     _limit("Credit used", round(start - left, 4), start, "usd", period=f"credits-{start:.2f}", rate=rate))
    if own and own.get("limit"):
        reset = own.get("reset") or "never"
        watch.append(_limit(f"Key spend limit, {reset}" if reset != "never" else "Key spend limit",
                             round(float(own.get("spent") or 0), 4), float(own["limit"]), "usd", rate=rate,
                             period=f"key-{_reset_period(reset, now)}" if reset != "never" else f"key-{own['limit']:.2f}"))
    keyed = bool(fishaudio.key(settings.get, keyring=False))
    on = keyed or bool(week.get("calls"))
    out = out_state("fish")
    code = entry.get("cause") or (usagesetup.NO_PERMISSION if data.get("needs") else
                                  usagesetup.REFUSED if data.get("refused") else "")
    if wallet:
        note = "Credit from Fish Audio's wallet, bytes counted by us at the S3 Pro list price of $15 per million."
    else:
        note = "Bytes counted by us at the S3 Pro list price of $15 per million."
    if out:
        note += " The last call was refused for want of credit."
    return {
        "id": "fish", "name": "Fish Audio", "does": "his voice first, at the desk, on the phone and in voice notes",
        "source": "both" if (wallet or own) else "ours", "unit": "bytes", "source_note": note,
        "cost_kind": "estimate", "limits": limits, "balance": balance, "status": _status(limits, on, bool(out)),
        "watch": watch, "figure": _figure(True, balance["value"]) if wallet else None,
        "setup": _setup("fish", "Fish Audio", keyed, code),
        "checked": entry.get("read"), "provider": {"wallet": wallet, "key": own} if (wallet or own) else None,
        "error": entry.get("error", ""), "out": out, "falls_back": _fish_has_backup(),
    }


def _fish_has_backup():
    """True when a cloud voice besides Fish is set up on the hub, so his voice goes on when Fish is out."""
    from . import voices

    return any(name != "fish" for name in voices.order(settings.get, local=False, keyring=False))


HISTORY_FIELD = {"claude": "cost", "openrouter": "calls", "fireworks": "tokens", "groq": "units", "cartesia": "units",
                 "fish": "units", "gemini": "calls"}
HISTORY_UNIT = {"claude": "usd", "openrouter": "calls", "fireworks": "tokens", "groq": "seconds", "cartesia": "characters",
                "fish": "bytes", "gemini": "calls"}


def report(since=None, now=None, wait=False, days=None):
    """The report GET /v1/usage answers with. days, when named, sets how far history and models reach
    back, today counted, and adds each service's `window` and `shown` over the same days, `total` and
    `chart` (usageview.py)."""
    now = now or time.time()
    reach = min(KEEP_DAYS, max(1, int(days))) if days else None
    midnight = _midnight(now)
    month = midnight.replace(day=1)
    start = midnight - datetime.timedelta(days=(reach or DAYS) - 1)
    session = db.usage_totals(float(since)) if since else {}
    today = db.usage_totals(midnight.timestamp())
    this_month = db.usage_totals(month.timestamp())
    by_day = db.usage_days(start.timestamp())
    by_hour = db.usage_hours(midnight.timestamp())
    models = db.usage_models(start.timestamp() if reach else month.timestamp())
    window = db.usage_totals(start.timestamp()) if reach else {}
    services = [_claude(now), _openrouter(wait, now), _fireworks(wait, now), _groq(now), _cartesia(now, wait),
                _fish(now, wait)]
    if month_or_window(this_month, window, "gemini"):
        services.append(_gemini())
    for service in services:
        sid, unit = service["id"], service["unit"]
        service.setdefault("balance", None)
        service.setdefault("watch", [])
        service.setdefault("setup", None)
        service.setdefault("figure", _figure(True) if service["limits"] or service["balance"] else None)
        service.setdefault("out", None)
        service.setdefault("plan_month", None)
        service["session"] = _span(session.get(sid), unit) if since else None
        service["today"] = _span(today.get(sid), unit)
        period = service.pop("period_start", None)
        span = db.usage_totals(period) if period and period != month.timestamp() else this_month
        service["month"] = _span(span.get(sid), unit)
        service["window"] = _span(window.get(sid), unit) if reach else None
        service["history"] = _history(by_day, sid, HISTORY_FIELD[sid], start, reach or DAYS)
        service["hours"] = _hours(by_hour, sid, midnight.timestamp(), now)
        service["history_unit"] = HISTORY_UNIT[sid]
        rows = [
            {"model": row["model"] or "unknown", "calls": row["calls"], "units": round(float(row["units"] or 0), 1),
             "tokens": int(row["tokens"] or 0), "cost": round(float(row["cost"]), 6) if row["cost"] is not None else None,
             "unpriced": int(row["unpriced"] or 0)}
            for row in models if row["service"] == sid
        ]
        service["models"] = rows[:6]
        service["shown"] = usageview.shown(service, rows, start.timestamp(), now, reach == 1,
                                             (window.get(sid) or {}).get("unpriced_at")) if reach else None
    end = midnight + datetime.timedelta(days=1)
    return {"services": services, "free": FREE, "generated": now, "since": since, "ttl": PROVIDER_TTL, "days": reach,
            "total": usageview.total(services) if reach else None,
            "chart": usageview.chart(services, reach == 1, start.timestamp(), end.timestamp()) if reach else None}


class Live(ValueError):
    """The provider gives this figure itself, so there is nothing to set."""


def set_left(service, value, now=None):
    """Keeps what the owner says is left on a service, from now, and returns its figure. KeyError for a
    service whose figure is never set by hand, Live while the provider gives it, ValueError for
    anything but a number, zero or more."""
    if service not in SETTABLE:
        raise KeyError(service)
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not 0 <= value <= MOST_LEFT:
        raise ValueError("what is left is a number, zero or more")
    found = _cartesia(now or time.time(), wait=True)
    if found["figure"] and found["figure"]["live"]:
        raise Live(f"{found['name']} gives this figure itself, so it cannot be set by hand")
    settings.set_setting(f"usage.left.{service}", json.dumps({"value": float(value), "at": now or time.time()}))
    if value > 0:
        clear_out(service)
    return _cartesia(now or time.time())["figure"]


def clear_left(service):
    if service not in SETTABLE:
        raise KeyError(service)
    settings.set_setting(f"usage.left.{service}", "")
    return _cartesia(time.time())["figure"]


def warm():
    claudeusage.refresh()
    try:
        db.prune_usage(time.time() - KEEP_DAYS * 86400, {"fish": "usage.fish.spent_before"})
    except Exception as error:
        logger.warning("could not prune the usage log: %s", type(error).__name__)
    for name in FETCHERS:
        provider(name)


def _money(value):
    return f"${value:,.2f}" if value >= 0.01 or value == 0 else f"${value:.4f}"


def _amount(value, unit):
    if unit == "seconds":
        return f"{value / 60:,.1f} min" if value >= 120 else f"{value:,.0f} s"
    if value >= 1_000_000:
        return f"{value / 1_000_000:,.1f}M {unit}"
    if value >= 10_000:
        return f"{value / 1000:,.0f}k {unit}"
    return f"{value:,.0f} {unit}"


def headline(service):
    """The month's main figure and one plain sentence on where the service stands."""
    month, provider_numbers = service["month"], service.get("provider") or {}
    if service["id"] in ("openrouter", "fireworks") and provider_numbers.get("month") is not None:
        figure = _money(float(provider_numbers["month"]))
    elif service["cost_kind"] == "api value":
        figure = f"{_money(service['plan_month'])} a month" if service["plan_month"] else "a flat plan"
    else:
        figure = _amount(month["units"], service["unit"])
    shown = service["limits"] + (service.get("watch") or [] if service["id"] == "claude" else [])
    worst = max((limit for limit in shown if not limit.get("renews") and not limit.get("derived")), key=lambda limit: limit.get("fraction") or 0, default=None)
    if service["status"] == "off":
        words = "not set up"
    elif service["status"] == "out":
        words = f"out: {worst['label'].lower()}" if worst else "out of credit"
    elif worst and worst.get("fraction") is not None:
        words = f"{worst['label']} at {worst['fraction'] * 100:.0f}%"
    elif service.get("balance"):
        held = service["balance"]
        words = (f"{_money(held['value'])} credit left" if held["unit"] == "usd"
                 else f"{_amount(held['value'], held['unit'])} left")
    else:
        words = f"{month['calls']} calls this month"
    return figure, words


def left_line(service):
    """What is left and where the figure comes from, and why it cannot be read when it cannot."""
    figure, problem = service.get("figure"), service.get("setup")
    parts = []
    if figure and figure["left"] is not None:
        since = figure["since"]
        basis = ("live from the provider" if figure["live"] else
                 f"estimated since {datetime.datetime.fromtimestamp(since).strftime('%a %d %b %H:%M')}" if since
                 else "estimated")
        amount = _money(figure["left"]) if figure["unit"] == "usd" else _amount(figure["left"], figure["unit"])
        parts.append(f"{amount} left, {basis}.")
    if problem:
        parts.append(problem["message"])
    return " ".join(parts)


def day_line(service):
    """One sentence on today's share of the week, for a service that has one."""
    day = next((limit for limit in service["limits"] if limit.get("derived")), None)
    if not day or service["status"] == "off":
        return ""
    resets = datetime.datetime.fromtimestamp(day["resets_at"], dailylimit.ZONE).strftime("%H:%M")
    over = dailylimit.whole(day["overuse"] * 100)
    if over:
        where = f"overrun by {over}% of a day's share"
    else:
        where = f"{dailylimit.whole(100 - day['used'])}% left"
    return f"Daily limit: {where}, resets at {resets}."


def summary():
    lines = []
    for service in report()["services"]:
        figure, words = headline(service)
        span = "" if service["cost_kind"] == "api value" else f" {service.get('span') or 'this month'}"
        lines.append(" ".join(part for part in (
            f"{service['name']} ({service['does']}): {figure}{span}, {words}.",
            day_line(service), left_line(service), service["source_note"]) if part))
    return "\n".join(lines)
