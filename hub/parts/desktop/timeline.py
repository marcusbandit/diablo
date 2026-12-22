"""Timed visuals: one JSON document per visual, played on the real screen item by item.

The brain writes the whole visual as one document, a list of items, each with a start time in
milliseconds and a kind (card, step, bar, label, connector). validate() checks it and gives a
plain reason when it is wrong, plan() lays every item out at once inside about 70% of the focused
monitor and turns the document into one marks beat whose pieces each carry their own start time,
so the overlay (presence/Marks.qml) draws each one at its moment, in the order given. The schema
and a worked example are in docs/timeline.md; show_timeline in hub/parts/desktop/screentools.py is the entry point.

Standard library only, so the preview can import it without the hub's packages.
"""

import json
import math
import uuid

from . import diagram, pointing

KINDS = ("card", "step", "bar", "label", "connector")
PLACED = ("card", "step", "bar")
DIRECTIONS = ("right", "down")
MAX_LINGER = 120
TOP = ("title", "direction", "hold", "items")
FIELDS = {
    "card": ("at", "kind", "id", "title", "text"),
    "step": ("at", "kind", "id", "title", "text"),
    "bar": ("at", "kind", "id", "text", "value", "max", "unit"),
    "label": ("at", "kind", "id", "text", "near"),
    "connector": ("at", "kind", "id", "text", "from", "to"),
}
LONGEST = {
    ("card", "title"): 40, ("card", "text"): 140, ("step", "title"): 40, ("step", "text"): 140,
    ("bar", "text"): 28, ("bar", "unit"): 8, ("label", "text"): 60, ("connector", "text"): 28,
}
TITLE = 60
ID = 24
MAX_ITEMS = 24
MAX_AT = 60000
STEP_MS = 600
HOLD = 20
MAX_HOLD = 60

FONT = 20
PAD = 18
HEAD_H = 66
ONLY_LABEL_H = 76
LINE_H = 25
CHAR = 0.45
CARD_W = 340
STEP_W = 300
BAR_W = 560
BAR_ROW = 50
BAR_PAD = 14
NOTE_H = 44
NOTE_CHAR = 11
GAP_X = 96
GAP_Y = 84
MIN_SCALE = 0.5
SHORT_LABEL = 40
SHOWN = 16

SAMPLE = {
    "title": "Where a spoken answer spends its time",
    "items": [
        {"at": 0, "kind": "step", "id": "hear", "text": "Hear the question"},
        {"at": 500, "kind": "connector"},
        {"at": 900, "kind": "step", "id": "words", "text": "Turn it into words"},
        {"at": 1400, "kind": "connector"},
        {"at": 1800, "kind": "step", "id": "think", "text": "Think of the answer"},
        {"at": 2300, "kind": "connector"},
        {"at": 2700, "kind": "step", "id": "say", "text": "Say it out loud"},
        {"at": 3600, "kind": "bar", "id": "b1", "text": "Listening", "value": 900, "unit": "ms"},
        {"at": 3900, "kind": "bar", "id": "b2", "text": "Whisper", "value": 180, "unit": "ms"},
        {"at": 4200, "kind": "bar", "id": "b3", "text": "Thinking", "value": 1400, "unit": "ms"},
        {"at": 4500, "kind": "bar", "id": "b4", "text": "First word heard", "value": 350, "unit": "ms"},
        {"at": 5200, "kind": "label", "near": "b3", "text": "Thinking is most of the wait"},
        {"at": 5800, "kind": "card", "title": "Quickest win",
         "text": "Start speaking the first sentence while the rest of the answer is still being written."},
    ],
}


def number(value):
    if isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def words(value):
    return " ".join(str(value).split()) if isinstance(value, (str, int, float)) and not isinstance(value, bool) else None


def reference(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def validate(doc):
    """The document cleaned, with every default filled in, or the reason it is refused, as one
    sentence that names the item and the field."""
    if isinstance(doc, str):
        try:
            doc = json.loads(doc)
        except ValueError as error:
            return f"the timeline is not JSON: {error}"
    if isinstance(doc, list):
        doc = {"items": doc}
    if not isinstance(doc, dict):
        return "give the timeline as {\"items\": [...]} or as the list of items"
    unknown = [k for k in doc if k not in TOP]
    if unknown:
        return f"unknown field \"{unknown[0]}\" at the top; a timeline takes {', '.join(TOP)}"
    title = ""
    if doc.get("title") is not None:
        title = words(doc["title"])
        if title is None:
            return "title must be text"
        if len(title) > TITLE:
            return f"title is {len(title)} characters, at most {TITLE}"
    direction = doc.get("direction") or "right"
    if direction not in DIRECTIONS:
        return f"direction is right or down, not \"{direction}\""
    hold = HOLD
    if doc.get("hold") is not None:
        hold = number(doc["hold"])
        if hold is None or not 1 <= hold <= MAX_HOLD:
            return f"hold is the seconds it stays after the last item, 1 to {MAX_HOLD}"
    raw = doc.get("items")
    if not isinstance(raw, list) or not raw:
        return "items must be a list with at least one item"
    if len(raw) > MAX_ITEMS:
        return f"{len(raw)} items, at most {MAX_ITEMS}; split it into two visuals"
    items = []
    last_at = 0
    for i, item in enumerate(raw, 1):
        cleaned = clean_item(i, item, last_at)
        if isinstance(cleaned, str):
            return cleaned
        last_at = cleaned["at"]
        items.append(cleaned)
    problem = link(items)
    if problem:
        return problem
    return {"title": title, "direction": direction, "hold": round(hold, 1), "items": items}


def clean_item(i, item, last_at):
    if not isinstance(item, dict):
        return f"item {i} is not an object; give {{\"at\": ms, \"kind\": ..., \"text\": ...}}"
    kind = item.get("kind") or "card"
    if kind not in KINDS:
        return f"item {i}: kind \"{kind}\" is not one of {', '.join(KINDS)}"
    name = f"item {i} ({kind})"
    unknown = [k for k in item if k not in FIELDS[kind]]
    if unknown:
        return f"{name}: unknown field \"{unknown[0]}\"; a {kind} takes {', '.join(FIELDS[kind])}"
    out = {"kind": kind}
    if item.get("at") is None:
        out["at"] = last_at if i == 1 else last_at + STEP_MS
        if out["at"] > MAX_AT:
            return f"{name} comes {STEP_MS} ms after the item above, past {MAX_AT} ms; give it an at"
    else:
        at = number(item["at"])
        if at is None or not 0 <= at <= MAX_AT:
            return f"{name}: at is milliseconds from the start, 0 to {MAX_AT}"
        if at < last_at:
            return f"{name} starts at {round(at)} ms, before the item above it at {last_at} ms; list items in the order they appear"
        out["at"] = int(round(at))
    if item.get("id") is not None:
        key = reference(item["id"])
        if key is None or len(key) > ID:
            return f"{name}: id is a short name or number, at most {ID} characters"
        out["id"] = key
    for field in ("title", "text", "unit"):
        if field not in FIELDS[kind] or item.get(field) is None:
            continue
        text = words(item[field])
        if text is None:
            return f"{name}: {field} must be text"
        limit = LONGEST[(kind, field)]
        if len(text) > limit:
            return f"{name}: {field} is {len(text)} characters, at most {limit}"
        if text:
            out[field] = text
    if kind == "card" and not (out.get("title") or out.get("text")):
        return f"{name}: give a title, a text or both"
    if kind in ("step", "bar", "label") and not out.get("text"):
        return f"{name}: text is required"
    if kind == "bar":
        value = number(item.get("value"))
        if value is None or value < 0:
            return f"{name}: value must be a number, 0 or more"
        out["value"] = value
        if len(shown(value)) + len(out.get("unit", "")) + 1 > SHOWN:
            return f"{name}: value {shown(value)} is too long to show; at most {SHOWN} characters with its unit"
        if item.get("max") is not None:
            top = number(item["max"])
            if top is None or top <= 0:
                return f"{name}: max must be a number above 0"
            out["max"] = top
    for field in ("near", "from", "to"):
        if field in FIELDS[kind] and item.get(field) is not None:
            key = reference(item[field])
            if key is None:
                return f"{name}: {field} names another item by its id or its place in the list"
            out[field] = key
    return out


def link(items):
    """Fills in ids and the ends of connectors and labels, or why one cannot be found."""
    ids = {}
    for i, item in enumerate(items, 1):
        key = item.get("id") or str(i)
        if key in ids:
            return f"item {i} ({item['kind']}): id \"{key}\" is already item {ids[key]}'s"
        ids[key] = i
        item["id"] = key

    def find(key):
        if key in ids:
            return ids[key]
        if key.isdigit() and 1 <= int(key) <= len(items):
            return int(key)
        return None

    chart, run, prev = {}, 0, None
    for item in items:
        if item["kind"] == "label":
            continue
        if item["kind"] == "bar":
            if prev != "bar":
                run += 1
            chart[item["id"]] = run
        prev = item["kind"]

    for i, item in enumerate(items, 1):
        name = f"item {i} ({item['kind']})"
        if item["kind"] == "connector":
            for end, step in (("from", -1), ("to", 1)):
                if end in item:
                    at = find(item[end])
                    if at is None:
                        return f"{name}: {end} \"{item[end]}\" names no item"
                else:
                    at = next((j for j in range(i + step, 0 if step < 0 else len(items) + 1, step)
                               if items[j - 1]["kind"] in PLACED), None)
                    if at is None:
                        where = "before" if step < 0 else "after"
                        return f"{name}: no card, step or bar {where} it to {'start from' if step < 0 else 'point to'}; move it or give {end}"
                if items[at - 1]["kind"] not in PLACED:
                    return f"{name}: {end} \"{items[at - 1]['id']}\" is a {items[at - 1]['kind']}; a connector joins cards, steps and bars"
                item[end] = items[at - 1]["id"]
            if item["from"] == item["to"]:
                return f"{name}: from and to are both \"{item['from']}\""
            if item["from"] in chart and chart[item["from"]] == chart.get(item["to"]):
                return f"{name}: \"{item['from']}\" and \"{item['to']}\" are bars of the same chart; a connector joins separate items"
        if item["kind"] == "label" and "near" in item:
            at = find(item["near"])
            if at is None:
                return f"{name}: near \"{item['near']}\" names no item"
            if items[at - 1]["kind"] not in PLACED:
                return f"{name}: near \"{items[at - 1]['id']}\" is a {items[at - 1]['kind']}; a label goes under a card, step or bar"
            item["near"] = items[at - 1]["id"]
        elif item["kind"] == "label":
            before = next((j for j in range(i - 1, 0, -1) if items[j - 1]["kind"] in PLACED), None)
            if before is not None:
                item["near"] = items[before - 1]["id"]
    return ""


def lines_of(text, width):
    if not text:
        return 0
    per_line = max(1, int((width - 2 * PAD) / (FONT * 1.2 * CHAR)))
    return min(6, -(-len(text) // per_line))


def faces(item):
    """What a card or step shows: the big hand-written line beside its number, and the smaller text under it."""
    title, text = item.get("title", ""), item.get("text", "")
    if not title and len(text) <= SHORT_LABEL:
        return text, ""
    return title, text


def blocks_of(items):
    """The things the layout places, in order: each card and step, each run of bars side by side as
    one chart, and each label with nothing to sit under. Every block knows the labels under it."""
    blocks, owner = [], {}
    for item in items:
        kind = item["kind"]
        if kind == "bar" and blocks and blocks[-1]["kind"] == "bars" and blocks[-1]["open"]:
            blocks[-1]["items"].append(item)
            owner[item["id"]] = blocks[-1]
            continue
        if kind == "label":
            if "near" in item:
                continue
        if blocks and blocks[-1]["kind"] == "bars":
            blocks[-1]["open"] = False
        if kind in ("card", "step"):
            label, detail = faces(item)
            w = CARD_W if kind == "card" else STEP_W
            h = (HEAD_H if label or kind == "step" else PAD) + lines_of(detail, w) * LINE_H + PAD if detail else ONLY_LABEL_H
            block = {"kind": kind, "items": [item], "w": w, "h": h, "notes": []}
        elif kind == "bar":
            block = {"kind": "bars", "items": [item], "w": BAR_W, "h": 0, "notes": [], "open": True}
        elif kind == "label" and "near" not in item:
            block = {"kind": "note", "items": [item], "w": note_width(item["text"]), "h": NOTE_H, "notes": []}
        else:
            continue
        blocks.append(block)
        owner[item["id"]] = block
    for block in blocks:
        if block["kind"] == "bars":
            block["h"] = len(block["items"]) * BAR_ROW + 2 * BAR_PAD
    for item in items:
        if item["kind"] == "label" and "near" in item:
            owner[item["near"]]["notes"].append(item)
    return blocks, owner


def note_width(text):
    return max(120, min(BAR_W, len(text) * NOTE_CHAR + 40))


def footprint(block):
    notes = block["notes"]
    w = max([block["w"]] + [note_width(n["text"]) for n in notes])
    return w, block["h"] + sum(NOTE_H + 8 for _ in notes) + (4 if notes else 0)


def breaks(blocks, items):
    """Where a new row (or column) starts: at a block of another kind than the one before it,
    unless a connector joins the two."""
    joined = {(i["from"], i["to"]) for i in items if i["kind"] == "connector"}
    out = set()
    for n in range(1, len(blocks)):
        a, b = blocks[n - 1], blocks[n]
        ids_a, ids_b = {i["id"] for i in a["items"]}, {i["id"] for i in b["items"]}
        linked = any((x, y) in joined or (y, x) in joined for x in ids_a for y in ids_b)
        if a["kind"] != b["kind"] and not linked:
            out.add(n)
    return out


def flow(blocks, room, direction, starts=(), wrap=True):
    """Each block's top left corner in layout units, a new row (right) or column (down) at each
    of starts and, with wrap, wherever the line runs past room; and the size of the whole."""
    spots, lines, line = {}, [], []
    along = 0 if direction == "right" else 1
    gap = GAP_X if along == 0 else GAP_Y
    for n, block in enumerate(blocks):
        size = footprint(block)
        used = sum(footprint(blocks[m])[along] for m in line) + gap * len(line)
        if line and (n in starts or (wrap and used + size[along] > room[along])):
            lines.append(line)
            line = []
        line.append(n)
    if line:
        lines.append(line)
    gap_along, gap_across = (GAP_X, GAP_Y) if along == 0 else (GAP_Y, GAP_X)
    lengths = [sum(footprint(blocks[m])[along] for m in ln) + gap_along * (len(ln) - 1) for ln in lines]
    thick = [max(blocks[m]["h"] if along == 0 else footprint(blocks[m])[0] for m in ln) for ln in lines]
    deep = [max(footprint(blocks[m])[1 - along] for m in ln) for ln in lines]
    total_along = max(lengths)
    across = 0
    for k, ln in enumerate(lines):
        pos = (total_along - lengths[k]) / 2
        for m in ln:
            w, h = footprint(blocks[m])
            if along == 0:
                spots[m] = (pos + (w - blocks[m]["w"]) / 2, across + (thick[k] - blocks[m]["h"]) / 2)
                pos += w + gap_along
            else:
                spots[m] = (across + (thick[k] - blocks[m]["w"]) / 2, pos)
                pos += h + gap_along
        across += deep[k] + gap_across
    across -= gap_across
    size = (total_along, across) if along == 0 else (across, total_along)
    return spots, size


def arrange(blocks, items, region, direction):
    """The scale and the spots that fit the region: each run of one kind on its own line, shrunk a
    little before a line wraps, then wrapped and shrunk further only when it must."""
    starts = breaks(blocks, items)
    tries = [(s, False) for s in (1.0, 0.9, 0.81, 0.73)]
    scale = 1.0
    while scale > MIN_SCALE:
        tries.append((scale, True))
        scale *= 0.9
    tries.append((MIN_SCALE, True))
    for scale, wrap in tries:
        room = (region["w"] / scale, region["h"] / scale)
        spots, size = flow(blocks, room, direction, starts, wrap)
        if size[0] <= room[0] and size[1] <= room[1]:
            return scale, spots, size
    fit = min(1.0, region["w"] / (size[0] * scale or 1), region["h"] / (size[1] * scale or 1))
    return scale * fit, spots, size


def border(box, toward):
    cx, cy = box["x"] + box["w"] / 2, box["y"] + box["h"] / 2
    dx, dy = toward[0] - cx, toward[1] - cy
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return {"x": round(cx, 1), "y": round(cy, 1)}
    t = min(box["w"] / 2 / abs(dx) if dx else math.inf, box["h"] / 2 / abs(dy) if dy else math.inf)
    length = math.hypot(dx, dy)
    gap = 8
    return {"x": round(cx + dx * t + dx / length * gap, 1), "y": round(cy + dy * t + dy / length * gap, 1)}


def crosses(a, b, box):
    for k in range(1, 20):
        x, y = a["x"] + (b["x"] - a["x"]) * k / 20, a["y"] + (b["y"] - a["y"]) * k / 20
        if box["x"] < x < box["x"] + box["w"] and box["y"] < y < box["y"] + box["h"]:
            return True
    return False


def route(a, b, others):
    """A connector from box a to box b: points on their borders and a control point, bent away
    from any box in between."""
    ca = (a["x"] + a["w"] / 2, a["y"] + a["h"] / 2)
    cb = (b["x"] + b["w"] / 2, b["y"] + b["h"] / 2)
    start, end = border(a, cb), border(b, ca)
    via = {"x": round((start["x"] + end["x"]) / 2, 1), "y": round((start["y"] + end["y"]) / 2, 1)}
    hit = [box for box in others if crosses(start, end, box)]
    if hit:
        dx, dy = end["x"] - start["x"], end["y"] - start["y"]
        length = math.hypot(dx, dy) or 1
        nx, ny = dy / length, -dx / length
        if ny > 0:
            nx, ny = -nx, -ny
        lift = max(box["h"] for box in hit) * 0.75 + 40
        via = {"x": round(via["x"] + nx * lift, 1), "y": round(via["y"] + ny * lift, 1)}
    return {"start": start, "end": end, "via": via}


def shown(value):
    if float(value).is_integer():
        return str(int(value))
    return f"{value:.2f}".rstrip("0").rstrip(".")


def plan(doc, screen=None, show=None):
    """The one marks beat to POST to /v1/screen/marks for a validated document: every item a piece
    with its own start time, in the order given, laid out on the focused monitor."""
    region = diagram.region_of(screen)
    blocks, owner = blocks_of(doc["items"])
    scale, spots, size = arrange(blocks, doc["items"], region, doc["direction"])
    x0 = region["x"] + (region["w"] - size[0] * scale) / 2
    y0 = region["y"] + (region["h"] - size[1] * scale) / 2

    def box(x, y, w, h):
        return {"x": round(x0 + x * scale, 1), "y": round(y0 + y * scale, 1), "w": round(w * scale, 1), "h": round(h * scale, 1)}

    boxes, rows, notes = {}, {}, {}
    for n, block in enumerate(blocks):
        x, y = spots[n]
        frame = box(x, y, block["w"], block["h"])
        for item in block["items"]:
            boxes[item["id"]] = frame
        if block["kind"] == "bars":
            for k, item in enumerate(block["items"]):
                rows[item["id"]] = box(x + BAR_PAD, y + BAR_PAD + k * BAR_ROW, block["w"] - 2 * BAR_PAD, BAR_ROW)
        below = y + block["h"] + 12
        for item in block["notes"]:
            w = note_width(item["text"])
            notes[item["id"]] = box(x + (block["w"] - w) / 2, below, w, NOTE_H)
            below += NOTE_H + 8
    font = round(FONT * scale, 1)
    marks = []
    if doc["title"]:
        head, head_size = diagram.title_box(doc["title"], region, scale)
        top = min(b["y"] for b in boxes.values()) if boxes else region["y"]
        head["y"] = round(top - head_size - 64, 1)
        marks.append({"kind": "title", "text": doc["title"], "box": head, "size": head_size, "at": 0})
    tops = {}
    steps = 0
    for item in doc["items"]:
        kind = item["kind"]
        if kind in ("card", "step"):
            label, detail = faces(item)
            mark = {"kind": "choice", "text": label, "box": boxes[item["id"]], "size": font, "at": item["at"], "pick": False}
            if detail:
                mark["detail"] = detail
            if kind == "step":
                steps += 1
                mark["num"] = steps
            marks.append(mark)
        elif kind == "bar":
            block = owner[item["id"]]
            if id(block) not in tops:
                tops[id(block)] = max([b.get("max", b["value"]) for b in block["items"]] + [1e-9])
            fill = min(1.0, item["value"] / tops[id(block)])
            value = shown(item["value"]) + (f" {item['unit']}" if item.get("unit") else "")
            marks.append({"kind": "bar", "text": item["text"], "value": value, "fill": round(fill, 3),
                          "box": rows[item["id"]], "size": font, "at": item["at"]})
        elif kind == "label":
            spot = notes.get(item["id"]) or boxes[item["id"]]
            marks.append({"kind": "note", "text": item["text"], "box": spot, "size": font, "at": item["at"]})
        else:
            a, b = boxes[item["from"]], boxes[item["to"]]
            others = [v for k, v in boxes.items() if v is not a and v is not b]
            others = list({id(v): v for v in others}.values())
            mark = {"kind": "edge", **route(a, b, others), "size": font, "at": item["at"]}
            if item.get("text"):
                mark["text"] = item["text"]
            marks.append(mark)
    last = doc["items"][-1]["at"] / 1000
    linger = min(MAX_LINGER, round(last + doc["hold"], 1))
    return {"show": show or "tl" + uuid.uuid4().hex[:10], "n": 0, "count": 1, "say": "", "marks": marks,
            "keep": True, "linger": linger}


def summary(doc, failed=None):
    if failed:
        return f"not shown: {failed}"
    items = doc["items"]
    end = items[-1]["at"] / 1000
    return (f"Playing {len(items)} item{'s' if len(items) != 1 else ''} on his screen over {end:g} s, in the order given; "
            f"it stays {doc['hold']:g} s after the last one. The next drawing or point_on_screen clear takes it down.")
