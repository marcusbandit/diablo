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

from . import db, events, owner, personas, sections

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
    "api": "In web chat",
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
        "persona": personas.owner(fact["tags"]),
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
    and the reasons a person can give when letting a fact go. `limit` caps each stage's list;
    `count` is every match in it."""
    q = " ".join(str(q or "").split()) or None
    cap = clamp(limit) if limit is not None else None
    found = db.get_facts(q=q, limit=None, scope="all")
    counts = db.fact_counts()
    groups = []
    for stage in ORDER:
        facts = _order([f for f in found if f["stage"] == stage], stage)
        groups.append({"stage": stage, "label": STAGE[stage], "count": len(facts),
                       "facts": [public(f) for f in facts[:cap]]})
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
        "channel_label": CHANNEL.get(channel) or (f"In {channel.capitalize()}" if channel else ""),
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
    page = view(q, None)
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


TOOLS = owner.fill_all([
    {
        "name": "save_fact",
        "description": "Save a lasting fact about {owner}, his setup, or his preferences. Facts about him are shared by Diablo and Milim; a fact about you alone goes in your own memory with shared false.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "The fact to remember."},
                "tags": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Short topic tags.",
                },
                "shared": {
                    "type": "boolean",
                    "description": "false for a fact about you alone: your own promises, your running jokes, how he wants your voice in particular. Left out, the fact is shared, as every fact about him should be.",
                },
            },
            "required": ["text", "tags"],
        },
    },
    {
        "name": "recall_facts",
        "description": "Look up saved facts by keyword. Each comes back as [id] text, then how sure you are of it.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Keyword to search for."}
            },
            "required": ["query"],
        },
    },
    {
        "name": "forget_fact",
        "description": "Let go of a saved fact when {owner} says it is wrong or no longer true, or asks you to forget it. Find its id with recall_facts first. It stays on his Memory page under Let go, where he can bring it back.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "integer", "description": "The fact's id from recall_facts."},
                "reason": {"type": "string", "enum": ["stale", "contradicted"], "description": "stale: it was true and no longer is. contradicted: it was never true."},
            },
            "required": ["id", "reason"],
        },
    },
    {
        "name": "confirm_fact",
        "description": "Mark a saved fact as confirmed when {owner} says it is right, or bring one he let go back. Find its id with recall_facts first.",
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "integer", "description": "The fact's id from recall_facts."}},
            "required": ["id"],
        },
    },
])


def apply(action, fact_id=None, text=None, tags=(), source=None, reason=None):
    """One change to his memory straight to the database, and the event that tells the apps.
    Answers the fact, or None for an unknown id."""
    if action == "save":
        fact, change = db.get_fact(db.state_fact(text, list(tags), source=source)), "confirmed"
    elif action == "forget":
        fact, change = db.let_go(fact_id, reason), "let_go"
    else:
        fact, change = db.confirm_fact(fact_id), "confirmed"
    if fact is not None:
        events.publish({"kind": "memory", "change": change, "id": fact["id"]})
    return fact


class Refused(Exception):
    pass


def recalled(fact, persona):
    own = " (your own)" if personas.owner(fact["tags"]) == personas.of(persona) else ""
    return f"[{fact['id']}] {fact['text']} ({STAGE[fact['stage']].lower()}){own}"


def tool(name, arguments, source=None, write=None, persona=None):
    """The brain's memory tools. `write` makes the change, through the hub when the caller runs
    beside it; by default straight to the database. persona is whose brain calls: recall_facts
    reads the shared layer and her own facts, and save_fact lands in her own store unless the
    fact is shared (hub/personas.py)."""
    write = write or apply
    arguments = arguments if isinstance(arguments, dict) else {}
    if name == "recall_facts":
        facts = db.get_facts(q=arguments.get("query") or None, persona=personas.of(persona))
        if not facts:
            return "no matching facts"
        return "\n".join(recalled(fact, persona) for fact in facts)
    try:
        if name == "save_fact":
            text = " ".join(str(arguments.get("text") or "").split())
            if not text:
                return "nothing to save"
            tags = arguments.get("tags")
            tags = [str(t) for t in tags if str(t).strip()] if isinstance(tags, list) else []
            shared = arguments.get("shared")
            tags = personas.save_tags(tags, persona, shared if isinstance(shared, bool) else None)
            stored = write("save", text=text, tags=tags, source=source)
            kept = db.get_fact(stored["id"]) if isinstance(stored, dict) and stored.get("id") else None
            kept_tags = kept["tags"] if kept is not None else tags
            return "fact saved" if personas.owner(kept_tags) is None else "fact saved in your own memory"
        try:
            fact_id = int(arguments.get("id"))
        except (TypeError, ValueError):
            return "give the fact's id from recall_facts"
        if name == "forget_fact":
            reason = arguments.get("reason") if arguments.get("reason") in PICKED else "stale"
            fact = write("forget", fact_id, reason=reason)
        else:
            fact = write("confirm", fact_id)
    except Refused as refused:
        return f"the hub refused that: {refused}"
    if fact is None:
        return f"no fact {fact_id}"
    return f"{'let go' if name == 'forget_fact' else 'confirmed'}: {fact['text']}"


def call(name, arguments, ctx):
    return tool(name, arguments, source=ctx.message, write=ctx.write_fact, persona=ctx.persona)
