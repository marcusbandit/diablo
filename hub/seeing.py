"""One question about one picture or a few, for the hub's own jobs such as a plate or a nutrition label.

Who looks is a setting of the caller: claude is the CLI on the subscription, api any provider that speaks the OpenAI
API and takes pictures. Left empty it follows the brain he runs (brain.backend)."""

import asyncio
import base64
import concurrent.futures

from . import images, llm, settings

CLAUDE, API = "claude", "api"


class NoSight(RuntimeError):
    """Nobody could look at the picture just now."""


def _data(data):
    return base64.b64encode(data).decode()


def _claude(system, question, shots, model, effort, timeout):
    from . import threads

    quick = threads.Quick(system, model=model or None, effort=effort or None)
    content = [{"type": "image", "source": {"type": "base64", "media_type": kind, "data": _data(data)}} for data, kind in shots]
    content.append({"type": "text", "text": question})

    async def ask():
        try:
            return await asyncio.wait_for(quick.ask(content), timeout)
        finally:
            await asyncio.sleep(0.2)

    with concurrent.futures.ThreadPoolExecutor(1) as pool:
        return pool.submit(asyncio.run, ask()).result()


def _api(system, question, shots, model, effort, timeout):
    base, key, own = llm.chosen()
    content = [{"type": "image_url", "image_url": {"url": f"data:{kind};base64,{_data(data)}"}} for data, kind in shots]
    message = llm.chat(
        [{"role": "system", "content": system},
         {"role": "user", "content": [*content, {"type": "text", "text": question}]}],
        temperature=0, brain=(base, key, own), effort=effort, timeout=timeout)
    return str(message.get("content") or "")


READERS = {CLAUDE: _claude, API: _api}


def reader(name=""):
    name = str(name or "").strip().lower()
    return name if name in READERS else (API if settings.brain_backend() == API else CLAUDE)


def ask(system, question, data, model="", effort="", timeout=90, by=CLAUDE):
    """What the model says about the picture, or the pictures in a list, as text. The model is only for claude; api
    uses the one picked for the brain."""
    shots = [(one, images.media_type(one)) for one in ([data] if isinstance(data, (bytes, bytearray)) else data)]
    if not shots or not all(kind for _, kind in shots):
        raise NoSight("that is not a picture")
    try:
        return READERS[by](system, question, shots, model, effort, timeout)
    except Exception as error:
        raise NoSight(str(error)[:200] or type(error).__name__) from error
