"""Usage: how much of every paid service behind Diablo has gone this month, from hub/usage.py."""

import datetime as dt

from .. import owner, usage

ID = "usage"
TITLE = "Usage"
TOOLS = owner.fill_all([
    {
        "name": "usage_summary",
        "description": (
            "How much {owner} has used of every paid service behind you this month: Claude Code's daily and weekly limits, "
            "OpenRouter and Fireworks spend, Groq Whisper and Cartesia voice. Each line says whether the number "
            "comes from the provider or is counted by the hub."
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "usage_set_left",
        "description": (
            "Set what is left of Cartesia's plan credits, in characters, when {owner} tells you, like 'Cartesia "
            "has 40000 left'. The hub's estimate goes on from that value; clear true takes it away. Refused while "
            "Cartesia gives the real figure. Only Cartesia: Fish Audio's balance is read from Fish itself and is "
            "never set by hand."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "service": {"type": "string", "enum": list(usage.SETTABLE)},
                "left": {"type": "number", "minimum": 0, "description": "characters left now"},
                "clear": {"type": "boolean", "description": "take away the value set by hand"},
            },
            "required": ["service"],
        },
    },
])
WRITES = ("usage_set_left",)
STATUS = {"ok": "fine", "near": "near the limit", "out": "out", "off": "not set up"}


def call(name, arguments):
    if name == "usage_set_left":
        return _set_left(arguments)
    if name != "usage_summary":
        raise ValueError(name)
    return usage.summary()


def _set_left(arguments):
    service, clear = str(arguments.get("service") or ""), bool(arguments.get("clear"))
    try:
        figure = usage.clear_left(service) if clear else usage.set_left(service, arguments.get("left"))
    except KeyError:
        return "Only Cartesia's credits can be set by hand. Fish Audio's balance is read from Fish itself."
    except ValueError as error:
        return f"Not set: {error}."
    done = "Cleared." if clear else "Set."
    return f"{done} {usage.left_line({'figure': figure})}".strip()


def panel(section):
    report = usage.report()
    services = report["services"]
    tiles, rows = [], []
    for service in services:
        figure, words = usage.headline(service)
        tiles.append({"label": service["name"], "value": figure, "icon": "insights"})
        rows.append({
            "title": service["name"],
            "detail": " ".join(part for part in (f"{words}.", usage.day_line(service), usage.left_line(service), service["source_note"]) if part),
            "trailing": STATUS.get(service["status"], service["status"]),
        })
    days = services[0]["history"] if services else []
    labels = [dt.date.fromisoformat(day["day"]).strftime("%a %d") for day in days]
    series = [{"name": s["name"], "values": [day["calls"] for day in s["history"]]} for s in services]
    return [
        {"kind": "stats", "items": tiles, "caption": "This month"},
        {"kind": "bars", "title": "Calls a day, last two weeks", "icon": "trend", "labels": labels, "series": series,
         "stacked": True},
        {"kind": "list", "title": "Where each one stands", "icon": "insights", "items": rows},
    ]
