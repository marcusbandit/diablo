"""What a box needs to be Diablo while the hub cannot be reached: one system prompt for the local
model in the core (docs/local-brain.md), built here from the same parts his own session reads, the
opening and his character from the charter, the owner's Character page words, PERSONA.md, the facts
both personas share, the rolling conversation and the names of his skills.

Clients fetch it with the machine token while the hub answers and keep it on the box; the core
starts an offline session from its prompt. Nothing that looks like a secret goes in."""

import datetime
import re
import time

from . import charter, db, persona, personas, rolling, skillbook

VERSION = 1
PROMPT_CHARS = 24000
MIN_CHARS = 4000
MAX_CHARS = 120000
FACT_CHARS = 300
CONVERSATION_CHARS = 5000
SKILLS = 30

SECRET = re.compile(
    r"pass(word|phrase|code)|pin ?code|\bpin is\b|\b(api|access|auth|bearer|hub|bot) ?token|api[ _-]?key|secret (key|code)"
    r"|private key|ssh-(rsa|ed25519)|\bsk-[A-Za-z0-9]"
    r"|\b(?=[A-Za-z0-9+_-]*\d)(?=[A-Za-z0-9+_-]*[A-Za-z])[A-Za-z0-9+_-]{32,}",
    re.IGNORECASE,
)

OFFLINE = """# Offline

Right now you run on a model on {host}, because the hub could not be reached. You have this box and its tools: run_shell, read_file, write_file and edit_file. The house tools are out of reach until the hub answers again: lights, reminders, mail, meals, health, T3 threads, task cards, saving facts and the other persona. When he asks for one of those, say in one line that you are offline and it waits for the hub; never pretend it is done. What you know below was copied from the hub at {made}; anything newer you do not know. This is a typed chat on his desktop, so write for reading and keep it short."""

FACTS_HEAD = "# What you know about him\n\nFacts from your shared memory, the ones he told you outright first, then the newest:"
SKILLS_HEAD = "# Your skills\n\nThe skills you have at the hub, by name, for when he asks what you can do:"


def secret(text):
    return bool(SECRET.search(str(text or "")))


def clip(text, limit):
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[:limit - 3].rstrip() + "..."


def stamp(made):
    return datetime.datetime.fromtimestamp(made).strftime("%Y-%m-%d %H:%M")


def facts(who=None):
    """Every fact this persona reads with nothing secret in it: confirmed first, then the newest."""
    kept = [f for f in db.get_facts(limit=None, persona=personas.of(who)) if not secret(f["text"])]
    told = [f for f in kept if f["stage"] == "confirmed"]
    rest = [f for f in kept if f["stage"] != "confirmed"]
    return told + rest


def skills():
    return [{"name": s["name"], "description": clip(s["description"], 200)} for s in skillbook.listing()][:SKILLS]


def conversation(who=None, now=None):
    try:
        text = rolling.block(now=now, max_chars=CONVERSATION_CHARS, persona=personas.of(who))
    except Exception:
        return ""
    if not text:
        return ""
    kept = "\n".join(line for line in text.split("\n") if not secret(line))
    return "# The conversation so far\n\n" + kept


def opening(who=None):
    if personas.of(who) == personas.MILIM:
        return charter.MILIM_OPENING
    return charter.OPENING


def fit(head, facts, tail, budget):
    """(text, facts kept): head, the facts that fit and tail, joined within the budget. Facts give way
    from the oldest; when head and tail alone are over it, the tail goes last part first, then the
    whole is cut."""
    head = "\n\n".join(p for p in head if p)
    tail = [p for p in tail if p]
    while tail and len(head) + len("\n\n".join(tail)) + 2 > budget:
        tail.pop()
    end = "\n\n".join(tail)
    room = budget - len(head) - len(end) - len(FACTS_HEAD) - 8
    kept, used = [], 0
    for line in (f"- {clip(f, FACT_CHARS)}" for f in facts):
        if used + len(line) + 1 > room:
            break
        kept.append(line)
        used += len(line) + 1
    middle = FACTS_HEAD + "\n" + "\n".join(kept) if kept else ""
    return "\n\n".join(p for p in (head, middle, end) if p)[:budget], len(kept)


def snapshot(who=None, chars=PROMPT_CHARS, host="", now=None):
    """The offline snapshot, for a client to keep on its box. prompt is the whole of him for a chat
    while the hub is away: character, facts, the conversation so far and his skills. local is who he
    is and what he knows about the owner, and nothing of the fleet's conversation, for work on one box
    (the core's terminal sessions, the Neovim panel)."""
    now = time.time() if now is None else now
    budget = max(MIN_CHARS, min(MAX_CHARS, int(chars or PROMPT_CHARS)))
    found = [f["text"] for f in facts(who)]
    listed = skills()
    identity = [opening(who), charter.character_section(who),
                persona.persona_text() if personas.of(who) == personas.DIABLO else ""]
    away = OFFLINE.format(host=host or "this box", made=stamp(now))
    listing = SKILLS_HEAD + "\n" + "\n".join(f"- {s['name']}: {s['description']}" for s in listed) if listed else ""
    text, told = fit(identity + [away], found, [conversation(who, now), listing], budget)
    local, _ = fit(identity, found, [], budget)
    return {
        "version": VERSION,
        "made": now,
        "persona": personas.of(who),
        "name": personas.name(who),
        "facts": told,
        "skills": len(listed),
        "chars": len(text),
        "prompt": text,
        "local": local,
    }
