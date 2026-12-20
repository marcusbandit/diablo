"""The places object: where to go, as one map with a card per place.

emit_object kind places carries it. problem() says why one cannot be shown, clean() gives the form
stored with the reply: text trimmed, coordinates checked, a Google Maps link for every place, and,
when the object says where he is, how far each place is and how long the walk takes. The apps draw
the map and the cards from that form; text_html() is the plain version for Telegram.
"""

import html
import math
from urllib.parse import quote

MAX_PLACES = 12
WALK_M_PER_MIN = 80
WALK_DETOUR = 1.25
MAPS = "https://www.google.com/maps/search/?api=1&query="

_FIELDS = (("address", 160), ("kind_label", 40), ("note", 200), ("price", 40), ("hours", 80))


def _text(value, limit):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        value = str(value)
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:limit]


def _coord(value, low, high):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and low <= number <= high else None


def _point(value):
    """(lat, lon) of a dict that holds both, or None. A pin at 0, 0 is a model leaving the numbers out."""
    if not isinstance(value, dict):
        return None
    lat = _coord(value.get("lat"), -90, 90)
    lon = _coord(value.get("lon"), -180, 180)
    if lat is None or lon is None or (lat == 0 and lon == 0):
        return None
    return lat, lon


def meters(a, b):
    """The distance in metres between two (lat, lon) points."""
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    hav = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371000 * math.asin(min(1.0, math.sqrt(hav)))


def walk_minutes(distance):
    """How long it takes to walk that far in a city, with a detour on the straight line."""
    return max(1, round(distance * WALK_DETOUR / WALK_M_PER_MIN))


def maps_url(place):
    """Where Google Maps opens the place: its name and address when it has one, else its coordinates, else its name."""
    name, address = _text(place.get("name"), 120), _text(place.get("address"), 160)
    point = _point(place)
    if address:
        query = f"{name} {address}".strip()
    elif point:
        query = f"{point[0]:.6f},{point[1]:.6f}"
    else:
        query = name
    return MAPS + quote(query, safe=",")


def _listed(arguments):
    given = arguments.get("places")
    return [p for p in given if isinstance(p, dict) and _text(p.get("name"), 120)] if isinstance(given, list) else []


def problem(arguments):
    """Why a places object cannot be shown, or an empty string when it can."""
    if not _listed(arguments):
        return "kind places needs places, each with a name (and lat and lon to put it on the map)"
    return ""


def _origin(value):
    point = _point(value)
    if not point:
        return None
    out = {"lat": round(point[0], 6), "lon": round(point[1], 6)}
    label = _text(value.get("label"), 60)
    if label:
        out["label"] = label
    return out


def _place(value, origin):
    out = {"name": _text(value.get("name"), 120)}
    point = _point(value)
    if point:
        out["lat"], out["lon"] = round(point[0], 6), round(point[1], 6)
    for key, limit in _FIELDS:
        text = _text(value.get(key), limit)
        if text:
            out[key] = text
    url = _text(value.get("url"), 2000)
    if url.startswith("https://"):
        out["url"] = url
    out["maps_url"] = maps_url(out)
    if point and origin:
        distance = meters((origin["lat"], origin["lon"]), point)
        out["distance_m"] = int(round(distance / 10.0)) * 10
        out["walk_min"] = walk_minutes(distance)
    return out


def clean(arguments):
    """The places object as it is stored with the reply. Call problem() first."""
    out = {"kind": "places"}
    title = _text(arguments.get("title"), 120)
    if title:
        out["title"] = title
    origin = _origin(arguments.get("origin"))
    if origin:
        out["origin"] = origin
    out["places"] = [_place(p, origin) for p in _listed(arguments)[:MAX_PLACES]]
    return out


def distance_words(place):
    """How far a place is, as it is said: 7 min walk, or 2.4 km when that is too far to walk."""
    minutes, metres = place.get("walk_min"), place.get("distance_m")
    if not isinstance(minutes, int) or not isinstance(metres, int):
        return ""
    if minutes <= 40:
        return f"{minutes} min walk"
    return f"{metres / 1000:.1f} km"


def text_parts(obj, limit=3500):
    """The object as Telegram messages in HTML, each under the limit and cut only between places: a numbered line per place with its note and a link to Google Maps."""
    shown = obj.get("places") if isinstance(obj, dict) else None
    blocks = []
    title = _text(obj.get("title"), 120) if isinstance(obj, dict) else ""
    if title:
        blocks.append(f"<b>{html.escape(title)}</b>")
    for number, place in enumerate(shown or [], 1):
        if not isinstance(place, dict) or not _text(place.get("name"), 120):
            continue
        facts = [_text(place.get(k), 80) for k in ("kind_label", "price", "hours")] + [distance_words(place)]
        head = f"{number}. <b>{html.escape(_text(place['name'], 120))}</b>"
        facts = [f for f in facts if f]
        if facts:
            head += " · " + html.escape(" · ".join(facts))
        lines = [head]
        note = _text(place.get("note"), 200)
        if note:
            lines.append(html.escape(note))
        link = place.get("maps_url") if isinstance(place.get("maps_url"), str) and place["maps_url"].startswith("https://") else maps_url(place)
        lines.append(f'<a href="{html.escape(link, quote=True)}">Open in Google Maps</a>')
        blocks.append("\n".join(lines))
    parts, current = [], ""
    for block in blocks:
        joined = f"{current}\n\n{block}" if current else block
        if current and len(joined) > limit:
            parts.append(current)
            current = block
        else:
            current = joined
    if current:
        parts.append(current)
    return parts


def text_html(obj):
    """The whole object as one Telegram message in HTML."""
    return "\n\n".join(text_parts(obj, limit=10**9))
