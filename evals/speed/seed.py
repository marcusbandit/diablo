"""An invented hub database of a given size: messages, tool steps, health rows and paid calls, no real line in it."""

import json
import random
import time

WORDS = ("lamp kitchen meeting train coffee report window budget garden release branch parser battery music lesson coat"
         " river ticket invoice schedule planet orange silver bridge folder engine paper signal morning evening tomorrow"
         " please check when where should would think about after before again never always maybe settle merge deploy test"
         " login screen phone watch desk code file thread lænestol køkken æble").split()
SECTIONS = ["diablo"] * 70 + ["workout", "projects", "home", "mail", "meals", "japanese", "calendar", "taste"] * 3 + [None] * 6
SOURCES = ("voice", "fleet", "phone", "telegram", "desktop", "api")
SERVICES = ("openrouter", "fireworks", "groq", "cartesia", "fish")
DAY = 86400


def fill(conn, messages=60_000, now=None):
    """Writes the rows into an open hub database; steps, health rows and calls grow with messages."""
    rng = random.Random(7)
    now = time.time() if now is None else now
    start = now - 300 * DAY

    def words(count):
        return " ".join(rng.choice(WORDS) for _ in range(count))

    threads = [f"t-{n:04d}" for n in range(400)]
    conn.executemany(
        "INSERT INTO threads (id, title, descriptor, created, last_active, state) VALUES (?, ?, ?, ?, ?, ?)",
        [(t, words(4), words(20), start + n * 3600, now - (400 - n) * 50_000, "open" if n > 250 else "archived")
         for n, t in enumerate(threads)])
    rows = []
    for n in range(messages // 2):
        ts = start + (now - start - 60) * n / (messages // 2)
        source, section = rng.choice(SOURCES), rng.choice(SECTIONS)
        shared = {"client_id": f"c{n:08d}", "persona": "milim" if rng.random() < .15 else "diablo",
                  "threads": [rng.choice(threads)] if rng.random() < .8 else []}
        if section:
            shared["section"] = section
        if source == "api":
            shared["chat"] = f"chat{n % 300}"
        his = {**shared, "origin": {"client": "ears", "device": "deskbox", "window": words(6), "at": ts}}
        if rng.random() < .01:
            his["superseded_by"] = n * 2 + 3
        reply = {**shared, "backend": "claude", "did": words(8), "steps": [words(5) for _ in range(rng.randint(0, 8))],
                 "timing": {"brain_ms": 4211, "jev_ms": 301, "tools": 3}, "aloud": {"state": "all", "at": ts}}
        if rng.random() < .12:
            reply["objects"] = [{"kind": "table", "title": words(4), "rows": [[words(3), words(3)] for _ in range(25)]}]
        text = words(rng.randint(15, 160))
        rows.append((ts, source, "user", words(rng.randint(4, 40)), json.dumps(his), None))
        rows.append((ts + 5, source, "assistant", text, json.dumps(reply), "[calm] " + text if source == "voice" else None))
    conn.executemany("INSERT INTO messages (ts, source, role, text, meta, expressive) VALUES (?, ?, ?, ?, ?, ?)", rows)
    steps = []
    calls = messages * 7 // 12
    for n in range(calls):
        ts = now - 90 * DAY * (1 - n / calls)
        steps.append((ts, f"s{n // 200}", "diablo", f"call{n}", "call", "Bash", words(20)))
        steps.append((ts, f"s{n // 200}", "diablo", f"call{n}", "result", "Bash", words(rng.choice((20, 60, 150, 400)))))
    conn.executemany("INSERT INTO steps (ts, session, persona, call, kind, tool, text) VALUES (?, ?, ?, ?, ?, ?, ?)", steps)
    beats = messages * 3 // 2
    conn.executemany(
        "INSERT INTO health_records (id, kind, start, \"end\", off, origin, data, received) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [(f"h{n}", ("steps", "heart_rate", "calories", "distance")[n % 4], now - 200 * DAY + n * 200,
          now - 200 * DAY + n * 200 + 180, 3600, "watch", json.dumps({"count": n % 90, "bpm": 60 + n % 80}), now)
         for n in range(beats)])
    conn.executemany(
        "INSERT INTO usage_calls (ts, service, model, unit, units, tokens_in, tokens_out, cost, origin, ok)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [(now - 90 * DAY * (1 - n / messages), rng.choice(SERVICES), f"m{n % 7}", "tokens", 100, 1000, 100, .001, "jev", 1)
         for n in range(messages)])
    conn.commit()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
