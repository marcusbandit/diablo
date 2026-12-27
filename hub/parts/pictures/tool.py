"""The brain's two tools: a picture is made at once, a video after his yes to its price."""

import logging

import httpx

from ... import devices, session
from ...config import get_config
from . import catalog, making, safety
from .catalog import PICTURE, VIDEO, money

logger = logging.getLogger(__name__)
WAIT_S = 400

RULES = "Never anything sexual, and never a real person doing or wearing what they did not. "
TOOLS = [
    {
        "name": "picture_make",
        "description": "Make a picture from words, or change one: with artifact, the id of a picture among his artifacts, the result is its next "
                       "version and the old one stays. It costs a few cents out of his daily limit. " + RULES +
                       "The picture goes with your reply by itself, so answer in one short line.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "what it shows, or for a change only what changes, in full sentences"},
                "title": {"type": "string", "description": "a few words he would look for it by; for a change only when it needs a new one"},
                "artifact": {"type": "string", "description": "the picture to change"},
                "from": {"type": "array", "items": {"type": "string"}, "description": "pictures to work from: artifact ids, or ids of photos he attached"},
                "shape": {"type": "string", "enum": list(catalog.SHAPES[PICTURE])},
            },
            "required": ["prompt"],
        },
    },
    {
        "name": "video_make",
        "description": "Make a short video with sound. He sees the price on a card and says yes first. It takes minutes and comes to him by itself. " + RULES.strip(),
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "what happens in it, start to end, in full sentences"},
                "title": {"type": "string", "description": "a few words he would look for it by"},
                "seconds": {"type": "integer", "description": f"its length, {catalog.USUAL_SECONDS} when left out, 15 at most"},
                "shape": {"type": "string", "enum": list(catalog.SHAPES[VIDEO])},
                "picture": {"type": "string", "description": "the picture it starts from: an artifact id"},
                "artifact": {"type": "string", "description": "a video among his artifacts this is the next version of"},
            },
            "required": ["prompt"],
        },
    },
]


def make(arguments, conv, turn, persona):
    """A call as the brain sees it: a refusal is an answer, never an error."""
    try:
        return making.make_picture(arguments if isinstance(arguments, dict) else {}, conv or "main", turn or None, persona)
    except making.Problem as problem:
        text = str(problem)
        return text if text in (safety.NO_SEXUAL, safety.CHANGED) or text.startswith("not made") else f"not made: {text}"


def picture(arguments, ctx, post=None):
    """Made in the hub, also for a session, so the apps hear of it and two calls at once share one daily limit."""
    if ctx.brain != "session":
        return make(arguments, ctx.conv, ctx.turn, ctx.persona)
    post = post or httpx.post
    body = {"arguments": arguments, "conv": ctx.conv, "turn": session.told("DIABLO_TURN"), "persona": ctx.persona or ""}
    try:
        response = post(f"{devices.public_url()}/v1/pictures/make", headers={"X-Diablo-Token": str(get_config().get("hub_token") or "")}, json=body, timeout=WAIT_S)
    except (httpx.ConnectError, httpx.ConnectTimeout):
        return "not made: the hub cannot be reached"
    except httpx.HTTPError as error:
        return f"the hub did not say how it went ({type(error).__name__}). It may be made and paid all the same, so look with artifact_find before you try again."
    if response.status_code != 200:
        return f"not made: the hub answered {response.status_code}"
    return str((response.json() or {}).get("text") or "")


def video_card(arguments):
    """What he says yes to: everything that is sent, how long, by whom, and the price."""
    asked, model, expected = making.video_wanted(arguments)
    # Four lines at most, since the gate may have two more to say (hub/outside.py).
    fields = [{"label": "Price", "value": money(expected)},
              {"label": "Video", "value": f"{asked['seconds']} seconds, {asked['shape']}, {model.name} on {catalog.PROVIDERS[model.provider]}"}]
    if asked["first"]:
        fields.append({"label": "Starts from", "value": asked["starts"]})
    if asked["artifact"]:
        fields.append({"label": "New version of", "value": f"{asked['was'][:80]}, version {asked['base']}"})
    return {"header": "Video", "question": f"Make this video for {money(expected)}?", "yes": "Yes, make the video", "no": "No, don't make the video",
            "fields": fields, "body": asked["prompt"]}


def video(arguments, ctx):
    return making.start_video(arguments, ctx.conv, ctx.turn, ctx.persona, ctx.guard)
