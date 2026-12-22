import json
import logging
import math
import threading
import time

import httpx

from ... import localenv, owner, settings

log = logging.getLogger("diablo.hue")
GENERIC = {"lamp", "light", "bulb", "panel", "the"}


def _parse(raw):
    names, aliases = {}, {}
    for item in str(raw or "").split(","):
        slot, _, rest = item.partition("=")
        slot = slot.strip()
        if not slot:
            continue
        words = [word.strip().lower() for word in rest.split("|") if word.strip()]
        names[slot] = words[0] if words else slot
        aliases[slot] = words[1:]
    return names, aliases


def _targets(names, aliases=None):
    found = {slot: slot for slot in names}
    for slot, name in names.items():
        found.setdefault(name, slot)
        found.setdefault(f"the {name}", slot)
        words = [word for word in name.split() if word not in GENERIC]
        if words:
            found.setdefault(words[0], slot)
            found.setdefault(f"the {words[0]}", slot)
    for slot, extra in (aliases or {}).items():
        for word in extra:
            found.setdefault(word, slot)
            found.setdefault(f"the {word}", slot)
    return found


NAMES, ALIASES = _parse(localenv.get("DIABLO_HUE_NAMES") or "left,up,right")
TARGETS = _targets(NAMES, ALIASES)

COLOR_NAMES = {
    "red": (255, 0, 0), "orange": (255, 128, 0), "yellow": (255, 200, 0),
    "green": (0, 255, 0), "cyan": (0, 255, 255), "blue": (0, 80, 255),
    "purple": (128, 0, 255), "violet": (128, 0, 255), "pink": (255, 80, 160),
    "magenta": (255, 0, 255), "white": (255, 255, 255),
}

KELVIN_WORDS = {
    "warm": 2500, "warm white": 2700, "neutral": 4000,
    "cool": 5500, "cool white": 6000, "daylight": 5600,
}


def _xy_from_rgb(rgb):
    def gamma(channel):
        channel = channel / 255.0
        return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4
    r, g, b = (gamma(c) for c in rgb)
    x = r * 0.664511 + g * 0.154324 + b * 0.162028
    y = r * 0.283881 + g * 0.668433 + b * 0.047585
    z = r * 0.000088 + g * 0.072310 + b * 0.986039
    if x + y + z <= 0:
        return (0.3227, 0.3290)
    return (round(x / (x + y + z), 5), round(y / (x + y + z), 5))


def _resolve_color(value):
    text = str(value).strip().lower()
    if text in COLOR_NAMES:
        return _xy_from_rgb(COLOR_NAMES[text])
    if text.startswith("#"):
        text = text[1:]
    if len(text) == 6:
        try:
            return _xy_from_rgb(tuple(int(text[i:i + 2], 16) for i in (0, 2, 4)))
        except ValueError:
            return None
    return None


def _mired(value, cap_min, cap_max):
    text = str(value).strip().lower()
    if text in KELVIN_WORDS:
        kelvin = float(KELVIN_WORDS[text])
    else:
        text = text.rstrip("k")
        number = float(text)
        if 150 <= number <= 500:
            return int(number)
        kelvin = number
    return max(cap_min, min(cap_max, round(1_000_000 / kelvin)))


SETTLE_S = 1.5
BRI_SLACK = 8
UNREACHABLE = "not reachable, the bridge cannot switch it"
NO_READ = "sent, but the bridge gave no read-back"
NO_ANSWER = "the bridge did not answer"
REFUSED = "refused"
_latest = {}
_latest_lock = threading.Lock()


class Result(str):
    """hue_light's answer: the text, plus each lamp's outcome and which lamps did not end as asked."""

    error = None
    outcomes = {}
    missed = frozenset()

    def failed(self):
        return bool(self.error) or not self.outcomes or set(self.outcomes) == set(self.missed)


class Change:

    def __init__(self, error=None):
        self.error = error
        self.outcomes = {}
        self.missed = set()

    def text(self):
        if self.error:
            return self.error
        if self.outcomes and set(self.outcomes) == self.missed and all(
                text == NO_ANSWER for text in self.outcomes.values()):
            return "the bridge did not answer, sir"
        return ", ".join(f"{NAMES.get(slot, slot)}: {text}" for slot, text in self.outcomes.items())


def hue_light(action="on", target="all", brightness=None, color=None, temperature=None, verify=True):
    """Changes the lamps, then reads each one back once they settle and says what each really did.

    The v1 bridge answers success as soon as it takes a command and stores the asked state at once,
    even for a lamp it cannot reach, so only a read after the lamps have had time to report counts."""
    done = change(action, target, brightness, color, temperature, verify)
    result = Result(done.text())
    result.error, result.outcomes, result.missed = done.error, dict(done.outcomes), frozenset(done.missed)
    return result


def _chosen(lamps, target):
    wanted = [str(item).lower().strip() for item in target] if isinstance(target, (list, tuple)) else [
        str(target or "all").lower().strip()]
    if any(word in ("all", "everything", "the room") for word in wanted):
        return list(lamps.items()), None
    chosen = []
    for word in wanted:
        slot = TARGETS.get(word, word)
        if slot not in lamps:
            return None, f"unknown light {word}; known: {', '.join(NAMES.get(slot, slot) for slot in lamps)}"
        if slot not in dict(chosen):
            chosen.append((slot, lamps[slot]))
    return chosen, None


def change(action="on", target="all", brightness=None, color=None, temperature=None, verify=True):
    """hue_light's work as a Change, for callers that need to tell a lamp that did not switch from one that did."""
    ip = settings.get("hue_bridge_ip")
    key = settings.get("hue_app_key")
    lamps = json.loads(settings.get("hue_lamps") or "{}")
    if not ip or not key or not lamps:
        return Change("no hue bridge configured")
    chosen, problem = _chosen(lamps, target)
    if problem:
        return Change(problem)
    if action not in ("on", "off", "toggle"):
        return Change("action must be on, off or toggle")
    if brightness is not None:
        try:
            pct = max(1.0, min(100.0, float(brightness)))
        except (TypeError, ValueError):
            return Change("brightness must be a number, 1 to 100")
    else:
        pct = None
    xy = _resolve_color(color) if color else None
    if color and xy is None:
        return Change(f"unknown color {color}; use a name like blue or a hex like #ff8800")
    done = Change()
    sent = {}
    for slot, light_id in chosen:
        try:
            info = httpx.get(f"http://{ip}/api/{key}/lights/{light_id}", timeout=5).json()
        except (httpx.HTTPError, ValueError) as error:
            log.warning("hue read failed: %s", error)
            done.outcomes[slot] = NO_ANSWER
            done.missed.add(slot)
            continue
        state = info.get("state", {})
        control = info.get("capabilities", {}).get("control", {})
        patch = {}
        parts = []
        if action == "toggle":
            patch["on"] = not state.get("on", False)
            parts.append("on" if patch["on"] else "off")
        elif action == "on" or pct is not None or xy or temperature is not None:
            patch["on"] = True
            parts.append("on")
        else:
            patch["on"] = False
            parts.append("off")
        if pct is not None:
            patch["bri"] = max(1, min(254, round(pct * 254 / 100)))
            parts.append(f"{round(pct)}% brightness")
        if xy:
            if control.get("colorgamut"):
                patch["xy"] = list(xy)
                parts.append(f"color {color}")
            else:
                parts.append(f"no color support for {color}, skipped")
        if temperature is not None:
            ct_cap = control.get("ct") or {"min": 153, "max": 500}
            try:
                patch["ct"] = _mired(temperature, ct_cap["min"], ct_cap["max"])
                parts.append(f"temperature {temperature}")
            except (TypeError, ValueError):
                parts.append("bad temperature, skipped")
        mark = object()
        with _latest_lock:
            _latest[str(light_id)] = mark
        try:
            body = _put(ip, key, light_id, patch)
        except (httpx.HTTPError, ValueError) as error:
            log.warning("hue write failed: %s", error)
            done.outcomes[slot] = NO_ANSWER
            done.missed.add(slot)
            continue
        if _refused(body):
            done.outcomes[slot] = REFUSED
            done.missed.add(slot)
        else:
            done.outcomes[slot] = ", ".join(parts)
            sent[slot] = (light_id, patch, mark)
    if verify and sent:
        wrong = _check(ip, key, sent)
        done.outcomes.update(wrong)
        done.missed.update(wrong)
    return done


def _refused(body):
    return isinstance(body, list) and any(isinstance(item, dict) and "error" in item for item in body)


def _put(ip, key, light_id, patch):
    response = httpx.put(f"http://{ip}/api/{key}/lights/{light_id}/state", json=patch, timeout=5)
    response.raise_for_status()
    return response.json()


def _still_ours(sent):
    """The lamps no later call has written to since: only those are checked and sent again."""
    with _latest_lock:
        return {slot: item for slot, item in sent.items() if _latest.get(str(item[0])) is item[2]}


def _check(ip, key, sent):
    """{slot: what is wrong} for the lamps that did not take their change, after one more try."""
    time.sleep(SETTLE_S)
    sent = _still_ours(sent)
    wrong = _misses(ip, key, sent)
    retry = {slot: sent[slot] for slot, why in wrong.items() if why not in (UNREACHABLE, NO_READ)}
    if not retry:
        return wrong
    log.warning("hue change did not take (%s), sending it once more", wrong)
    refused = {}
    for slot, (light_id, patch, _) in retry.items():
        try:
            if _refused(_put(ip, key, light_id, patch)):
                refused[slot] = REFUSED
        except (httpx.HTTPError, ValueError) as error:
            log.warning("hue write failed: %s", error)
    time.sleep(SETTLE_S)
    again = _misses(ip, key, _still_ours(retry))
    for slot in retry:
        if slot in refused:
            wrong[slot] = refused[slot]
        elif slot not in again:
            wrong.pop(slot)
        elif again[slot] == NO_READ:
            wrong[slot] = wrong[slot] + ", and gave no read-back after a second try"
        elif again[slot] == UNREACHABLE:
            wrong[slot] = UNREACHABLE
        else:
            wrong[slot] = again[slot] + " after two tries"
    return wrong


def _misses(ip, key, sent):
    if not sent:
        return {}
    try:
        every = httpx.get(f"http://{ip}/api/{key}/lights", timeout=5).json()
    except (httpx.HTTPError, ValueError) as error:
        log.warning("hue read-back failed: %s", error)
        every = None
    if not isinstance(every, dict):
        return {slot: NO_READ for slot in sent}
    wrong = {}
    for slot, (light_id, patch, _) in sent.items():
        info = every.get(str(light_id))
        if not isinstance(info, dict):
            wrong[slot] = NO_READ
            continue
        state = info.get("state") or {}
        if state.get("reachable") is False:
            wrong[slot] = UNREACHABLE
        elif bool(state.get("on")) != patch["on"]:
            wrong[slot] = "still on" if state.get("on") else "still off"
        elif patch["on"] and "bri" in patch and state.get("bri") is not None and abs(state["bri"] - patch["bri"]) > BRI_SLACK:
            wrong[slot] = f"on at {round(state['bri'] * 100 / 254)}% brightness"
    return wrong


def _hex_from_xy(xy):
    x, y = (xy + [0.3227, 0.3290])[:2]
    if y <= 0:
        return "#f2f1ee"
    y_n = 1.0
    x_n = (x / y) * y_n
    z_n = ((1.0 - x - y) / y) * y_n
    r, g, b = x_n * 1.4628062 - 0.1840623 - z_n * 0.2743606, -x_n * 0.5217933 + 1.4472381 + z_n * 0.0673228, x_n * 0.0349342 - 0.0968930 + z_n * 1.2884099
    def gamma(c):
        c = max(0.0, min(1.0, c))
        return 12.92 * c if c <= 0.0031308 else 1.055 * (c ** (1 / 2.4)) - 0.055
    rgb = [round(gamma(c) * 255) for c in (r, g, b)]
    if max(rgb) - min(rgb) < 24:
        return "#f2f1ee"
    return "#" + "".join(f"{c:02x}" for c in rgb)


def _bridge():
    ip = settings.get("hue_bridge_ip")
    key = settings.get("hue_app_key")
    lamps = json.loads(settings.get("hue_lamps") or "{}")
    if not ip or not key or not lamps:
        return None
    return ip, key, lamps


def _kelvin(mired):
    try:
        return round(1_000_000 / float(mired))
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _hex_from_kelvin(kelvin):
    temp = max(1000, min(40000, kelvin)) / 100
    if temp <= 66:
        r = 255
        g = 99.4708025861 * math.log(temp) - 161.1195681661
    else:
        r = 329.698727446 * (temp - 60) ** -0.1332047592
        g = 288.1221695283 * (temp - 60) ** -0.0755148492
    if temp >= 66:
        b = 255
    elif temp <= 19:
        b = 0
    else:
        b = 138.5177312231 * math.log(temp - 10) - 305.0447927307
    rgb = [round(max(0, min(255, c))) for c in (r, g, b)]
    return "#" + "".join(f"{c:02x}" for c in rgb)


def configured():
    return _bridge() is not None


def lamp_states():
    """The real state of every known lamp, for the ledger's lights object, from one read of the bridge."""
    found = _bridge()
    if found is None:
        return []
    ip, key, lamps = found
    try:
        every = httpx.get(f"http://{ip}/api/{key}/lights", timeout=5).json()
    except (httpx.HTTPError, ValueError) as error:
        log.warning("hue read failed: %s", error)
        return []
    if not isinstance(every, dict):
        return []
    out = []
    for slot in list(NAMES) + [slot for slot in lamps if slot not in NAMES]:
        info = every.get(str(lamps.get(slot)))
        if not isinstance(info, dict):
            continue
        state = info.get("state", {})
        control = info.get("capabilities", {}).get("control", {})
        span = control.get("ct") or {}
        low, high = _kelvin(span.get("max")), _kelvin(span.get("min"))
        out.append({
            "id": slot,
            "name": NAMES.get(slot, slot),
            "on": bool(state.get("on")),
            "color": _hex_from_xy(state.get("xy") or []),
            "bri": state.get("bri"),
            "reachable": state.get("reachable") is not False,
            "ct": _kelvin(state.get("ct")) if state.get("ct") else None,
            "xy": list(state.get("xy") or [])[:2] or None,
            "gamut": control.get("colorgamut"),
            "caps": {
                "color": bool(control.get("colorgamut")),
                "ct": [low, high] if low and high else None,
            },
        })
    return out


def _scene_colors(lightstates):
    colors = []
    for state in (lightstates or {}).values():
        if not isinstance(state, dict) or state.get("on") is False:
            continue
        if state.get("xy"):
            color = _hex_from_xy(list(state["xy"]))
        elif state.get("ct"):
            kelvin = _kelvin(state["ct"])
            color = _hex_from_kelvin(kelvin) if kelvin else None
        else:
            color = None
        if color and color not in colors:
            colors.append(color)
    return colors[:4]


def _read_scenes():
    found = _bridge()
    if found is None:
        return None
    ip, key, lamps = found
    try:
        every = httpx.get(f"http://{ip}/api/{key}/scenes", timeout=5).json()
    except (httpx.HTTPError, ValueError) as error:
        log.warning("hue scenes read failed: %s", error)
        return None
    if not isinstance(every, dict):
        return None
    mine = {str(light) for light in lamps.values()}
    out = []
    for scene_id, info in every.items():
        if not isinstance(info, dict) or not info.get("name"):
            log.debug("hue scene %s skipped: no name", scene_id)
            continue
        if not mine & {str(light) for light in info.get("lights") or []}:
            log.debug("hue scene %s skipped: none of the room's lamps", scene_id)
            continue
        item = {"id": scene_id, "name": str(info["name"]), "group": str(info.get("group") or "0")}
        colors = _scene_colors(info.get("lightstates"))
        if colors:
            item["colors"] = colors
        out.append(item)
    return sorted(out, key=lambda item: (item["name"].lower(), item["id"]))


def scenes():
    """The room's scenes on the bridge, by name, with the group each is recalled through and swatch colours when listed."""
    return _read_scenes() or []


def recall_scene(scene_id, group=None, name=None):
    found = _bridge()
    if found is None:
        return "no hue bridge configured"
    ip, key, _ = found
    if group is None:
        listed = _read_scenes()
        if listed is None:
            return "the bridge did not answer, sir"
        scene = next((item for item in listed if item["id"] == scene_id), None)
        if scene is None:
            return f"unknown scene {scene_id}"
        group, name = scene["group"], scene["name"]
    name = name or scene_id
    try:
        response = httpx.put(f"http://{ip}/api/{key}/groups/{group}/action", json={"scene": scene_id}, timeout=5)
        response.raise_for_status()
        body = response.json()
    except (httpx.HTTPError, ValueError) as error:
        log.warning("hue scene write failed: %s", error)
        return "the bridge did not answer, sir"
    if any(isinstance(item, dict) and "error" in item for item in body):
        return f"{name}: refused"
    return f"{name}: scene on"


TOOLS = owner.fill_all([
    {
        "name": "hue_light",
        "description": f"Control the Philips Hue lights in {{owner}}'s room. action is on, off or toggle; target is {' or '.join(filter(None, (', '.join(NAMES.values()), 'all')))}. Optional extras: brightness percent 1 to 100, color name or hex, temperature as kelvin (2000-6500), warm/neutral/cool, or mireds. Dim means on with a lower brightness, about 25 percent when the lights are off; dim is never off or toggle. Use toggle only when he asks to toggle or flip them",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["on", "off", "toggle"]},
                "target": {"type": "string", "default": "all"},
                "brightness": {"type": "number", "description": "brightness percent, 1 to 100"},
                "color": {"type": "string", "description": "color name like blue or hex like #ff8800"},
                "temperature": {"type": "string", "description": "kelvin like 3000k, warm/neutral/cool, or mireds 153-500"},
            },
            "required": ["action"],
        },
    },
])


def tool(arguments):
    return hue_light(arguments.get("action", "on"), arguments.get("target", "all"), arguments.get("brightness"),
                     arguments.get("color"), arguments.get("temperature"))
