import json
import re

from . import components, db, owner, parts, questions
from . import settings
from .part import Room

KEY = "sections.list"
MAIN_ID = "diablo"
NOTE_LIMIT = 1200
BRIEF_IN_NOTE = 400
FACT_LINE = 100
FACTS_IN_NOTE = 8

ID_RE = re.compile(r"^[a-z0-9-]{1,32}$")
ACCENT_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

def seeds_of(core, listed):
    """The rooms he starts with: the core's and every part's, each with the panels the parts put in it."""
    rooms = [*core, *(room for part in listed for room in part.rooms)]
    panels = sorted((panel for part in listed for panel in part.panels), key=lambda panel: panel.order)
    return [{"id": room.id, "name": _titled(owner.fill(room.name)), "icon": room.icon, "accent": room.accent,
             "brief": owner.fill(room.brief), "position": room.position,
             "panels": [*room.panels, *(panel.module for panel in panels if panel.room == room.id)]}
            for room in sorted(rooms, key=lambda room: room.position)]


def _titled(name):
    return name[:1].upper() + name[1:]


ROOMS = (
    Room(id=MAIN_ID, name="Diablo", icon="flame", accent="#2d81ff", panels=("today",)),
    Room(
        id="home", name="Home", icon="lightbulb", accent="#f2c94c", position=3,
        brief="His room and his day: the lamps, reminders and anything around the house.",
    ),
    Room(
        id="usage", name="Usage", icon="insights", accent="#74aaff", panels=("usage",), position=6,
        brief="What the paid services behind Diablo have used: Claude Code, OpenRouter, Fireworks, Groq and Cartesia. Answer from usage_summary.",
    ),
)
SEEDS = seeds_of(ROOMS, parts.PARTS)
PANEL_RE = re.compile(r"^[a-z0-9-]{1,32}$")
MAX_PANELS = 8


class SectionError(ValueError):
    pass


def seeds():
    return [dict(seed, hidden=False, deleted=False, updated=0.0) for seed in SEEDS]


def default_panels(section_id):
    for seed in SEEDS:
        if seed["id"] == section_id:
            return list(seed["panels"])
    return []


def _filled(stored):
    have = {section.get("id") for section in stored}
    out = [dict(section, panels=section.get("panels", default_panels(section.get("id")))) for section in stored]
    out.extend(seed for seed in seeds() if seed["id"] not in have)
    return out


def all_sections():
    raw = settings.get(KEY)
    if raw:
        try:
            stored = json.loads(raw)
        except ValueError:
            stored = None
        if isinstance(stored, list):
            return _filled(stored)
    return seeds()


def listed(rows):
    """The sections as a client reads them: each with `on`, false for a seeded room while everything
    behind it is off. The main room and the ones he made are always on."""
    ids = components.showing()
    seeded = {seed["id"] for seed in SEEDS} - {MAIN_ID}
    return [dict(section, on=section["id"] not in seeded or components.room_shown(section, ids)) for section in rows]


def visible():
    return sorted(
        (s for s in all_sections() if not s["deleted"] and not s["hidden"]),
        key=lambda s: (s["position"], s["id"]),
    )


def find(section_id):
    for section in all_sections():
        if section["id"] == section_id:
            return section
    return None


def live(section_id):
    section = find(section_id)
    if section is None or section["deleted"]:
        return None
    return section


def clean(item):
    if not isinstance(item, dict):
        raise SectionError("each section must be an object")
    section_id = item.get("id")
    if not isinstance(section_id, str) or not ID_RE.match(section_id):
        raise SectionError("id must be 1 to 32 characters of a-z, 0-9 and -")
    name = item.get("name")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 40:
        raise SectionError(f"{section_id}: name must be 1 to 40 characters")
    accent = item.get("accent")
    if not isinstance(accent, str) or not ACCENT_RE.match(accent):
        raise SectionError(f"{section_id}: accent must look like #RRGGBB")
    icon = item.get("icon", "folder")
    if not isinstance(icon, str) or not 1 <= len(icon) <= 40:
        raise SectionError(f"{section_id}: icon must be 1 to 40 characters")
    brief = item.get("brief", "")
    if not isinstance(brief, str) or len(brief) > 2000:
        raise SectionError(f"{section_id}: brief must be at most 2000 characters")
    position = item.get("position", 0)
    if isinstance(position, bool) or not isinstance(position, int):
        raise SectionError(f"{section_id}: position must be an integer")
    for flag in ("hidden", "deleted"):
        if not isinstance(item.get(flag, False), bool):
            raise SectionError(f"{section_id}: {flag} must be true or false")
    updated = item.get("updated")
    if isinstance(updated, bool) or not isinstance(updated, (int, float)):
        raise SectionError(f"{section_id}: updated must be a number")
    cleaned = {}
    if "panels" in item:
        panels = item["panels"]
        if not isinstance(panels, list) or len(panels) > MAX_PANELS or not all(
            isinstance(p, str) and PANEL_RE.match(p) for p in panels
        ):
            raise SectionError(f"{section_id}: panels must be a list of up to {MAX_PANELS} module ids")
        cleaned["panels"] = list(dict.fromkeys(panels))
    return {
        "id": section_id,
        "name": name.strip(),
        "icon": icon,
        "accent": accent.lower(),
        "brief": brief,
        "position": position,
        "hidden": item.get("hidden", False),
        "deleted": item.get("deleted", False),
        "updated": float(updated),
        **cleaned,
    }


def merge(incoming):
    if not isinstance(incoming, list):
        raise SectionError("sections must be a list")
    items = [clean(item) for item in incoming]
    merged = {section["id"]: section for section in all_sections()}
    for item in items:
        if item["id"] == MAIN_ID and item["deleted"]:
            continue
        current = merged.get(item["id"])
        if current is None or item["updated"] > current["updated"]:
            if "panels" not in item:
                item["panels"] = (current or {}).get("panels", default_panels(item["id"]))
            merged[item["id"]] = item
    result = sorted(merged.values(), key=lambda s: (s["position"], s["id"]))
    settings.set_setting(KEY, json.dumps(result))
    return result


def unified():
    return str(settings.get("memory.unified") or "1").strip().lower() not in ("0", "false", "no", "off")


def conv_for(section_id):
    if section_id == MAIN_ID or unified():
        return questions.MAIN
    return f"sec-{section_id}"


def note_for(section):
    head = (
        f"(Section: {section['name']}. You are answering inside his {section['name']} section;"
        f" its brief: {section['brief'][:BRIEF_IN_NOTE].strip() or 'none'}."
        + (" You are still the whole Diablo with one memory: everything said anywhere else is yours too,"
           if unified() else " You are still the whole Diablo: everything else you know and can do is available,")
        + " the section only sets the focus. A short order here, like log this, means this section's kind of thing."
    )
    tail = ")"
    lines = []
    for fact in db.get_facts_tagged(section["id"], FACTS_IN_NOTE):
        line = " ".join(fact["text"].split())[:FACT_LINE]
        lines.append(line)
    facts = ""
    used = []
    for line in lines:
        candidate = f" Facts tagged {section['id']}: " + "; ".join(used + [line]) + "."
        if len(head) + len(candidate) + len(tail) > NOTE_LIMIT:
            break
        used.append(line)
        facts = candidate
    return (head + facts + tail)[:NOTE_LIMIT]
