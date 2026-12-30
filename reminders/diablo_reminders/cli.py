"""remind: add, list and cancel Diablo's reminders, and run the scheduler.

  remind add 2026-11-08T13:00 "Time to go home and make dinner"
  remind add 08:30 "Stand up" --repeat weekdays
  remind add +20m "Check the oven"
  remind add 14:00 "Water the plants" --repeat daily --home-only
  remind home 3 on      only when he is home, or off again
  remind only 3 --awake off --late 60     what has to hold before it goes out
  remind why 3          what it is for, and why it came or comes when it does
  remind move 3 01:00 --because "the first was late"     this one time only, the series stays
  remind did 3          he has done it: leaves out the one still to come today
  remind add now "Sort the notes" --task --repeat "cron 0 9 * * 1-5"
  remind list [--all]
  remind edit 3 --due 08:00 --text "Water the plants"
  remind pause 3        and resume 3
  remind now 3          one run at once, the series goes on as before
  remind cancel 3
  remind when 08:00 --repeat weekdays     the next times that would give, nothing is set
  remind overview     every schedule and what came due lately, as the hub reads it
  remind run          the scheduler loop, run by diablo-reminders.service
"""

import argparse
import json
import logging
import sys
from datetime import datetime, timezone

from . import conditions, purpose, schedule
from .store import Store, now_utc, run_id


def _view(row, store, now):
    view = {
        "id": row["id"],
        "text": row["text"],
        "status": row["status"],
        "recurrence": row["recurrence"],
        "repeats": schedule.describe_recurrence(row["recurrence"], schedule.parse_wall(row["anchor_local"])),
        "next_local": row["next_local"],
        "next_due": row["next_due"],
        "next_due_utc": None,
        "next": None,
        "next_words": None,
        "timezone": row["tz"],
        "kind": row["kind"],
        "home_only": bool(row["home_only"]),
        "conditions": conditions.read(row),
        "did_at": row["did_at"],
        "purpose": purpose.read(row),
        "plan": purpose.plan(row),
        "anchor_local": row["anchor_local"],
        "source": row["source"],
        "created_at": row["created_at"],
        "options": json.loads(row["options"] or "{}"),
    }
    if row["next_local"] and row["next_due"] is not None:
        wall = schedule.parse_wall(row["next_local"])
        view["next"] = schedule.describe(wall, now)
        view["next_words"] = schedule.coming(wall, now)
        view["next_due_utc"] = datetime.fromtimestamp(row["next_due"], timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    last = store.last_delivery(row["id"])
    if last:
        view["last_delivery"] = {
            "due_local": last["due_local"],
            "status": last["status"],
            "late": bool(last["late"]),
            "attempts": last["attempts"],
            "error": last["last_error"],
            "due_at": last["due_at"],
            "plan": purpose.plan(last),
        }
    return view


def _home(view):
    last = view.get("last_delivery") or {}
    waits = last.get("status") in ("pending", "sending")
    if not view["home_only"]:
        return ", waits until he is home" if waits and purpose.at_home(view["purpose"], view["conditions"]) else ""
    return ", only when he is home" + (f" (the one from {last['due_local'].replace('T', ' ')} waits until then)" if waits else "")


def _moved(plan):
    """Where an occurrence was moved from and why, or ""."""
    if not plan:
        return ""
    own = schedule.to_wall(datetime.fromtimestamp(plan["slot"], timezone.utc))
    return f", moved from {own:%H:%M} because {plan.get('why') or 'it fits better'}"


NOUNS = {"remind": "Reminder", "task": "Task", "message": "Message"}


def _line(view):
    if view["status"] in ("active", "paused"):
        kind = "" if view.get("kind") == "remind" else f"{view['kind']}, "
        repeat = "" if view["recurrence"] == "none" else view["repeats"]
        when = ", ".join(part for part in ("paused" if view["status"] == "paused" else view["next"], repeat) if part)
        return f"#{view['id']} {kind}{when}{_moved(view['plan'])}{_home(view)}: {view['text']}"
    last = view.get("last_delivery") or {}
    detail = view["status"]
    if last:
        detail += f", last delivery {last['status']}"
        if last.get("late"):
            detail += " late"
        detail += _moved(last.get("plan"))
    return f"#{view['id']} {detail}{_home(view)}: {view['text']}"


def _first(due, recurrence, now):
    """The first time from the due argument. "now" is for a cadence that brings its own times."""
    repeats = schedule.normalize_recurrence(recurrence)
    if str(due).strip().lower() != "now":
        return schedule.parse_due(due, now)
    if repeats == "none":
        raise ValueError("a single one needs a time")
    return schedule.to_wall(now).replace(second=0, microsecond=0)


def _set_for(row, now):
    if not row["next_local"]:
        return "to run only when you say so"
    return f"set for {schedule.describe(schedule.parse_wall(row['next_local']), now, with_year=True)} ({row['tz']} time)"


def _conditions(args):
    """The conditions named on the command line."""
    given = {name: getattr(args, name) == "on" for name in conditions.SWITCHES if getattr(args, name, None)}
    return {**given, **({"late": args.late} if args.late is not None else {})}


def _holds(found):
    """The conditions in words, the ones that are off left out."""
    words = {"awake": "when he is awake", "home": "when he is home", "done": "unless he has done it"}
    late = {conditions.AUTO: "while it still makes sense", conditions.NEVER: "however late"}
    return ", ".join([words[name] for name in conditions.SWITCHES if found.get(name)]
                     + [late.get(found["late"], f"within {found['late']} minutes")]) if found else "on time, whatever he does"


def cmd_only(args, store, now):
    changes = _conditions(args)
    row = store.set_conditions(args.id, changes, now=now) if changes else store.get(args.id)
    if row is None:
        raise ValueError(f"there is no reminder #{args.id}")
    view = _view(row, store, now)
    return view, f"#{args.id} comes {_holds(view['conditions'])}: {row['text']}"


def cmd_why(args, store, now):
    given = {"why": args.goal} if args.goal else args.set
    row = store.set_purpose(args.id, given, now=now) if given else store.get(args.id)
    if row is None:
        raise ValueError(f"there is no reminder #{args.id}")
    view = _view(row, store, now)
    last = view.get("last_delivery") or {}
    came = [f"This time{_moved(view['plan'])}"] if view["plan"] else []
    came += [f"The last one, {last['due_local'].replace('T', ' ')}{_moved(last['plan'])}"] if last.get("plan") else []
    return view, "\n".join([view["text"], purpose.in_words(view["purpose"]), *came])


def cmd_move(args, store, now):
    at = float(args.due[1:]) if args.due.startswith("@") else schedule.epoch(schedule.parse_due(args.due, now))
    view = _view(store.move(args.id, at, args.because, slot=args.slot, now=now), store, now)
    return view, f"Moved. {_line(view)}"


def cmd_did(args, store, now):
    row, left_out = store.did(args.id, now=now)
    view = _view(row, store, now)
    if not left_out:
        return view, f"Nothing of #{args.id} was still to come today. {_line(view)}"
    following = f", next {view['next']}" if view["next"] else ""
    return view, f"Reminder #{args.id} is done{following}: {row['text']}"


def cmd_add(args, store, now):
    row = store.add(" ".join(args.text), _first(args.due, args.repeat, now), args.repeat, source=args.source, now=now,
                    kind="task" if args.task else "message" if args.message else "remind", home_only=args.home_only,
                    options=args.options, conditions=_conditions(args),
                    purpose=args.purpose or ({"why": args.why} if args.why else None))
    view = _view(row, store, now)
    repeat = "once" if row["recurrence"] == "none" else view["repeats"]
    message = f"{NOUNS[row['kind']]} #{row['id']} {_set_for(row, now)}, {repeat}{_home(view)}: {row['text']}"
    return view, message


def cmd_when(args, store, now):
    """What a time and a cadence come to, for the hub to show before anything is set."""
    row = None if args.id is None else store.get(args.id)
    if args.id is not None and row is None:
        raise ValueError(f"no reminder #{args.id}")
    recurrence = schedule.normalize_recurrence(args.repeat or (row["recurrence"] if row else "none"))
    if row:
        wall = store.moved(row, args.due, recurrence, now)
    elif args.due is None:
        raise ValueError("it needs a time")
    else:
        wall = _first(args.due, recurrence, now)
    recurrence, anchor, walls = store.coming(wall, recurrence, now, max(1, min(args.count, 20)))
    view = {"recurrence": recurrence, "repeats": schedule.describe_recurrence(recurrence, anchor), "timezone": schedule.TZ_NAME,
            "time": schedule.format_wall(anchor),
            "next": [schedule.to_utc(wall).strftime("%Y-%m-%dT%H:%M:%SZ") for wall in walls],
            "words": schedule.coming(walls[0], now) if walls else ""}
    return view, "\n".join(schedule.describe(wall, now) for wall in walls) or "Only when you say so."


def cmd_edit(args, store, now):
    given = {"text": args.text, "due": args.due, "recurrence": args.repeat, "options": args.options}
    if all(value is None for value in given.values()):
        raise ValueError("say what to change: --text, --due, --repeat or --options")
    if args.due is not None and args.due.strip().lower() == "now":
        given["due"] = schedule.format_wall(_first("now", args.repeat or (store.get(args.id) or {}).get("recurrence"), now))
    view = _view(store.edit(args.id, now=now, **given), store, now)
    return view, f"Changed. {_line(view)}"


def cmd_pause(args, store, now):
    view = _view(store.pause(args.id, now=now), store, now)
    return view, f"{NOUNS[view['kind']]} #{args.id} is paused: {view['text']}"


def cmd_resume(args, store, now):
    view = _view(store.resume(args.id, now=now), store, now)
    return view, f"On again. {_line(view)}"


def cmd_now(args, store, now):
    view = _view(store.run_now(args.id, now=now), store, now)
    return view, f"{NOUNS[view['kind']]} #{args.id} runs now: {view['text']}"


def cmd_overview(args, store, now):
    """Every schedule that can still run, and what came due lately with what became of it."""
    schedules = [_view(row, store, now) for row in store.list(paused=True)]
    runs = [{
        "client_id": run_id(row), "schedule": row["reminder_id"], "kind": row["kind"], "text": row["text"], "recurrence": row["recurrence"],
        "options": json.loads(row["options"] or "{}"), "due_at": row["due_at"], "claimed_at": row["claimed_at"], "sent_at": row["sent_at"],
        "status": row["status"], "stale": bool(row["stale"]), "late": bool(row["late"]), "manual": bool(row["manual"]), "missed": row["missed"],
        "attempts": row["attempts"], "next_attempt_at": row["next_attempt_at"], "error": row["last_error"],
    } for row in store.runs(now.timestamp() - args.days * 86400, args.limit)]
    return {"schedules": schedules, "runs": runs, "timezone": schedule.TZ_NAME}, "\n".join(_line(view) for view in schedules) or "Nothing is set."


def cmd_list(args, store, now):
    views = [_view(row, store, now) for row in store.list(include_past=args.all, paused=args.paused)]
    if not views:
        return views, "No reminders are set." if not args.all else "No reminders, past or present."
    return views, "\n".join(_line(view) for view in views)


def cmd_cancel(args, store, now):
    before = store.get(args.id)
    if before is None:
        raise ValueError(f"there is no reminder #{args.id}")
    waited = store.waits(args.id)
    row = store.cancel(args.id, now=now)
    view = _view(row, store, now)
    if before["status"] not in ("active", "paused", "broken") and not waited:
        return view, f"Reminder #{args.id} was already {before['status']}: {row['text']}"
    return view, f"Reminder #{args.id} cancelled: {row['text']}"


def cmd_home(args, store, now):
    row = store.set_home_only(args.id, args.state == "on", now=now)
    if row is None:
        raise ValueError(f"there is no reminder #{args.id}")
    view = _view(row, store, now)
    how = "comes only when he is home" if row["home_only"] else "comes wherever he is"
    return view, f"Reminder #{args.id} now {how}. {_line(view)}"


def _condition_options(command):
    command.add_argument("--awake", choices=("on", "off"), help="only while he is awake; off for one that may wake him")
    command.add_argument("--done", choices=("on", "off"), help="not when he has done it already")
    command.add_argument("--late", help="auto, never, or how many minutes after its time it may still come")


def parser():
    top = argparse.ArgumentParser(prog="remind", description="Diablo's durable reminders.")
    top.add_argument("--db", help="reminders database (default $REMIND_DB or ~/.local/state/diablo/reminders.db)")
    top.add_argument("--json", action="store_true", help="print JSON instead of text")
    sub = top.add_subparsers(dest="command", required=True)
    add = sub.add_parser("add", help="set a reminder")
    add.add_argument("due", help=f"2026-11-08T13:00, 13:00, or +20m; {schedule.TZ_NAME} time unless an offset is given. now for --repeat manual or cron")
    add.add_argument("text", nargs="+", help="what to remind about")
    repeats = f"{', '.join(schedule.SHAPES)}"
    add.add_argument("--repeat", "-r", default="none", help=f"{repeats}; default none")
    what = add.add_mutually_exclusive_group()
    what.add_argument("--task", "-t", action="store_true", help="Diablo does this himself at that time instead of reminding")
    what.add_argument("--message", "-m", action="store_true", help="sent to Diablo at that time as your own message")
    add.add_argument("--options", help=argparse.SUPPRESS)
    add.add_argument("--home-only", "-H", action="store_true", help="deliver it only when Marcus is home")
    add.add_argument("--why", help="what it is for, so it can be judged when the day slips")
    add.add_argument("--purpose", help=argparse.SUPPRESS)
    _condition_options(add)
    add.add_argument("--source", default="cli", help=argparse.SUPPRESS)
    listing = sub.add_parser("list", help="show reminders")
    listing.add_argument("--all", "-a", action="store_true", help="include done and cancelled ones")
    listing.add_argument("--paused", "-p", action="store_true", help="include paused ones")
    when = sub.add_parser("when", help="the next times a time and a cadence give, without setting anything")
    when.add_argument("due", nargs="?", help="as for add; with --id, as for edit")
    when.add_argument("--repeat", "-r", help=repeats)
    when.add_argument("--id", type=int, help="what a change of this one would come to")
    when.add_argument("--count", "-n", type=int, default=3, help="how many times to show")
    edit = sub.add_parser("edit", help="change the text, the time or how it repeats")
    edit.add_argument("id", type=int)
    edit.add_argument("--text", help="what it says")
    edit.add_argument("--due", help="a new time; a clock time alone keeps the day it repeats on")
    edit.add_argument("--repeat", "-r", help=repeats)
    edit.add_argument("--options", help=argparse.SUPPRESS)
    for name, words in (("pause", "nothing comes until it is resumed"), ("resume", "on again from now"),
                        ("now", "one run at once, the series goes on as before")):
        sub.add_parser(name, help=words).add_argument("id", type=int)
    overview = sub.add_parser("overview", help="every schedule and what came due lately, as the hub reads it")
    overview.add_argument("--days", type=float, default=30)
    overview.add_argument("--limit", type=int, default=500)
    cancel = sub.add_parser("cancel", help="cancel a reminder by id")
    cancel.add_argument("id", type=int)
    home = sub.add_parser("home", help="deliver a reminder only when Marcus is home, or wherever he is again")
    home.add_argument("id", type=int)
    home.add_argument("state", choices=("on", "off"))
    only = sub.add_parser("only", help="show or change what has to hold before a reminder goes out")
    only.add_argument("id", type=int)
    only.add_argument("--home", choices=("on", "off"), help="only while he is home")
    _condition_options(only)
    why = sub.add_parser("why", help="what a reminder is for, and why it comes when it does")
    why.add_argument("id", type=int)
    why.add_argument("--goal", help="says anew what it is for")
    why.add_argument("--set", help=argparse.SUPPRESS)
    move = sub.add_parser("move", help="this one time at another moment, the series stays as it is")
    move.add_argument("id", type=int)
    move.add_argument("due", help="as for add")
    move.add_argument("--because", default="", help="the reason, kept with it")
    move.add_argument("--slot", type=float, help=argparse.SUPPRESS)
    sub.add_parser("did", help="he has done it: leaves out the one still to come today").add_argument("id", type=int)
    sub.add_parser("run", help="run the scheduler loop")
    return top


COMMANDS = {"add": cmd_add, "list": cmd_list, "edit": cmd_edit, "pause": cmd_pause, "resume": cmd_resume, "now": cmd_now, "when": cmd_when,
            "overview": cmd_overview, "cancel": cmd_cancel, "home": cmd_home,
            "only": cmd_only, "did": cmd_did, "why": cmd_why, "move": cmd_move}


def main(argv=None, out=None):
    out = out or sys.stdout
    args = parser().parse_args(argv)
    if args.command == "run":
        from . import scheduler

        logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s", stream=sys.stderr)
        return scheduler.run(args.db)
    store = Store(args.db)
    try:
        now = now_utc()
        try:
            data, message = COMMANDS[args.command](args, store, now)
        except ValueError as error:
            if args.json:
                print(json.dumps({"ok": False, "error": str(error)}), file=out)
            else:
                print(f"remind: {error}", file=sys.stderr)
            return 2
    finally:
        store.close()
    if args.json:
        print(json.dumps({"ok": True, "result": data, "message": message}, ensure_ascii=False), file=out)
    else:
        print(message, file=out)
    return 0
