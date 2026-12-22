import logging
import socket
import threading
from urllib.parse import quote

import httpx

from . import tls

log = logging.getLogger("diablo.hub")


def _headers(cfg):
    return {"X-Diablo-Token": cfg.get("hub_token", "")}


def post_message(cfg, source, role, text, meta=None):
    try:
        response = httpx.post(
            f"{cfg['hub_url'].rstrip('/')}/v1/messages",
            headers=_headers(cfg),
            json={"source": source, "role": role, "text": text, "meta": meta or {}},
            timeout=10,
            verify=tls.context(),
        )
        response.raise_for_status()
        return True
    except (httpx.HTTPError, ValueError) as error:
        log.warning("hub post failed: %s", error)
        return False


def report_ears(cfg, state, detail="", **more):
    """Tells the hub the ears' state, and what else is given: `lock`, the screen here, with the `stamp` the hub
    answered before it was read, and `can`, what this desk can do. What the hub answered, which says whether guests
    are over, or None when it did not take the report."""
    try:
        response = httpx.post(
            f"{cfg['hub_url'].rstrip('/')}/v1/ears/report",
            headers=_headers(cfg),
            json={"state": state, "detail": detail, "host": socket.gethostname(), **more},
            timeout=5,
            verify=tls.context(),
        )
        response.raise_for_status()
        found = response.json()
        return found if isinstance(found, dict) else {}
    except (httpx.HTTPError, ValueError) as error:
        log.debug("ears report failed: %s", error)
        return None


def get_context(cfg, limit=20):
    base = cfg["hub_url"].rstrip("/")
    try:
        messages = httpx.get(
            f"{base}/v1/messages", headers=_headers(cfg), params={"limit": limit}, timeout=10, verify=tls.context()
        )
        messages.raise_for_status()
        facts = httpx.get(
            f"{base}/v1/facts", headers=_headers(cfg), params={"limit": 10}, timeout=10, verify=tls.context()
        )
        facts.raise_for_status()
        return {
            "messages": messages.json().get("messages", []),
            "facts": facts.json().get("facts", []),
        }
    except (httpx.HTTPError, ValueError) as error:
        log.warning("hub context failed: %s", error)
        return {"messages": [], "facts": []}


def get_settings(cfg):
    try:
        response = httpx.get(
            f"{cfg['hub_url'].rstrip('/')}/v1/settings", headers=_headers(cfg), timeout=10, verify=tls.context()
        )
        response.raise_for_status()
        return response.json().get("settings", {})
    except (httpx.HTTPError, ValueError) as error:
        log.warning("hub settings failed: %s", error)
        return {}


def add_fact(cfg, text, tags=None):
    try:
        response = httpx.post(
            f"{cfg['hub_url'].rstrip('/')}/v1/facts",
            headers=_headers(cfg),
            json={"text": text, "tags": tags or []},
            timeout=10,
            verify=tls.context(),
        )
        response.raise_for_status()
        return True
    except (httpx.HTTPError, ValueError) as error:
        log.warning("hub fact failed: %s", error)
        return False


def set_setting(cfg, key, value):
    try:
        response = httpx.put(
            f"{cfg['hub_url'].rstrip('/')}/v1/settings/{key}",
            headers=_headers(cfg),
            json={"value": str(value)},
            timeout=10,
            verify=tls.context(),
        )
        response.raise_for_status()
        return True
    except (httpx.HTTPError, ValueError) as error:
        log.warning("hub set failed: %s", error)
        return False


def report_timing(cfg, body):
    """Hands a spoken turn's timeline to the hub (POST /v1/voice/timing), on a thread so the next
    turn never waits on it."""
    if not body:
        return

    def send():
        try:
            httpx.post(f"{cfg['hub_url'].rstrip('/')}/v1/voice/timing", headers=_headers(cfg), json=body, timeout=5, verify=tls.context())
        except (httpx.HTTPError, KeyError, ValueError) as error:
            log.debug("timing report failed: %s", error)

    threading.Thread(target=send, name="timing-report", daemon=True).start()


def report_cut(cfg, client_id, heard, cut_in=""):
    """Tells the hub Marcus cut a spoken reply off (POST /v1/voice/cut): the lines he heard to the
    end and the one he stopped, so the next turn knows he never heard the rest. On a thread."""
    if not client_id:
        return
    body = {"client_id": client_id, "heard": list(heard or []), "cut_in": cut_in or ""}

    def send():
        try:
            httpx.post(f"{cfg['hub_url'].rstrip('/')}/v1/voice/cut", headers=_headers(cfg), json=body, timeout=5, verify=tls.context())
        except (httpx.HTTPError, KeyError, ValueError) as error:
            log.warning("could not tell the hub the reply was cut off: %s", error)

    threading.Thread(target=send, name="cut-report", daemon=True).start()


def report_sent(cfg, client_id, lines):
    """Tells the hub what the voice was really sent for a reply, with the engine and model that said it
    (POST /v1/voice/sent), so the apps can show it. On a thread."""
    if not client_id or not lines:
        return
    body = {"client_id": client_id, "lines": list(lines)}

    def send():
        try:
            httpx.post(f"{cfg['hub_url'].rstrip('/')}/v1/voice/sent", headers=_headers(cfg), json=body, timeout=5, verify=tls.context())
        except (httpx.HTTPError, KeyError, ValueError) as error:
            log.warning("could not tell the hub what the voice was sent: %s", error)

    threading.Thread(target=send, name="sent-report", daemon=True).start()


def report_place(cfg, said, over, client_id="", message="", state=""):
    """Tells the hub how far into a reply the voice got (POST /v1/voice/place), so the chat can mark the
    place, or take the mark away once the whole reply was said, and with state how much of it was played
    (all, part, short, cut or none), so the chat says spoken only of what was. On a thread."""
    if not (said or state) or not (client_id or message):
        return
    body = {"client_id": client_id or "", "message": message or "", "said": list(said or []), "over": bool(over),
            "state": state or ""}

    def send():
        try:
            httpx.post(f"{cfg['hub_url'].rstrip('/')}/v1/voice/place", headers=_headers(cfg), json=body, timeout=5, verify=tls.context())
        except (httpx.HTTPError, KeyError, ValueError) as error:
            log.warning("could not tell the hub how far the voice got: %s", error)

    threading.Thread(target=send, name="place-report", daemon=True).start()


def practice_peek(cfg, item_id, text, heard=()):
    """Hands the hub an answer it needs a model for while the ears still listen (POST /v1/coach/peek), on
    a thread, so the judging is under way when he has finished."""
    def send():
        try:
            httpx.post(f"{cfg['hub_url'].rstrip('/')}/v1/coach/peek", headers=_headers(cfg),
                       json={"item": item_id, "text": text, "heard": list(heard)}, timeout=5, verify=tls.context())
        except (httpx.HTTPError, KeyError, ValueError) as error:
            log.info("the hub could not start on the answer: %s", error)

    threading.Thread(target=send, name="practice-peek", daemon=True).start()


def practice_ahead(cfg, item_id):
    """What practice says when this question is simply answered right, once the hub's tutor has written it (GET
    /v1/coach/ahead), or [] when there is none."""
    try:
        response = httpx.get(f"{cfg['hub_url'].rstrip('/')}/v1/coach/ahead", headers=_headers(cfg), params={"item": item_id}, timeout=12, verify=tls.context())
        response.raise_for_status()
        return [str(line) for line in response.json().get("ahead") or [] if line]
    except (httpx.HTTPError, KeyError, ValueError, AttributeError) as error:
        log.info("no words ahead from the hub: %s", error)
        return []


def practice_voice(cfg, text, wav):
    """Hands the hub the recording of a line he just said in practice (POST /v1/coach/voice), so it can look at how he
    said it. On a thread: the lesson never waits for this, and a recording that does not get there is let go."""
    def send():
        try:
            httpx.post(f"{cfg['hub_url'].rstrip('/')}/v1/coach/voice", headers={**_headers(cfg), "X-Text": quote(text), "Content-Type": "audio/wav"},
                       content=wav, timeout=10, verify=tls.context())
        except (httpx.HTTPError, KeyError) as error:
            log.info("the hub did not get how he said it: %s", error)

    threading.Thread(target=send, name="practice-voice", daemon=True).start()


def practice_model(cfg, key):
    """The line he is to say again as it should sound (GET /v1/coach/model/{key}), a wav, or None."""
    try:
        response = httpx.get(f"{cfg['hub_url'].rstrip('/')}/v1/coach/model/{quote(key)}", headers=_headers(cfg), timeout=5, verify=tls.context())
        return response.content if response.status_code == 200 and response.content[:4] == b"RIFF" else None
    except (httpx.HTTPError, KeyError) as error:
        log.info("no recording of the line from the hub: %s", error)
        return None


def practice_stop(cfg):
    """Ends practice on the hub when he sends the assistant away (POST /v1/coach/stop), on a thread."""
    def send():
        try:
            httpx.post(f"{cfg['hub_url'].rstrip('/')}/v1/coach/stop", headers=_headers(cfg), timeout=10, verify=tls.context())
        except (httpx.HTTPError, KeyError) as error:
            log.info("the hub did not hear that practice is over: %s", error)

    threading.Thread(target=send, name="practice-stop", daemon=True).start()


def practice_silence(cfg, item_id, spoke=False):
    """Tells the hub a practice question got no answer (POST /v1/coach/silence), or with spoke that he
    said something no words came out of; gives what practice says to that."""
    response = httpx.post(f"{cfg['hub_url'].rstrip('/')}/v1/coach/silence", headers=_headers(cfg), json={"item": item_id, "spoke": spoke},
                          timeout=8, verify=tls.context())
    response.raise_for_status()
    return response.json()


def report_usage(cfg, service, model, unit, units, origin, ok=True, failure="", tokens_in=0, tokens_out=0,
                 cost=None):
    """Tells the hub about one paid call made here, on a thread so speech never waits on it. failure
    "credits" says the provider refused it for want of credits, so the hub can tell Marcus. cost is what
    the provider said the call cost, in USD."""
    body = {"service": service, "model": model, "unit": unit, "units": units, "origin": origin, "ok": ok}
    if failure:
        body["failure"] = failure
    if tokens_in or tokens_out:
        body["tokens_in"], body["tokens_out"] = int(tokens_in or 0), int(tokens_out or 0)
    if cost is not None:
        body["cost"] = cost

    def send():
        try:
            httpx.post(f"{cfg['hub_url'].rstrip('/')}/v1/usage", headers=_headers(cfg), json=body, timeout=5, verify=tls.context())
        except (httpx.HTTPError, KeyError, ValueError) as error:
            log.debug("usage report failed: %s", error)

    threading.Thread(target=send, name="usage-report", daemon=True).start()


_words = {"client": None}


def live_words(cfg, client_id, text="", seq=0, persona="diablo", section="diablo", over=False, noise=False, outcome=""):
    """Sends the words he has said so far, or with over says no request comes of them: the hub keeps them, or with
    noise takes them down (voice/livewords.py). False when
    the hub takes no more of them; raises when it could not be reached. The connection is kept, since
    these go out several times a second while he speaks."""
    if _words["client"] is None:
        _words["client"] = httpx.Client(timeout=3)
    body = {"id": client_id, "text": text, "seq": seq, "persona": persona, "section": section, "over": over, "noise": noise}
    if outcome:
        body["outcome"] = str(outcome)[:400]
    response = _words["client"].post(
        f"{cfg['hub_url'].rstrip('/')}/v1/ears/words", headers=_headers(cfg),
        json=body)
    if 400 <= response.status_code < 500:
        return False
    response.raise_for_status()
    return bool(response.json().get("taken"))
