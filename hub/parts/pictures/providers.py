"""How each provider is asked for a picture or a video. One class for each, with picture(), and start() and check() where
it makes videos; everything else in this part knows only these.

Refused says that nothing was made and nothing is owed. Unsure says that it may have been: the call went out and no
good answer came back, so the money counts until the provider says otherwise and nothing asks again by itself.
"""

import base64
import re
from urllib.parse import urlsplit

import httpx

from ... import llm, settings
from . import catalog

PICTURE_S, SHORT_S = 180, 60
VIDEO_MOST = 30 * 1024 * 1024
REMOTE = re.compile(r"[\w.:-]{1,200}")


class Refused(Exception):
    pass


class Unsure(Exception):
    pass


def client(timeout):
    """Every call goes out through this one, so a test can answer in the provider's place. A redirect is never followed:
    the key would go along."""
    return httpx.Client(timeout=httpx.Timeout(timeout, connect=15), follow_redirects=False)


def _said(response):
    """What the provider says went wrong, as one short line."""
    try:
        body = response.json()
        error = body.get("error") if isinstance(body, dict) else None
        text = error.get("message") if isinstance(error, dict) else error
    except ValueError:
        text = ""
    return " ".join(str(text or f"error {response.status_code}").split())[:200]


def _json(send):
    """The answer to one call that costs money."""
    try:
        response = send()
    except (httpx.ConnectError, httpx.ConnectTimeout):
        raise Refused("it could not be reached") from None
    except httpx.HTTPError as error:
        raise Unsure(f"it did not answer ({type(error).__name__})") from None
    if 400 <= response.status_code < 500:
        raise Refused(_said(response))
    if response.status_code >= 300:
        raise Unsure(_said(response))
    try:
        found = response.json()
    except ValueError:
        found = None
    if not isinstance(found, dict):
        raise Unsure("its answer could not be read")
    return found


def _decoded(text):
    try:
        return base64.b64decode(str(text or ""), validate=True)
    except ValueError:
        return b""


def _data_url(picture):
    data, kind = picture
    return f"data:{kind};base64,{base64.b64encode(data).decode()}"


def _cost(found):
    cost = (found.get("usage") or {}).get("cost") if isinstance(found.get("usage"), dict) else None
    return float(cost) if isinstance(cost, (int, float)) and not isinstance(cost, bool) and cost >= 0 else None


class OpenRouter:
    def __init__(self):
        self.base = str(settings.get(llm.provider_key("openrouter", "base_url")) or "").rstrip("/")
        self.headers = {"Authorization": f"Bearer {settings.get(llm.provider_key('openrouter', 'api_key'))}"}

    def picture(self, model, prompt, shape, given=()):
        """(the picture's bytes, what it cost or None)."""
        body = {"model": model.model, "prompt": prompt, "n": 1, "resolution": catalog.RESOLUTION[catalog.PICTURE],
                "aspect_ratio": catalog.SHAPES[catalog.PICTURE][shape]}
        if given:
            body["input_references"] = [{"type": "image_url", "image_url": {"url": _data_url(each)}} for each in given]
        with client(PICTURE_S) as http:
            found = _json(lambda: http.post(f"{self.base}/images", headers=self.headers, json=body))
        rows = found.get("data")
        data = _decoded(rows[0].get("b64_json")) if isinstance(rows, list) and rows and isinstance(rows[0], dict) else b""
        if not data:
            raise Unsure("it sent no picture")
        return data, _cost(found)

    def start(self, model, prompt, shape, seconds, first=None):
        """Starts a video and returns where to ask for it later."""
        body = {"model": model.model, "prompt": prompt, "duration": seconds, "resolution": catalog.RESOLUTION[catalog.VIDEO],
                "aspect_ratio": catalog.SHAPES[catalog.VIDEO][shape], "generate_audio": True}
        if first:
            body["frame_images"] = [{"type": "image_url", "image_url": {"url": _data_url(first)}, "frame_type": "first_frame"}]
        with client(SHORT_S) as http:
            found = _json(lambda: http.post(f"{self.base}/videos", headers=self.headers, json=body))
        where = found.get("polling_url")
        if self.own(where):
            return where
        if REMOTE.fullmatch(str(found.get("id") or "")):
            return f"{self.base}/videos/{found['id']}"
        raise Unsure("it did not say where the video will be")

    def own(self, url):
        """Whether an address the provider sent is one of its own for videos, so the key may go there."""
        try:
            parts, home = urlsplit(str(url or "")), urlsplit(self.base)
            port = parts.port
        except ValueError:
            return False
        host = parts.hostname or ""
        return (parts.scheme == home.scheme and port == home.port and not parts.username and (host == home.hostname or host.endswith(f".{home.hostname}"))
                and parts.path.startswith(f"{home.path}/videos/") and ".." not in parts.path)

    def check(self, where):
        """(running, done or failed, the video's bytes, what it cost or None, what went wrong). An httpx error or Unsure means ask again later."""
        if not self.own(where):
            return "failed", b"", None, "its address is not the provider's"
        with client(SHORT_S) as http:
            response = http.get(where, headers=self.headers)
            if response.status_code == 404:
                return "failed", b"", None, "the provider no longer knows it"
            response.raise_for_status()
            try:
                found = response.json()
            except ValueError:
                found = {}
            state = found.get("status") if isinstance(found, dict) else None
            if state in ("failed", "cancelled", "expired"):
                return "failed", b"", _cost(found), " ".join(str(found.get("error") or state).split())[:200]
            if state != "completed":
                return "running", b"", None, ""
            links = found.get("unsigned_urls")
            link = links[0] if isinstance(links, list) and links else ""
            if not self.own(link):
                return "failed", b"", _cost(found), "it sent no video"
            data = bytearray()
            with http.stream("GET", link, headers=self.headers) as video:
                if video.status_code == 410:
                    return "failed", b"", _cost(found), "the provider has deleted it"
                video.raise_for_status()
                if video.status_code != 200:
                    raise Unsure(f"the video answered {video.status_code}")
                for piece in video.iter_bytes():
                    data += piece
                    if len(data) > VIDEO_MOST:
                        return "failed", b"", _cost(found), "the video is too big to keep"
            return "done", bytes(data), _cost(found), ""


class Gemini:
    """Pictures only. Its videos come in the answer to one long call, which a restart of the hub would lose after he paid."""

    def __init__(self):
        home = urlsplit(str(settings.get(llm.provider_key("gemini", "base_url")) or ""))
        self.url = f"{home.scheme}://{home.netloc}/v1beta/interactions"
        self.headers = {"x-goog-api-key": str(settings.get(llm.provider_key("gemini", "api_key"))), "Api-Revision": "2026-05-20"}

    def picture(self, model, prompt, shape, given=()):
        asked = [{"type": "image", "mime_type": kind, "data": base64.b64encode(data).decode()} for data, kind in given]
        body = {"model": model.model, "input": [*asked, {"type": "text", "text": prompt}],
                "response_format": {"type": "image", "mime_type": "image/jpeg", "aspect_ratio": catalog.SHAPES[catalog.PICTURE][shape],
                                    "image_size": catalog.RESOLUTION[catalog.PICTURE]}}
        with client(PICTURE_S) as http:
            found = _json(lambda: http.post(self.url, headers=self.headers, json=body))
        steps = found.get("steps") if isinstance(found.get("steps"), list) else []
        for step in steps:
            for item in (step.get("content") or []) if isinstance(step, dict) and step.get("type") == "model_output" else []:
                data = _decoded(item.get("data")) if isinstance(item, dict) and item.get("type") == "image" else b""
                if data:
                    return data, model.cost(given=len(given))
        raise Unsure("it sent no picture")


ADAPTERS = {"openrouter": OpenRouter, "gemini": Gemini}


def of(model):
    return ADAPTERS[model.provider]()
