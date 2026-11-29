"""What Diablo remembers, the way every client shows it: his facts grouped by how sure he is,
where each one came from, and the Markdown export. The hub owns all of it, so the app, the web,
the desktop cards and his own voice read the same words from the same endpoints.

    mentioned   the memory pass heard it once: a guess until it is heard again or confirmed
    learned     heard twice or more
    confirmed   he was told outright: save_fact in a turn, typed in an app, confirmed or edited
    let_go      archived with a reason, kept so it can be brought back; never in his turns

The stage itself is worked out in db.stage from the fact's marks.
"""

import datetime

from . import db

ORDER = ("mentioned", "learned", "confirmed", "let_go")
LIMIT = 500
MAX_LIMIT = 2000
QUOTE_CHARS = 600

STAGE = {
    "mentioned": "Mentioned once",
    "learned": "Learned",
    "confirmed": "Confirmed",
    "let_go": "Let go",
}
REASON = {
    "replaced": "Replaced",
    "stale": "No longer true",
    "contradicted": "Never true",
}
# The reasons a person picks when they let a fact go; replaced is the memory pass's own.
PICKED = ("stale", "contradicted")
WHO = {"user": "You", "assistant": "Diablo"}
CHANNEL = {
    "telegram": "On Telegram",
    "phone": "In the app",
    "web": "In the browser",
    "desktop": "On the desktop",
    "voice": "Out loud",
    "fleet": "In the fleet app",
    "schedule": "A scheduled task",
    "api": "In a web chat",
}
EXPORT_TITLE = "What Diablo knows"
EXPORT_DATE = "Exported {date}"


def heard_line(heard):
    return "Heard once" if heard <= 1 else f"Heard {heard} times"


def about(fact):
    """How he came to hold it, in a few words a client shows beside the date."""
    if fact["stage"] == "let_go":
        return REASON.get(fact.get("reason") or "", STAGE["let_go"])
    if fact.get("edited"):
        return "You wrote this"
    if fact["stage"] == "confirmed":
        return "You told me"
    return heard_line(fact["heard"])


def public(fact):
    """A fact as every client gets it."""
    return {
        "id": fact["id"],
        "text": fact["text"],
        "tags": fact["tags"],
        "stage": fact["stage"],
        "stage_label": STAGE[fact["stage"]],
        "about": about(fact),
        "heard": fact["heard"],
        "told": fact["stated"],
        "ts": fact["ts"],
        "edited": fact.get("edited"),
        "let_go": fact.get("let_go"),
        "reason": fact.get("reason"),
        "reason_label": REASON.get(fact.get("reason") or ""),
        "replaced_by": fact.get("replaced_by"),
        "sources": fact["sources"],
    }


def _order(facts, stage):
    key = (lambda f: f.get("let_go") or 0) if stage == "let_go" else (lambda f: f["ts"] or 0)
    return sorted(facts, key=key, reverse=True)


def clamp(limit):
    try:
        return max(1, min(MAX_LIMIT, int(limit)))
    except (TypeError, ValueError):
        return LIMIT


def view(q=None, limit=LIMIT):
    """The memory page: every stage in order with its matches, the counts over everything he holds,
    and the reasons a person can give when letting a fact go."""
    q = " ".join(str(q or "").split()) or None
    found = db.get_facts(q=q, limit=clamp(limit), scope="all")
    counts = db.fact_counts()
    groups = []
    for stage in ORDER:
        facts = _order([f for f in found if f["stage"] == stage], stage)
        groups.append({"stage": stage, "label": STAGE[stage], "count": len(facts), "facts": [public(f) for f in facts]})
    return {
        "q": q or "",
        "total": sum(counts[s] for s in ORDER if s != "let_go"),
        "counts": counts,
        "groups": groups,
        "reasons": reasons(),
    }


def reasons():
    return [{"id": r, "label": REASON[r]} for r in PICKED]


def source_of(message):
    """One line a fact came from, and where it lives: a section a client can open it in, or none."""
    from . import sections

    meta = message.get("meta") or {}
    section = meta.get("section")
    if not section and not meta.get("chat") and message.get("source") in db.MAIN_SOURCES:
        section = sections.MAIN_ID
    channel = str(message.get("source") or "")
    return {
        "id": message["id"],
        "ts": message["ts"],
        "role": message["role"],
        "who": WHO.get(message["role"], ""),
        "channel": channel,
        "channel_label": CHANNEL.get(channel, ""),
        "section": section or None,
        "text": str(message.get("text") or "")[:QUOTE_CHARS],
    }


def detail(fact_id):
    """One fact with the lines it came from, newest first, and what it replaced or was replaced by."""
    fact = db.get_fact(fact_id)
    if fact is None:
        return None
    out = public(fact)
    out["sources"] = [source_of(m) for m in reversed(db.messages_by_id(fact["sources"]))]
    newer = db.get_fact(fact["replaced_by"]) if fact.get("replaced_by") else None
    out["replacement"] = {"id": newer["id"], "text": newer["text"]} if newer else None
    out["replaces"] = [{"id": f["id"], "text": f["text"]} for f in db.facts_replaced_by(fact_id)]
    return out


def export(q=None, now=None):
    """Everything he knows as Markdown, every stage under its own heading."""
    page = view(q, MAX_LIMIT)
    date = datetime.datetime.fromtimestamp(now or datetime.datetime.now().timestamp()).strftime("%Y-%m-%d")
    lines = [f"# {EXPORT_TITLE}", "", EXPORT_DATE.format(date=date)]
    count = 0
    for group in page["groups"]:
        if not group["facts"]:
            continue
        lines += ["", f"## {group['label']}", ""]
        for fact in group["facts"]:
            text = " ".join(fact["text"].split())
            extra = fact["reason_label"] if group["stage"] == "let_go" else (
                heard_line(fact["heard"]) if group["stage"] == "learned" else "")
            lines.append(f"- {text}" + (f" ({extra.lower()})" if extra else ""))
            count += 1
    return {"markdown": "\n".join(lines) + "\n", "filename": f"diablo-memory-{date}.md", "count": count}
