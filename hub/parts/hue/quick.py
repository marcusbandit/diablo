"""The plain light orders: read by Jev, done on the bridge and read back, with no brain in it (hub/quick.py)."""

import asyncio
import logging
import time

from ... import route
from . import hue
from ...quick import Done, Quick

logger = logging.getLogger(__name__)

FAILURES = ("refused", "did not answer", "no hue", "unknown light", "must be")
SLOTS = {**{name: slot for slot, name in hue.NAMES.items()}, "all": "all"}
STEPS = {"small": 15, "normal": 25, "large": 40}
DIM_FROM_OFF = {"small": 35, "normal": 25, "large": 15}
_lamps_cache = [0.0, None]
ACTIONS = {
    "lights_on": "switch lights on",
    "lights_off": "switch lights off",
    "dim": "make lights darker or dimmer, or less bright",
    "brighten": "make lights brighter",
    "color": "give lights a named color",
    "warmer": "make the light warmer, more yellow or orange white",
    "cooler": "make the light cooler, colder, bluer white",
    "again": "do the last light change once more",
    "undo": "put the lights back how they were before the last change",
}
TARGETS = {
    "all": "all the lights, or the room as a whole",
    **{name: ", ".join(f"the {word}" for word in (name, *hue.ALIASES.get(slot, ()))) for slot, name in hue.NAMES.items()},
    "last": "it, that, the one just used: the lamp in the most recent event",
}
AMOUNTS = {
    "small": "a bit, a little, slightly",
    "normal": "no amount given",
    "large": "a lot, much, way more, a ton",
}
COLORS = {name: name for name in ("red", "orange", "yellow", "green", "cyan", "blue", "purple", "pink", "magenta", "white")}
COLORS["none"] = "no color named"
NEEDS_RECENT = ("again", "undo")


def lamps_now(max_age=3.0):
    """Lamp states, cached for a few seconds so one message reads the bridge once."""
    if _lamps_cache[1] is not None and time.time() - _lamps_cache[0] <= max_age:
        return _lamps_cache[1]
    try:
        lamps = hue.lamp_states()
    except Exception:
        lamps = []
    _lamps_cache[:] = [time.time(), lamps]
    return lamps


def room_line(lamps):
    if not lamps:
        return ""
    parts = []
    for lamp in lamps:
        if lamp.get("on"):
            pct = round((lamp.get("bri") or 0) * 100 / 254)
            parts.append(f"{lamp['name']} on {pct}%")
        else:
            parts.append(f"{lamp['name']} off")
    return "Room now: " + ", ".join(parts) + "."


def room(read):
    """The lamps in a line. read asks the bridge; without it only what was read in the last two minutes counts."""
    if read:
        return room_line(lamps_now())
    fresh = _lamps_cache[1] is not None and time.time() - _lamps_cache[0] <= 120
    return room_line(_lamps_cache[1]) if fresh else ""


def slot(arguments):
    """The lamp a hue_light call touched, for "it" in the next line."""
    wanted = str((arguments or {}).get("target") or "all").lower().strip()
    return "all" if wanted in ("all", "everything", "the room") else hue.TARGETS.get(wanted, "all")


def step(arguments):
    """What a hue_light call does, for its step on his screen."""
    if not isinstance(arguments, dict):
        return ""
    parts = [str(arguments.get("action") or "on"), str(arguments.get("target") or "all")]
    if arguments.get("brightness") not in (None, ""):
        parts.append(f"{arguments['brightness']}%")
    for key in ("color", "temperature"):
        if arguments.get(key):
            parts.append(str(arguments[key]))
    return " ".join(parts)


def shown(arguments, result=""):
    """The lamps as a card in the chat after a hue_light call."""
    if "refused" in result or "did not answer" in result:
        return None
    lamps = hue.lamp_states()
    return {"kind": "lights", "lamps": lamps} if lamps else None


def _pct(lamp):
    return max(1, min(100, round((lamp.get("bri") or 0) * 100 / 254)))


def _name(slot):
    return "all lights" if slot == "all" else "the " + hue.NAMES.get(slot, slot)


def light_plan(action, slot, lamps, before_event=None):
    """The bridge calls for one direct light action: ([(target, word, options)], what was done), or None."""
    kind = action["action"]
    chosen = [lamp for lamp in lamps if slot == "all" or lamp["id"] == slot]
    if kind in ("lights_on", "lights_off"):
        word = kind.split("_")[1]
        return [(slot, word, {})], f"turned {_name(slot)} {word}"
    if kind in ("dim", "brighten"):
        if not chosen:
            return None
        step = STEPS.get(action.get("amount"), 25) * (-1 if kind == "dim" else 1)
        if kind == "dim":
            lit = [lamp for lamp in chosen if lamp.get("on")]
            if not lit:
                level = DIM_FROM_OFF.get(action.get("amount"), 25)
                return [(lamp["id"], "on", {"brightness": level}) for lamp in chosen], \
                    f"turned {_name(slot)} on dimmed to {level}%"
            chosen = lit
        calls, levels = [], []
        for lamp in chosen:
            start = _pct(lamp) if lamp.get("on") else 0
            level = max(1, min(100, start + step))
            calls.append((lamp["id"], "on", {"brightness": level}))
            levels.append(f"the {lamp['name']} to {level}%")
        return calls, ("dimmed " if kind == "dim" else "brightened ") + ", ".join(levels)
    if kind == "color":
        return [(slot, "on", {"color": action["color"]})], f"made {_name(slot)} {action['color']}"
    if kind in ("warmer", "cooler"):
        big = action.get("amount") == "large"
        kelvin = (2200 if big else 2600) if kind == "warmer" else (6500 if big else 5000)
        return [(slot, "on", {"temperature": kelvin})], f"made {_name(slot)} {kind} ({kelvin} K)"
    if kind == "undo":
        saved = (before_event or {}).get("before") or []
        if not saved:
            return None
        calls = []
        for lamp in saved:
            if lamp.get("on"):
                color = lamp.get("color")
                calls.append((lamp["id"], "on", {"brightness": _pct(lamp),
                                                 "color": None if color in (None, "#f2f1ee") else color}))
            else:
                calls.append((lamp["id"], "off", {}))
        return calls, "put the lights back as they were"
    return None


def run_calls(calls):
    return ", ".join(hue.hue_light(word, target, verify=False, **options) for target, word, options in calls)


def apply_light(action, slot, lamps, before_event=None):
    """Run one direct light action. Returns (result text, what was done) or None for unknown."""
    plan = light_plan(action, slot, lamps, before_event)
    if plan is None:
        return None
    calls, did = plan
    return run_calls(calls), did


COLOR_SLACK = 0.06
BRIGHTNESS_SLACK = 3


def _in_gamut(xy, gamut):
    """The closest point to xy inside the lamp's colour triangle: where the bridge puts a colour it cannot make."""
    try:
        corners = [tuple(map(float, corner)) for corner in gamut][:3]
    except (TypeError, ValueError):
        return xy
    if len(corners) != 3:
        return xy
    (ax, ay), (bx, by), (cx, cy) = corners
    px, py = xy

    def side(x1, y1, x2, y2):
        return (px - x2) * (y1 - y2) - (x1 - x2) * (py - y2)

    signs = (side(ax, ay, bx, by), side(bx, by, cx, cy), side(cx, cy, ax, ay))
    if all(value >= 0 for value in signs) or all(value <= 0 for value in signs):
        return xy

    def nearest(x1, y1, x2, y2):
        dx, dy = x2 - x1, y2 - y1
        length = dx * dx + dy * dy
        t = 0.0 if length == 0 else max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / length))
        return (x1 + t * dx, y1 + t * dy)

    points = [nearest(ax, ay, bx, by), nearest(bx, by, cx, cy), nearest(cx, cy, ax, ay)]
    return min(points, key=lambda point: (point[0] - px) ** 2 + (point[1] - py) ** 2)


def light_problems(calls, after):
    """What the bridge reports that does not match the calls, one plain phrase per lamp, and the slots to retry."""
    if not after:
        logger.warning("the bridge gave no read-back, the light change stays unchecked")
        return [], []
    by_slot = {lamp["id"]: lamp for lamp in after}
    problems, retry = [], []
    for target, word, options in calls:
        slots = list(by_slot) if target == "all" else [target]
        for slot in slots:
            lamp = by_slot.get(slot)
            name = "the " + hue.NAMES.get(slot, slot)
            if lamp is None:
                problems.append(f"{name} did not report back")
                retry.append((slot, word, options))
                continue
            if not lamp.get("reachable", True):
                problems.append(f"{name} is not reachable")
                retry.append((slot, word, options))
                continue
            want_on = word == "on" or any(options.get(k) is not None for k in ("brightness", "color", "temperature"))
            wrong = None
            if bool(lamp.get("on")) != want_on:
                wrong = f"{name} did not turn {'on' if want_on else 'off'}"
            elif options.get("brightness") is not None and abs(_pct(lamp) - round(float(options["brightness"]))) > BRIGHTNESS_SLACK:
                wrong = f"{name} is at {_pct(lamp)}%, not {round(float(options['brightness']))}%"
            elif options.get("color") and (lamp.get("caps") or {}).get("color") and lamp.get("xy"):
                wanted = hue._resolve_color(options["color"])
                if wanted is not None:
                    wanted = _in_gamut(wanted, lamp.get("gamut"))
                    x, y = lamp["xy"][:2]
                    if ((x - wanted[0]) ** 2 + (y - wanted[1]) ** 2) ** 0.5 > COLOR_SLACK:
                        wrong = f"{name} did not take the colour"
            elif options.get("temperature") is not None and (lamp.get("caps") or {}).get("ct") and lamp.get("ct"):
                low, high = lamp["caps"]["ct"]
                wanted = max(low, min(high, int(options["temperature"])))
                if abs(lamp["ct"] - wanted) > max(150, wanted * 0.08):
                    wrong = f"{name} is at {lamp['ct']} K, not {wanted} K"
            if wrong:
                problems.append(wrong)
                retry.append((slot, word, options))
    return problems, retry


def checked_lights(calls):
    """Runs the calls, reads the bridge back once the lamps settle, retries what did not take once. (result text, problems left)."""
    result = run_calls(calls)
    if any(word in result for word in FAILURES):
        return result, []
    time.sleep(hue.SETTLE_S)
    problems, retry = light_problems(calls, lamps_now(0))
    if not problems:
        return result, []
    logger.warning("lights did not take (%s), trying once more", "; ".join(problems))
    run_calls(retry)
    time.sleep(hue.SETTLE_S)
    problems, _ = light_problems(retry, lamps_now(0))
    return result, problems


def picks(decision, text, answer, images, event, needs_context):
    """The light change a line is, or None.

    It needs Jev sure of it, and either the tree agreeing that the line is about the room or a short
    line right after a light change ("dim it a bit"). "it" and again/undo need that change to point at.
    """
    if not answer or needs_context or images or decision.explicit or answer.get("action") not in ACTIONS:
        return None
    if answer["action_confidence"] < route.threshold("route.direct_threshold", 0.9):
        return None
    action, recent = answer["action"], bool(event and event.get("device"))
    words = decision.features.get("words", 0)
    # Jev all but certain of one light change is enough on its own: "that's wonderful, but
    # can you warm them up a bit?" is ten words the keyword tree files as a lookup.
    certain = answer["action_confidence"] >= route.threshold("route.direct_certain", 0.97) and words <= 16
    if not (decision.subject == "home_control" or (recent and words <= 8) or certain):
        return None
    if action in NEEDS_RECENT and not recent:
        return None
    target = answer.get("target") or "all"
    if answer.get("target_confidence", 0) < 0.7:
        target = "last" if recent else "all"
    if target == "last" and not recent:
        return None
    color = answer.get("color") if answer.get("color_confidence", 0) >= 0.7 else "none"
    if action == "color" and (not color or color == "none"):
        return None
    return {"action": action, "target": target, "amount": answer.get("amount") or "normal", "color": color}


async def run(text, order, event=None):
    """Do a plain light change without a model; None when it does not fit or did not work."""
    action = dict(order)
    recent = event if event and event.get("device") else None
    if action["action"] == "again":
        if not recent or not recent.get("action") or recent["action"].get("action") in ("again", "undo"):
            return None
        action = {**recent["action"]}
        slot = recent.get("device") or "all"
    else:
        slot = SLOTS.get(action["target"]) or (recent.get("device") if recent and action["target"] == "last" else None)
    if not slot:
        return None
    lamps = await asyncio.to_thread(lamps_now, 0)
    plan = light_plan(action, slot, lamps, recent)
    if plan is None:
        return None
    calls, did = plan
    result, problems = await asyncio.to_thread(checked_lights, calls)
    if any(word in result for word in FAILURES):
        logger.warning("direct %s failed (%s), handing the line to claude", action, result)
        return None
    _lamps_cache[0] = 0.0
    line = did[0].upper() + did[1:]
    reply, ok = f"{line}, sir.", not problems
    if problems:
        missed = "; ".join(problems)
        targeted = {lamp["id"] for target, _, _ in calls for lamp in lamps if target in ("all", lamp["id"])}
        if len(problems) < len(targeted):
            did, reply = f"{did}, except: {missed}", f"{line}, except: {missed}, sir."
        else:
            did, reply = f"tried to change the lights, but {missed}", f"That did not take, sir: {missed}."
    return Done(did=did, reply=reply, model="hue", ok=ok, device=slot, before=lamps,
                action=action if action["action"] != "undo" else None, refreshes=("lights",))


def asks():
    return {
        "target": {"type": "choice", "instructions": "Which lights the new line means, using the recent events for it or that", "criteria": TARGETS},
        "amount": {"type": "choice", "instructions": "How big a change the new line asks for", "criteria": AMOUNTS},
        "color": {"type": "choice", "instructions": "The color the new line names, if any", "criteria": COLORS},
    }


QUICK = Quick(
    kind="hue",
    about="a light change",
    topic="lights",
    actions=ACTIONS,
    asks=asks,
    picks=picks,
    run=run,
    shown="jev " + ", ".join(ACTIONS) + "   # the bridge read back, one retry",
    order=10,
)
