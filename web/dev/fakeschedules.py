"""Scheduled work for the fake hub: the real reminder service on a store of its own, with invented schedules and runs.

begin() sets the environment and must come before the hub is imported; start() runs the scheduler, so Run now and Send
later work for real.
"""

import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HOUR, DAY = 3600, 86400


def begin(data, url, token):
    if os.name == "nt":
        program = data / "remind.cmd"
        program.write_text(f'@echo off\nset "PYTHONPATH={REPO / "reminders"}"\n"{sys.executable}" -m diablo_reminders %*\n')
    else:
        program = data / "remind"
        program.write_text(f'#!/bin/sh\nPYTHONPATH="{REPO / "reminders"}" exec "{sys.executable}" -m diablo_reminders "$@"\n')
    program.chmod(0o755)
    os.environ.update({"DIABLO_REMIND_BIN": str(program), "REMIND_DB": str(data / "reminders.db"), "REMIND_HUB_URL": url,
                       "REMIND_HUB_TOKEN": token, "DIABLO_TIMEZONE": "Europe/Copenhagen"})


def start():
    """The scheduler itself. It ends with the hub."""
    return subprocess.Popen([os.environ["DIABLO_REMIND_BIN"], "run"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def seed():
    from hub import questions
    from hub.parts.reminders import schedules

    sys.path.insert(0, str(REPO / "reminders"))
    from diablo_reminders import schedule
    from diablo_reminders.store import Store

    now = time.time()
    here = datetime.now(timezone.utc)
    store = Store()

    def add(kind, text, due, repeat="none", **options):
        return store.add(text, schedule.parse_due(due, here), repeat, source="fake", kind=kind, options=options or None)["id"]

    brief = add("task", "Look over my calendar and open tasks for today. Give me a short summary, the most important first.", "07:30", "weekdays",
                name="Morning brief", notify=True)
    notes = add("task", "Sort the notes from this week into the right folders and list the ones without a home.", "17:00", "daily", name="Sort the notes",
                model="claude-opus-5-6", effort="high", lands="history")
    garden = add("task", "Check the weather for the weekend and say whether the garden needs water.", "09:00", "every 2d", name="Garden check")
    add("message", "Book the table for four and tell Alex Example when it is done.", (here + timedelta(days=1)).strftime("%Y-%m-%dT10:15"))
    add("remind", "Water the plants", "18:00", "daily")
    add("remind", "Call the dentist", (here + timedelta(days=9)).strftime("%Y-%m-%dT11:00"))
    paused = add("task", "Read the example feed and pick the three best posts.", "08:00", "cron 0 8 * * 1,4", name="Reading list")
    store.pause(paused)

    def ran(schedule_id, title, ago, state="done", **more):
        due = now - ago
        schedules._add_run({"client_id": f"task-{schedule_id}-{int(due)}-{int(due)}", "schedule": schedule_id, "kind": "task", "title": title,
                            "text": title, "recurrence": "daily", "due": due, "state": state, "started": due + 1,
                            "finished": None if state in ("running", "waiting", "retry") else due + 41, "attempt": 1,
                            "hub": schedules.host(), **more})

    for days in range(1, 5):
        ran(brief, "Morning brief", days * DAY, missed=2 if days == 4 else 0, late=int(days == 4),
            reply=f"Three things today:\n\n1. **Dentist** at 11:00\n2. The report for Sam Sample\n3. {days + 2} open tasks, none of them late")
    ran(notes, "Sort the notes", DAY + 2 * HOUR, options={"lands": "history"},
        reply="Moved **14 notes**. Two have no home yet:\n\n- `ideas for the shed`\n- `train times`")
    ran(notes, "Sort the notes", 2 * DAY, "failed", error=schedules.UNREACHED, options={"lands": "history"})
    ran(notes, "Sort the notes", 3 * DAY, "did_not_run", error=schedules.STILL_GOING, options={"lands": "history"})
    ran(notes, "Sort the notes", 600, "retry", error=schedules.UNREACHED, next_try=now + 900, attempt=2, options={"lands": "history"})
    asked = questions.ask("main", {"header": "Garden", "question": "Water the garden on Saturday or on Sunday?",
                                   "options": [{"label": "Saturday"}, {"label": "Sunday"}], "harmless": True}, ttl_s=DAY)
    ran(garden, "Garden check", 2 * HOUR, reply="It stays dry until Monday.", asked=[asked["id"]], manual=1)
    # The hub may have read the store while it was still empty, and holds that for a moment.
    schedules.sync()
