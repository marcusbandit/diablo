"""What Diablo has put on the owner's desktop: one numbered record per thing drawn, kept as history.

Every `screen` event the hub publishes passes through observe() on its way out (hub/events.py),
whoever sent it: draw_diagram, show_timeline, point_on_screen and show_on_screen through their
routes, the choice cards (hub/parts/desktop/choices.py), the parcel and mail cards. A marks show (diagram,
timeline, choices, pointing) is one item, its beats added as they arrive; a card beside the orb
is one item (kind card), a card in the central card another (kind panel). Each item keeps its
kind, title, times, the payload that redraws it (the beats or the card) and the arguments it was
made from (`source`), and whether it is up now (`visible`, with `until`, when it fades on its own).
observe() stamps `item: {id, kind, title}` on every beat and card, so the desktop can label it.

The store is the one place to change the screen through: show() draws an item again, hide()
takes it down and keeps it, edit() swaps its payload and draws it again, clear() hides all of
them. Each publishes through the same event road the first drawing took, so presence/busy.py
writes the files the overlay and the cards already follow, and the change is on screen at once.
After every change an `onscreen` event carries the whole listing; busy.py keeps it in
onscreen.json on the desktop, with the `screen.indicator` setting that labels everything he drew,
where his orb is docked and where his text goes (hub/parts/desktop/textplace.py).

One marks show is up at a time, so a new one hides the one before; the presence keeps the
newest KEEP_CARDS small cards and one central card, and the store follows the same rules. The
times an item fades are worked out the way the overlay paces it (marks.js sayMs), so the store
and the screen agree without the desktop reporting back. While his text has its fixed panel, what he
points at has no such time: it is up until it is closed, cleared or replaced.
"""

import json
import logging
import threading
import time
import uuid

from ... import db, settings
from . import choices, pointing, textplace

logger = logging.getLogger(__name__)

MARKS_KINDS = ("diagram", "timeline", "choices", "pointing")
CARD_KINDS = ("card", "panel")
KINDS = MARKS_KINDS + CARD_KINDS
EDITABLE = ("diagram", "timeline", "card", "panel")
KEEP = 200
KEEP_CARDS = 3
PINNED = ("reminder",)
PANEL_S = 600.0
SHOW_S = 120.0
MAX_SHOW_S = 600.0
CPS = 15.0
WAIT_MS = 60000
STAGGER_MS = 60
PIECES = 40
TITLE_CHARS = 60
INDICATOR = "screen.indicator"
DOCK = "screen.dock"
ANCHORS = {
    "top-left": (0.0, 0.0), "top": (0.5, 0.0), "top-right": (1.0, 0.0),
    "left": (0.0, 0.5), "right": (1.0, 0.5),
    "bottom-left": (0.0, 1.0), "bottom": (0.5, 1.0), "bottom-right": (1.0, 1.0),
}
HOME = "bottom-left"
COLORS = ("blue", "orange", "green", "purple", "yellow", "pink")

_lock = threading.RLock()

def _conn():
    return db._conn


def _row(row):
    if row is None:
        return None
    data = json.loads(row["data"] or "{}")
    return {"id": row["id"], "kind": row["kind"], "title": row["title"], "created": row["created"],
            "updated": row["updated"], "shown": row["shown"], "visible": bool(row["visible"]),
            "until": row["until"], "show": row["show"], "data": data}


def _get(conn, item_id):
    return _row(conn.execute("SELECT * FROM screen_items WHERE id = ?", (int(item_id),)).fetchone())


def _save(conn, item):
    conn.execute("UPDATE screen_items SET kind = ?, title = ?, updated = ?, shown = ?, visible = ?, until = ?, show = ?, data = ?"
                 " WHERE id = ?", (item["kind"], item["title"], item["updated"], item["shown"], int(item["visible"]),
                                   item["until"], item["show"], json.dumps(item["data"]), item["id"]))


def _create(conn, kind, title, show, data, now):
    cursor = conn.execute("INSERT INTO screen_items (kind, title, created, updated, shown, visible, until, show, data)"
                          " VALUES (?, ?, ?, ?, ?, 1, NULL, ?, ?)", (kind, title, now, now, now, show, json.dumps(data)))
    conn.execute("DELETE FROM screen_items WHERE id <= ?", (cursor.lastrowid - KEEP,))
    return _get(conn, cursor.lastrowid)


def _hide_where(conn, clause, args, now):
    conn.execute(f"UPDATE screen_items SET visible = 0, updated = ? WHERE visible = 1 AND {clause}", (now, *args))


def _expire(conn, now):
    conn.execute("UPDATE screen_items SET visible = 0, updated = until WHERE visible = 1 AND until IS NOT NULL AND until < ?", (now,))


def words(text, most=TITLE_CHARS):
    text = " ".join(str(text or "").split())
    return text if len(text) <= most else text[:most - 3].rstrip() + "..."


def say_ms(say, cps=CPS):
    """How long the overlay holds a beat, the same as marks.js sayMs."""
    n = len(str(say or "").strip())
    if n == 0:
        return 2500
    return round(min(20000, max(1800, n / cps * 1000 + 500)))


def duration(beats, linger):
    """Seconds from a show's first beat until the overlay lets it fade, with its linger."""
    total = 0
    for beat in beats:
        total += WAIT_MS if beat.get("wait") == "click" else say_ms(beat.get("say"))
    return total / 1000 + (linger if linger and linger > 0 else 12)


def _captioned(beat):
    """Whether the desktop writes the beat's line under its marks (presence/marks.js withCaption)."""
    return bool(beat.get("caption") and str(beat.get("say") or "").strip() and beat.get("marks"))


def stays(item):
    """Whether what he points at waits to be closed while his text has its panel: not a spotlight alone, which dims the whole screen,
    and not a step of a walkthrough that a click finishes (presence/marks.js lasting)."""
    return item["kind"] == "pointing" and any(
        beat.get("wait") != "click" and (beat.get("lazy") or _captioned(beat) or any(mark.get("kind") != "spotlight" for mark in beat.get("marks") or [] if isinstance(mark, dict)))
        for beat in item["data"].get("shown") or [])


def _ends(item):
    """When the overlay lets a marks item fade on its own."""
    beats = item["data"].get("shown") or []
    return (item["shown"] or item["updated"]) + duration(beats, max([b.get("linger") or 0 for b in beats] or [0]))


def guess_kind(beat):
    kinds = {m.get("kind") for m in beat.get("marks") or [] if isinstance(m, dict)}
    if "choice" in kinds:
        return "choices"
    if kinds & {"node", "edge"}:
        return "diagram"
    if kinds & {"bar", "note"}:
        return "timeline"
    return "pointing"


def title_of(beat):
    for mark in beat.get("marks") or []:
        if isinstance(mark, dict) and mark.get("kind") == "title" and mark.get("text"):
            return mark["text"]
    return beat.get("say") or ""


def tag(item):
    return {"id": item["id"], "kind": item["kind"], "title": item["title"]}


def observe(event, now=None):
    """A `screen` event on its way out: recorded, and stamped with its item. Never raises; an
    event the store cannot take still goes out as it came."""
    if not isinstance(event, dict) or event.get("kind") != "screen":
        return event
    changed = False
    try:
        with _lock:
            conn = _conn()
            if conn is not None and db._lock.acquire(timeout=1):
                try:
                    changed = _observe(conn, event, time.time() if now is None else now)
                    conn.commit()
                except BaseException:
                    conn.rollback()
                    raise
                finally:
                    db._lock.release()
            elif conn is not None:
                logger.warning("the database stayed busy; a screen event went out unrecorded")
    except Exception:
        logger.exception("could not record a screen event")
    bare(event)
    if changed == "new":
        announce()
    return event


def bare(event):
    """What goes out never carries the arguments a drawing was made from, recorded or not."""
    for key in ("marks", "card"):
        part = event.get(key)
        if isinstance(part, dict) and isinstance(part.get("item"), dict):
            part["item"].pop("source", None)
            if not part["item"].get("id"):
                part.pop("item")


def _observe(conn, event, now):
    marks = event.get("marks")
    if isinstance(marks, dict):
        if marks.get("clear"):
            _hide_where(conn, f"kind IN ({','.join('?' * len(MARKS_KINDS))})", MARKS_KINDS, now)
            return "new"
        return _beat(conn, marks, now)
    card = event.get("card")
    if isinstance(card, dict) and card.get("id"):
        return _card(conn, card, "panel" if event.get("size") == "large" or card.get("sections") else "card", now)
    return False


def _beat(conn, beat, now):
    show = str(beat.get("show") or "")
    if not show:
        return False
    meta = beat.get("item") if isinstance(beat.get("item"), dict) else {}
    kept = {k: beat[k] for k in ("n", "say", "marks", "wait", "caption", "lazy", "keep", "linger") if k in beat}
    again = _number(meta.get("id"))
    item = _get(conn, again) if again else None
    if item is None:
        again = None
        item = _row(conn.execute("SELECT * FROM screen_items WHERE show = ? ORDER BY id DESC LIMIT 1", (show,)).fetchone())
    if item is None:
        kind = meta.get("kind") if meta.get("kind") in MARKS_KINDS else guess_kind(beat)
        item = _create(conn, kind, words(meta.get("title") or title_of(beat)), show, {"beats": []}, now)
    data = item["data"]
    fresh = item["show"] != show or not item["visible"]
    if fresh:
        item["shown"] = now
        data["shown"] = []
    if not again:
        data["beats"] = sorted([b for b in data.get("beats") or [] if b.get("n") != kept.get("n")] + [kept], key=lambda b: b.get("n", 0))
        if meta.get("source") is not None:
            data["source"] = meta["source"]
        if meta.get("title") and not item["title"]:
            item["title"] = words(meta["title"])
    data["shown"] = sorted([b for b in data.get("shown") or [] if b.get("n") != kept.get("n")] + [kept], key=lambda b: b.get("n", 0))
    item.update(show=show, visible=True, updated=now, until=None if textplace.fixed(conn) and stays(item) else _ends(item))
    _save(conn, item)
    _hide_where(conn, f"id != ? AND kind IN ({','.join('?' * len(MARKS_KINDS))})", (item["id"], *MARKS_KINDS), now)
    beat["item"] = tag(item)
    return "new" if fresh else True


def _number(value):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _card(conn, card, kind, now):
    meta = card.get("item") if isinstance(card.get("item"), dict) else {}
    again = _number(meta.get("id"))
    item = _get(conn, again) if again else None
    if item is None:
        row = conn.execute(f"SELECT * FROM screen_items WHERE show = ? AND kind IN ({','.join('?' * len(CARD_KINDS))}) ORDER BY id DESC LIMIT 1",
                           (str(card["id"]), *CARD_KINDS)).fetchone()
        item = _row(row)
    stored = {k: v for k, v in card.items() if k not in ("item", "at")}
    if item is None:
        item = _create(conn, kind, words(card.get("title") or card.get("big") or (card.get("lines") or [""])[0]), str(card["id"]),
                       {"card": stored, "source": meta.get("source")}, now)
    else:
        item["data"]["card"] = stored
        if meta.get("source") is not None:
            item["data"]["source"] = meta["source"]
        item.update(kind=kind, show=str(card["id"]), shown=now)
    ttl = float(card.get("ttl") or 10)
    item.update(visible=True, updated=now, until=now + (max(ttl, PANEL_S) if kind == "panel" else ttl))
    _save(conn, item)
    if kind == "panel":
        _hide_where(conn, "id != ? AND kind = 'panel'", (item["id"],), now)
    else:
        rows = conn.execute("SELECT id, data FROM screen_items WHERE visible = 1 AND kind = 'card' ORDER BY shown DESC, id DESC").fetchall()
        rows = [row for row in rows if (json.loads(row["data"] or "{}").get("card") or {}).get("kind") not in PINNED]
        for row in rows[KEEP_CARDS:]:
            _hide_where(conn, "id = ?", (row["id"],), now)
    card["item"] = tag(item)
    return "new"


def items(history=False, limit=20, now=None):
    """What is up now, newest first; with history, the newest `limit` items whether up or not."""
    conn = _conn()
    if conn is None:
        return []
    now = time.time() if now is None else now
    with _lock, db._lock:
        _expire(conn, now)
        conn.commit()
        if history:
            rows = conn.execute("SELECT * FROM screen_items ORDER BY id DESC LIMIT ?", (int(limit),)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM screen_items WHERE visible = 1 ORDER BY id DESC").fetchall()
    return [summary(_row(row), now) for row in rows]


def summary(item, now=None):
    now = time.time() if now is None else now
    data = item["data"]
    beats = data.get("beats") or []
    out = {"id": item["id"], "kind": item["kind"], "title": item["title"], "visible": item["visible"],
           "created": item["created"], "updated": item["updated"], "shown": item["shown"]}
    if item["visible"] and item["until"]:
        out["left_s"] = max(0, round(item["until"] - now))
    if item["kind"] in MARKS_KINDS:
        out["pieces"] = sum(len(b.get("marks") or []) for b in beats)
    out["editable"] = item["kind"] in EDITABLE
    return out


def get(item_id, now=None):
    """One item in full, payload and source included, or None."""
    conn = _conn()
    if conn is None:
        return None
    now = time.time() if now is None else now
    with _lock, db._lock:
        _expire(conn, now)
        conn.commit()
        try:
            item = _get(conn, item_id)
        except (TypeError, ValueError):
            return None
    if item is None:
        return None
    data = {k: v for k, v in item["data"].items() if k != "shown"}
    return {**summary(item, now), "until": item["until"], "show": item["show"], "data": data}


def kept_card(item_id):
    """The card kept under a number, as it would be drawn again, or {} for a drawing or a number that is not there."""
    try:
        number = int(item_id)
    except (TypeError, ValueError):
        return {}
    with db.read() as conn:
        row = conn.execute("SELECT * FROM screen_items WHERE id = ?", (number,)).fetchone()
    card = _row(row)["data"].get("card") if row else None
    return card if isinstance(card, dict) else {}


class Problem(Exception):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def _need(item_id):
    item = get(item_id)
    if item is None:
        raise Problem(404, f"nothing numbered {item_id} has been on screen")
    return item


def restore_beats(item, seconds, show=None):
    """The beats that draw a marks item again: a drawing comes back whole, every piece a moment
    after the one before, while pointing plays its beats again as they were."""
    show = show or "re" + uuid.uuid4().hex[:10]
    stamp = {"id": item["id"], "kind": item["kind"], "title": item["title"]}
    stored = [b for b in item["data"].get("beats") or [] if isinstance(b, dict)]
    if item["kind"] == "pointing":
        out = []
        for n, beat in enumerate(stored):
            out.append({**{k: v for k, v in beat.items() if k != "linger"}, "show": show, "n": n, "count": len(stored), "item": stamp})
        if out:
            out[-1]["linger"] = seconds
        return out
    pieces = [m for b in stored if not b.get("lazy") for m in b.get("marks") or [] if isinstance(m, dict)]
    chunks = [pieces[i:i + PIECES] for i in range(0, len(pieces), PIECES)] or [[]]
    out = []
    for n, chunk in enumerate(chunks):
        marks = [{**m, "at": i * STAGGER_MS} for i, m in enumerate(chunk)]
        out.append({"show": show, "n": n, "count": len(chunks), "say": "", "marks": marks, "keep": True,
                    "linger": seconds, "item": stamp})
    return out


def _publish(event):
    from ... import events

    events.publish(event)


def show(item_id, seconds=None, publish=None):
    """Draws an item again, the way it last looked. Returns its summary."""
    item = _need(item_id)
    publish = publish or _publish
    seconds = SHOW_S if not seconds or seconds <= 0 else min(float(seconds), MAX_SHOW_S)
    if item["kind"] in MARKS_KINDS:
        beats = restore_beats(item, seconds)
        if beats:
            choices.replaced(beats[0]["show"])
        for beat in beats:
            stamp = beat.pop("item")
            cleaned = pointing.clean_payload(beat)
            if isinstance(cleaned, str):
                raise Problem(400, f"could not draw it again: {cleaned}")
            cleaned["item"] = stamp
            publish({"kind": "screen", "marks": cleaned})
    else:
        card = dict(item["data"].get("card") or {})
        if not card.get("id"):
            raise Problem(400, "that card has nothing kept to show again")
        card["ttl"] = seconds if item["kind"] == "card" else max(float(card.get("ttl") or 0), seconds)
        card["item"] = {"id": item["id"], "kind": item["kind"], "title": item["title"]}
        publish({"kind": "screen", "card": card, "size": "large" if item["kind"] == "panel" else "small"})
    return get(item_id)


def hide(item_id, publish=None, now=None):
    """Takes an item off the screen and keeps it. Returns its summary."""
    item = _need(item_id)
    publish = publish or _publish
    now = time.time() if now is None else now
    if item["visible"]:
        if item["kind"] in MARKS_KINDS:
            publish({"kind": "screen", "marks": {"clear": True}})
        else:
            publish({"kind": "screen", "drop": item["show"]})
        conn = _conn()
        with _lock, db._lock:
            _hide_where(conn, "id = ?", (item["id"],), now)
            conn.commit()
        announce()
    return get(item_id)


def clear(publish=None):
    """Everything he has up comes down. Returns the numbers taken down."""
    gone = [row["id"] for row in items()]
    for item_id in gone:
        hide(item_id, publish)
    return gone


def edit(item_id, beats=None, card=None, source=None, title=None, seconds=None, publish=None, size=None):
    """Swaps an item's payload for a new one and draws it again, so the change is on screen at once.
    beats are cleaned marks beats for a drawing, card a cleaned card for a card."""
    item = _need(item_id)
    if item["kind"] not in EDITABLE:
        raise Problem(400, f"a {item['kind']} cannot be edited; draw it again instead")
    data = item["data"]
    if item["kind"] in MARKS_KINDS:
        if not beats:
            raise Problem(400, "give the new drawing")
        data["beats"] = [{k: b[k] for k in ("n", "say", "marks", "wait", "caption", "lazy", "keep", "linger") if k in b} for b in beats]
    else:
        if not isinstance(card, dict):
            raise Problem(400, "give the new card")
        old = data.get("card") or {}
        data["card"] = {**{k: v for k, v in card.items() if k not in ("item", "at", "size")}, "id": old.get("id") or card.get("id")}
        if size in ("small", "large") or card.get("sections"):
            kind = "panel" if size == "large" or card.get("sections") else "card"
    if source is not None:
        data["source"] = source
    conn = _conn()
    with _lock, db._lock:
        stored = _get(conn, item["id"])
        stored["data"] = data
        if item["kind"] in CARD_KINDS and (size in ("small", "large") or (card or {}).get("sections")):
            stored["kind"] = kind
        stored["title"] = words(title) if title else stored["title"]
        stored["updated"] = time.time()
        _save(conn, stored)
        conn.commit()
    return show(item_id, seconds, publish)


def indicator():
    return str(settings.get(INDICATOR) or "off").lower() in ("on", "true", "1", "yes")


def set_indicator(on):
    settings.set_setting(INDICATOR, "on" if on else "off")
    announce()
    return indicator()


def dock():
    """Where his orb sits: {mode, x, y, at}. mode is follow (beside the cursor) or dock (still in one spot),
    x and y are 0 to 1 across the room the desktop gives it (presence/place.js dockSpot), and `at` is the
    stamp of the last change, which the desktop uses to tell a change made here from one it knows already.
    The desktop keeps which monitor; nothing here names one."""
    try:
        kept = json.loads(str(settings.get(DOCK) or "{}"))
    except ValueError:
        kept = {}
    kept = kept if isinstance(kept, dict) else {}
    x, y = ANCHORS[HOME]
    return {
        "mode": "dock" if kept.get("mode") == "dock" else "follow",
        "x": _share(kept.get("x"), x), "y": _share(kept.get("y"), y),
        "anchor": next((name for name, at in ANCHORS.items() if abs(at[0] - _share(kept.get("x"), x)) < 0.02
                        and abs(at[1] - _share(kept.get("y"), y)) < 0.02), ""),
        "at": float(kept.get("at") or 0.0),
    }


def set_text(mode=None, corner=None, now=None):
    """Beside his orb or in the fixed panel, and in which corner (hub/parts/desktop/textplace.py). What he points at now
    starts to wait for a close with the panel, and goes with it. Raises ValueError on one that does not exist."""
    now = time.time() if now is None else now
    was = textplace.fixed()
    kept = textplace.put(mode, corner)
    conn = _conn()
    fixed = kept["mode"] == "panel"
    if conn is not None and fixed != was:
        with _lock, db._lock:
            _expire(conn, now)
            for row in conn.execute("SELECT * FROM screen_items WHERE visible = 1 AND kind = 'pointing'").fetchall():
                item = _row(row)
                if fixed and stays(item):
                    item["until"] = None
                elif item["until"] is None:
                    item["until"] = max(now, _ends(item))
                _save(conn, item)
            conn.commit()
    announce()
    return kept


def _share(value, default):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        return default
    return max(0.0, min(1.0, float(value)))


def set_dock(mode=None, anchor=None, x=None, y=None):
    """Follow the cursor or sit docked, and where: a named anchor, or x and y. A place alone docks him,
    since a place means nothing while he follows. Raises ValueError, saying what is allowed, on a mode or an
    anchor that does not exist, so a tool can pass the words on."""
    with _lock:
        now = dock()
        mode = str(mode).lower() if mode else ""
        if mode and mode not in ("follow", "dock"):
            raise ValueError("mode is follow or dock")
        if anchor:
            if str(anchor).lower() not in ANCHORS:
                raise ValueError("anchor is one of " + ", ".join(ANCHORS))
            x, y = ANCHORS[str(anchor).lower()]
        if x is not None or y is not None:
            x, y = _share(x, now["x"]), _share(y, now["y"])
            mode = mode or "dock"
        stamp = max(time.time(), now["at"] + 0.001)
        settings.set_setting(DOCK, json.dumps({"mode": mode or now["mode"], "x": now["x"] if x is None else x,
                                               "y": now["y"] if y is None else y, "at": stamp}))
        kept = dock()
    announce()
    return kept


def listing(now=None):
    """What the desktop keeps in onscreen.json: the setting and every item up now, payload included."""
    up = []
    for row in items(now=now):
        full = get(row["id"], now)
        if full is not None:
            up.append(full)
    return {"indicator": indicator(), "dock": dock(), "text": textplace.get(), "items": up}


def announce():
    try:
        from ... import events

        events.publish({"kind": "onscreen", **listing()})
    except Exception:
        logger.exception("could not announce what is on screen")


def note(now=None):
    """The per-turn line on what is up now, or "" when nothing is."""
    try:
        up = items(now=now)
    except Exception:
        return ""
    if not up:
        return ""
    shown = "; ".join(f"#{row['id']} {row['kind']} \"{row['title']}\"" + (f", {row['left_s']} s left" if "left_s" in row else "")
                      for row in up[:6])
    return f"[on his screen from you now: {shown}. on_screen lists, hides, shows again or edits them]"
