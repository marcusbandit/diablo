"""How long the hub's database work takes, on an invented database.

    python -m evals.speed --db /var/tmp/speed.db              seeds it once, then times this checkout
    python -m evals.speed --db /var/tmp/speed.db --hub DIR    times the hub/ of another checkout on a copy

The seed is made by this checkout. Every run works on a copy, so the file stays as it was, and
"open" is what a hub pays on its first start with these rows."""

import argparse
import json
import os
import shutil
import statistics
import sys
import tempfile
import time

TOKEN = "speed-token-0123456789-0123456789"


def timed(work, runs):
    spent = []
    for _ in range(runs):
        start = time.perf_counter()
        work()
        spent.append((time.perf_counter() - start) * 1000)
    return statistics.median(spent)


def main():
    parser = argparse.ArgumentParser(prog="python -m evals.speed")
    parser.add_argument("--db", required=True)
    parser.add_argument("--hub", help="another checkout whose hub/ is timed")
    parser.add_argument("--messages", type=int, default=60_000)
    parser.add_argument("--runs", type=int, default=7)
    parser.add_argument("--only", nargs="+", default=[], help="time only the lines whose name holds one of these")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    folder = tempfile.mkdtemp(prefix="diablo-speed-", dir=os.path.dirname(os.path.abspath(args.db)))
    try:
        with open(os.path.join(folder, "hub.toml"), "w") as handle:
            handle.write(f'hub_token = "{TOKEN}"\n')
        os.environ.update(DIABLO_HUB_CONFIG=os.path.join(folder, "hub.toml"), DIABLO_LOCAL_ENV="/nonexistent/local.env",
                          HOME=folder, DIABLO_FLEET="hubbox hub t3; deskbox desktop t3", DIABLO_SPEECH_CACHE="off",
                          DIABLO_KEYRING="off", DIABLO_CLAUDE_USAGE="off")
        from evals.speed import seed

        if args.hub:
            sys.path.insert(0, os.path.abspath(args.hub))
        from hub import db

        if not os.path.exists(args.db):
            db.init(args.db + ".part")
            seed.fill(db._conn, args.messages)
            db._conn.close()
            os.replace(args.db + ".part", args.db)
        copy = os.path.join(folder, "diablo.db")
        shutil.copyfile(args.db, copy)
        measured = measure(db, copy, args.runs, args.only)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    if args.json:
        print(json.dumps(measured))
        return
    for name, ms in measured.items():
        print(f"{name:44} {ms:10.2f} ms")


def measure(db, path, runs, only=()):
    found = {}
    start = time.perf_counter()
    db.init(path)
    found["open, first start with these rows"] = (time.perf_counter() - start) * 1000
    db._conn.close()
    found["open, every start after"] = timed(lambda: db.init(path), 3)
    db.set_setting("threads.migrated", "done")

    from fastapi.testclient import TestClient

    from hub import server

    client = TestClient(server.app)
    newest = db.max_ids()[0]
    now = time.time()
    meta = db.get_message(newest)["meta"]

    def get(route):
        answer = client.get(route, headers={"X-Diablo-Token": TOKEN})
        assert answer.status_code == 200, f"{route}: {answer.status_code}"

    while hasattr(db, "link_messages") and db.link_messages():
        pass
    work = {
        "a line's client id": lambda: db.by_client_id("c-new", "diablo"),
        "the reply to a client id": lambda: db.reply_by_client_id("c-new"),
        "messages of the last hour": lambda: db.messages_since(now - 3600),
        "messages of the last 60 days, newest 500": lambda: db.messages_since(now - 60 * 86400),
        "a web chat's lines": lambda: db.chat_messages("chat5"),
        "one topic's newest lines": lambda: db.thread_messages("t-0300"),
        "store one line": lambda: db.add_message("voice", "assistant", "The lamp is on.", {**meta, "client_id": "c-stored"}),
        "usage, 90 days of totals": lambda: (db.usage_totals(now - 90 * 86400), db.usage_days(now - 90 * 86400),
                                             db.usage_models(now - 90 * 86400)),
    }
    for route in ("/v1/history", "/v1/history?channel=phone", "/v1/history?q=zqxjkw", "/v1/history?q=kitchen%20lamp", "/v1/search?q=zqxjkw",
                  "/v1/search?q=kitchen", "/v1/threads", "/v1/sections/diablo/messages"):
        work["GET " + route] = lambda route=route: get(route)
    work["a standby's minute, 30 changed rows"] = standby_minute(db, path)
    for name, act in work.items():
        if only and not any(part in name for part in only):
            continue
        act()
        found[name] = timed(act, runs)
    return found


def standby_minute(db, path):
    """What the main hub does for its standby after a minute of small writes."""
    copy = path + ".copy"
    try:
        from hub import changes
    except ImportError:
        changes = None
    else:
        changes.ensure()

    def minute():
        after = changes.cursor() if changes else None
        for n in range(30):
            db.set_setting(f"state.item{n}", str(time.time()))
        if changes:
            assert changes.delta(*after)["lines"]
            return
        db.snapshot_to(copy)
        os.unlink(copy)

    return minute


if __name__ == "__main__":
    main()
