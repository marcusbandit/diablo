"""Reminders that know what they are for, on days that slip: the real store, scheduler, remind CLI and hub, with a scripted judge.
How a real model judges the same days is evals/replan."""

import re
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_reminder_night import world  # noqa: F401

from hub import athome, db, jev, settings, think
from hub.parts.desktop import checkins
from hub.parts.meals import store as meals
from hub.parts.phone import bedtime
from hub.parts.reminders import day, duereminders, judging, ledger, planner, promised, reminders, replan

SCOOP = "Take your second scoop of creatine."
TWICE = {"why": "two scoops of creatine a day, spread out", "relates": "the first scoop he logs, his bedtime",
         "timing": "about ten hours after the first, before bed", "room_min": 300, "by": "read"}
MINUTE = {"why": "he has to catch the bus", "timing": "the minute matters", "room_min": 0, "by": "read"}
DAY = datetime(2026, 11, 10, tzinfo=day.ZONE)


class Judge:
    """Stands in for the model. says holds a verdict for each reminder id, down has it fail."""

    def __init__(self, world):
        self.world = world
        self.places, self.placings = {}, []
        self.says, self.purposes, self.prompts, self.bed, self.down, self.gate = {}, {}, [], "", False, None

    def ask(self, system, prompt, schema, model, effort, timeout=0):
        if self.gate is not None:
            self.gate.wait(5)
        if self.down:
            raise RuntimeError("down")
        if system == planner.PLACER:
            self.placings.append(prompt)
            return {"items": [{"id": number, "place": where, "critical": critical} for number, (where, critical) in self.places.items()]}
        self.prompts.append(prompt)
        if system == planner.READER:
            return {"items": [{"id": number, **purpose} for number, purpose in self.purposes.items()]}
        ids = {each["text"]: each["id"] for each in self.world.run(["list", "--all"])["result"]}
        asked = [(int(number), ids[text]) for number, text in re.findall(r'^number (\d+): "(.*)"$', prompt, re.M)]
        return {"bedtime": self.bed, "items": [{"number": number, "at": "", "text": "", "why": "", **self.says[which]} for number, which in asked if which in self.says]}


@pytest.fixture
def life(world, monkeypatch, tmp_path):
    """The world with a clock of its own, a home, and a judge."""
    judge = world.judge = Judge(world)
    world.judged = False
    monkeypatch.setattr(time, "time", lambda: world.now)
    monkeypatch.setattr(think, "ask", judge.ask)
    monkeypatch.setattr(checkins, "STATE", tmp_path / "checkins.json")
    monkeypatch.setattr(checkins, "CREATINE_LOG", tmp_path / "creatine.jsonl")
    monkeypatch.setattr(jev, "choose", lambda *_, **__: None)
    world.place = athome.HOME
    monkeypatch.setattr(athome, "known", lambda *_: {"state": world.place, "why": ""})
    monkeypatch.setattr(athome, "look", lambda *_, **__: {"state": world.place, "why": ""})
    monkeypatch.setattr(athome, "can_tell", lambda: True)
    settings.set_setting("bedtime.lights_out", "02:00")
    replan.forget()
    world.now = at(12).timestamp()
    yield world
    replan.forget()


def at(hour, minute=0, days=0):
    return DAY.replace(hour=hour, minute=minute) + timedelta(days=days + (1 if hour < 4 else 0))


def go(world, hour, minute=0, days=0):
    world.now = at(hour, minute, days).timestamp()


def add(world, text, hour, minute=0, purpose=None, **more):
    return world.store.add(text, at(hour, minute).replace(tzinfo=None), now=world.at(), purpose=purpose, **more)["id"]


def look(world):
    """Looks of the planning loop until a change has settled and been judged."""
    for _ in range(3):
        replan.tick(world.now)
        world.now += replan.SETTLE_S


def due(world):
    """The reminder service looks, and once more after the hub has thought about it. The states of the deliveries."""
    for _ in range(4):
        states = world.tick(0)
        for thread in [each for each in threading.enumerate() if each.name == "judge reminder"]:
            thread.join(5)
        if "pending" not in states:
            break
        world.now += 31
    return states


def row(world, number):
    return next(each for each in world.run(["list", "--all"])["result"] if each["id"] == number)


def ate(what, hour, minute=0, doses=()):
    moment = at(hour, minute).timestamp()
    number = meals.add_meal(moment, what, 500, {"what": what}, "phone")
    if doses:
        meals.set_creatine_doses(number, DAY.date().isoformat(), moment, list(doses), "phone")
    return number


class TestTwoScoopsADay:
    """The first scoop is logged at 17:10, the second is set for 21:00, and he goes to bed at 02:00."""

    @pytest.fixture(autouse=True)
    def begun(self, life):
        self.id = add(life, SCOOP, 21, purpose=TWICE, recurrence="daily")
        look(life)
        assert row(life, self.id)["plan"] == {}
        life.judge.says[self.id] = {"verdict": "move", "at": at(1).strftime("%Y-%m-%dT%H:%M"), "why": "the first scoop was at 17:10 and you go to bed at 02:00"}
        go(life, 17, 20)
        ate("creatine", 17, 10, [6.5])

    def test_it_moves_to_the_last_sensible_hour_in_silence(self, life):
        look(life)
        assert row(life, self.id)["next_local"] == "2026-11-11T01:00"
        assert "- 17:10 " in life.judge.prompts[-1] and "with creatine: 6.5 ml" in life.judge.prompts[-1]
        assert "bedtime today: Wednesday 2026-11-11T02:00" in life.judge.prompts[-1]
        go(life, 21, 1)
        assert due(life) == [] and life.texts() == [] and life.pings == []
        life.judge.says[self.id] = {"verdict": "say", "text": "Take your second scoop of creatine, the first was at 17:10."}
        go(life, 1)
        assert due(life) == ["sent"]
        assert life.texts() == ["Take your second scoop of creatine, the first was at 17:10."]
        assert len(life.pings) == 1
        assert row(life, self.id)["next_local"] == "2026-11-11T21:00"

    def test_found_only_when_it_comes_due(self, life):
        go(life, 21)
        assert due(life) == ["dropped"]
        assert (life.texts(), life.pings, life.said) == ([], [], [])
        assert row(life, self.id)["next_local"] == "2026-11-11T01:00"
        go(life, 1)
        life.judge.says[self.id] = {"verdict": "say"}
        assert sorted(due(life)) == ["dropped", "sent"] and life.texts() == [SCOOP]

    def test_a_time_after_bed_comes_before_it(self, life):
        life.judge.says[self.id]["at"] = "2026-11-11T03:10"
        look(life)
        assert row(life, self.id)["next_local"] == "2026-11-11T01:45"

    def test_he_can_ask_why(self, life):
        look(life)
        assert "moved from 21:00 because the first scoop was at 17:10" in reminders.call("list_reminders", {})
        go(life, 1)
        life.judge.says[self.id] = {"verdict": "say"}
        due(life)
        assert "moved from 21:00 because the first scoop was at 17:10" in life.run(["why", str(self.id)])["message"]

    def test_a_corrected_time_moves_it_again(self, life):
        look(life)
        go(life, 18)
        [meal] = [each["id"] for each in meals.meals()]
        with db.write() as conn:
            conn.execute("UPDATE meals SET ts = ? WHERE id = ?", (at(12, 30).timestamp(), meal))
        life.judge.says[self.id] = {"verdict": "move", "at": "2026-11-10T22:30", "why": "the first was at 12:30"}
        look(life)
        assert row(life, self.id)["next_local"] == "2026-11-10T22:30"

    def test_taken_while_the_card_is_up_takes_the_card_away(self, life):
        go(life, 21)
        life.judge.says[self.id] = {"verdict": "say"}
        assert due(life) == ["sent"]
        life.now += 300
        ate("creatine", 21, 4, [6.5])
        life.judge.says[self.id] = {"verdict": "drop", "why": "you took both today"}
        look(life)
        [found] = ledger.load()["entries"].values()
        assert (found["answer"], found["because"]) == ("dropped", "you took both today")
        assert duereminders.open_ones(life.now) == []

    def test_what_changed_before_it_is_said_is_judged_first(self, life):
        go(life, 21)
        life.judge.says[self.id] = {"verdict": "say"}
        due(life)
        ate("creatine", 21, 0, [6.5])
        life.desk_look()
        assert life.said == []
        life.judge.says[self.id] = {"verdict": "drop", "why": "you took both today"}
        look(life)
        life.desk_look()
        assert life.said == []

    def test_the_tick_of_the_day_does_not_silence_the_second(self, life, monkeypatch):
        monkeypatch.setattr(checkins, "creatine_done", lambda *_, **__: "meal")
        life.judge.says[self.id] = {"verdict": "say"}
        go(life, 21)
        assert due(life) == ["sent"]

    def test_the_next_day_starts_at_four(self, life):
        look(life)
        go(life, 1)
        life.judge.says[self.id] = {"verdict": "say"}
        due(life)
        go(life, 3, 50)
        assert [each["what"] for each in day.records(day.start_of(day.day_of(life.now)), life.now)]
        go(life, 4, 5, days=1)
        assert day.records(day.start_of(day.day_of(life.now)), life.now) == []


@pytest.mark.parametrize("box", ["UTC", "America/Los_Angeles", "Asia/Tokyo"])
def test_his_day_turns_by_his_clock_and_not_the_box_s(monkeypatch, box):
    monkeypatch.setenv("TZ", box)
    time.tzset()
    try:
        for hour in (4, 12, 23, 3):
            assert day.start_of(day.day_of(at(hour).timestamp())) == at(4).timestamp()
            assert day.last_minute(at(hour).timestamp()) == at(3, 59).timestamp()
        assert day.bed_at("02:00", at(4, 30).timestamp()) == at(2).timestamp()
    finally:
        monkeypatch.undo()
        time.tzset()


def test_a_meal_nudge_after_a_late_meal(life):
    number = add(life, "Time for dinner.", 19, purpose={"why": "he forgets to eat in the evening", "room_min": 150, "by": "read"}, recurrence="daily")
    look(life)
    go(life, 17, 40)
    ate("a big bowl of pasta", 17, 30)
    life.judge.says[number] = {"verdict": "move", "at": "2026-11-10T21:15", "why": "you ate at 17:30"}
    look(life)
    assert row(life, number)["next_local"] == "2026-11-10T21:15"
    go(life, 21, 0)
    ate("a sandwich and soup", 20, 50)
    life.judge.says[number] = {"verdict": "drop", "why": "you ate at 20:50"}
    go(life, 21, 15)
    assert due(life) == ["dropped"] and life.texts() == []
    assert row(life, number)["next_local"] == "2026-11-11T19:00"


def test_a_wind_down_follows_his_bedtime(life):
    number = add(life, "Screens off, time to wind down.", 1, 15, recurrence="daily",
                 purpose={"why": "a calm half hour before bed", "timing": "about 45 minutes before bed", "room_min": 180, "by": "read"})
    look(life)
    settings.set_setting("bedtime.lights_out", "00:30")
    life.judge.says[number] = {"verdict": "move", "at": "2026-11-10T23:45", "why": "you go to bed at 00:30"}
    look(life)
    assert row(life, number)["next_local"] == "2026-11-10T23:45"
    go(life, 23, 45)
    life.judge.says[number] = {"verdict": "say"}
    assert due(life) == ["sent"]


def test_a_bedtime_he_only_spoke_of_counts(life, monkeypatch):
    number = add(life, "Screens off, time to wind down.", 1, 15, purpose={"why": "a calm half hour before bed", "room_min": 180, "by": "read"})
    look(life)
    monkeypatch.setattr(jev, "choose", lambda *_, **__: {"bears": "yes", "bears_confidence": 0.9})
    db.add_message("phone", "user", "I am going to bed at midnight today", {"section": "diablo"})
    life.now += replan.GAP_S
    life.judge.bed = "00:00"
    life.judge.says[number] = {"verdict": "move", "at": "2026-11-11T00:30", "why": "you go to bed at midnight"}
    look(life)
    assert "going to bed at midnight" in life.judge.prompts[-1]
    assert row(life, number)["next_local"] == "2026-11-10T23:45"


class TestTheBus:
    """What has its minute comes at it, whatever the model says or does not say."""

    @pytest.fixture(autouse=True)
    def begun(self, life):
        self.id = add(life, "Leave now, the bus goes at 15:12.", 15, purpose=MINUTE)

    def test_it_never_drifts(self, life):
        life.judge.says[self.id] = {"verdict": "move", "at": "2026-11-10T15:40", "why": "you are eating"}
        ate("lunch", 14, 50)
        go(life, 14, 52)
        look(life)
        assert row(life, self.id)["next_local"] == "2026-11-10T15:00"
        go(life, 15)
        assert life.tick(0) == ["sent"] and len(life.pings) == 1

    def test_the_model_is_down(self, life):
        life.judge.down = True
        go(life, 14, 55)
        look(life)
        go(life, 15)
        assert life.tick(0) == ["sent"]

    def test_the_model_is_slow(self, life):
        life.judge.gate = threading.Event()
        go(life, 15)
        assert life.tick(0) == ["sent"]
        life.judge.gate.set()

    def test_one_he_called_off_is_dropped(self, life):
        go(life, 14, 55)
        life.judge.says[self.id] = {"verdict": "drop", "why": "you said you stay home"}
        look(life)
        go(life, 15)
        assert life.tick(0) == ["dropped"]


def test_a_chore_waits_until_he_is_home(life):
    number = add(life, "Water the plants.", 16, purpose={"why": "the plants need water today", "timing": "only at home", "room_min": 360, "by": "read", "place": "home"})
    look(life)
    life.place = athome.AWAY
    go(life, 16, 1)
    asked = len(life.judge.prompts)
    assert life.tick(0) == ["pending"] and life.tick(60) == ["pending"]
    assert (life.texts(), life.pings, len(life.judge.prompts)) == ([], [], asked)
    life.place = athome.HOME
    life.judge.says[number] = {"verdict": "say"}
    life.now += 180
    assert due(life) == ["sent"] and life.texts() == ["Water the plants."]
    assert "He does it at home\nIt waited since 16:01" in life.judge.prompts[-1]


def test_a_model_that_is_down_delays_nothing_for_long(life):
    add(life, "Water the plants.", 16, purpose={"why": "they need water", "room_min": 360, "by": "read"})
    life.judge.down = True
    go(life, 16)
    assert due(life) == ["sent"]
    assert life.now - at(16).timestamp() <= 120


def test_a_model_that_hangs_delays_nothing_for_long(life):
    add(life, "Water the plants.", 16, purpose={"why": "they need water", "room_min": 360, "by": "read"})
    life.judge.gate = threading.Event()
    go(life, 16)
    states = life.tick(0)
    while states == ["pending"]:
        life.now += 31
        states = life.tick(0)
    life.judge.gate.set()
    assert states == ["sent"] and life.now - at(16).timestamp() <= judging.WAIT_MOST_S + 60


class TestALimitForSafety:
    PURPOSE = {"why": "the pain stays away", "room_min": 60, "apart_of": "painkiller", "apart_min": 360, "by": "read"}

    @pytest.mark.parametrize("down", [False, True])
    def test_it_holds_whatever_the_model_says(self, life, down):
        number = add(life, "Take a painkiller.", 18, purpose=self.PURPOSE)
        ate("painkiller", 14, 30)
        life.judge.down = down
        life.judge.says[number] = {"verdict": "say"}
        go(life, 18)
        assert due(life) == ["dropped"]
        assert row(life, number)["next_local"] == "2026-11-10T20:30"


    def test_a_night_does_not_forget_it(self, life):
        number = life.store.add("Take a painkiller.", at(7, days=1).replace(tzinfo=None), now=life.at(), purpose=self.PURPOSE)["id"]
        ate("painkiller", 3)
        go(life, 7, days=1)
        life.judge.down = True
        assert due(life) == ["dropped"]
        assert row(life, number)["next_local"] == "2026-11-11T09:00"

    def test_no_room_before_the_next_one_leaves_it_out(self, life):
        number = add(life, "Take a painkiller.", 16, purpose=self.PURPOSE, recurrence="cron 0 */4 * * *")
        ate("painkiller", 15, 30)
        life.judge.says[number] = {"verdict": "say"}
        go(life, 16)
        assert due(life) == ["dropped"] and life.texts() == []


class TestWhileItIsJudged:
    """What he does in the seconds the model takes is newer than its answer."""

    def slowly(self, life, number, act):
        moved, ask = {"verdict": "move", "at": "2026-11-11T01:00", "why": "so"}, life.judge.ask

        def answer(*given, **more):
            act()
            return ask(*given, **more)

        life.judge.says[number] = moved
        with mock.patch.object(think, "ask", answer):
            look(life)

    def test_done_stays_done(self, life):
        number = add(life, SCOOP, 21, purpose=TWICE, recurrence="daily")
        self.slowly(life, number, lambda: life.run(["did", str(number)]))
        assert row(life, number)["next_local"] == "2026-11-11T21:00"

    def test_a_new_time_stays(self, life):
        number = add(life, SCOOP, 21, purpose=TWICE)
        self.slowly(life, number, lambda: life.store.edit(number, due="2026-11-12T09:00", now=life.at()))
        assert row(life, number)["next_local"] == "2026-11-12T09:00"


def test_a_plan_he_is_in_the_middle_of_is_known(life, monkeypatch):
    lunch = {"kind": "event", "title": "Lunch with Alex", "day": "2026-11-10", "at": "15:30", "end": "18:00", "starts": at(15, 30).timestamp()}
    monkeypatch.setattr(day.upcoming, "_calendar_rows", lambda *_: [lunch])
    [plan] = day.calendar(at(4).timestamp(), at(16).timestamp())
    assert (plan["what"], planner.when(plan)) == ("Lunch with Alex", "15:30 to 18:00")
    assert day.calendar(at(4).timestamp(), at(18, 1).timestamp()) == []


def test_one_moved_forward_does_not_wait_when_it_comes(life):
    number = add(life, "Screens off.", 23, purpose={"why": "calm", "room_min": 180, "by": "read"}, recurrence="daily")
    life.judge.says[number] = {"verdict": "move", "at": "2026-11-10T21:30", "why": "you go to bed early"}
    look(life)
    life.judge.says[number] = {"verdict": "say"}
    go(life, 21, 25)
    replan.tick(life.now)
    asked = len(life.judge.prompts)
    go(life, 21, 30)
    assert "sent" in life.tick(0) and len(life.judge.prompts) == asked


def test_his_bedtime_stays_when_its_reminder_moves(life):
    number = add(life, "Lights out.", 2, purpose={"why": "sleep", "room_min": 180, "by": "read"}, recurrence="daily")
    assert life.run(["move", str(number), "2026-11-11T00:30", "--because", "early"])["ok"]
    assert bedtime.lights_out_from([row(life, number)]).strftime("%H:%M") == "02:00"


def test_an_open_card_and_the_next_one_are_judged_apart(life):
    number = add(life, "Drink some water.", 14, purpose={"why": "enough water", "room_min": 20, "by": "read"}, recurrence="cron 0 * * * *")
    life.judge.says[number] = {"verdict": "say"}
    go(life, 14)
    due(life)
    with mock.patch.object(think, "ask", lambda *_, **__: {"bedtime": "", "items": [
            {"number": 1, "verdict": "say", "at": "", "text": "", "why": ""}, {"number": 2, "verdict": "drop", "at": "", "text": "", "why": "you drank"}]}):
        ate("a glass of water", 14, 5)
        go(life, 14, 6)
        look(life)
    assert duereminders.open_ones(life.now) == []
    assert row(life, number)["next_local"] == "2026-11-10T15:00"


def test_why_and_another_change_go_together(life):
    number = add(life, "Water the plants.", 16)
    assert not reminders.call("update_reminder", {"id": number, "home_only": True, "why": "the plants are at home"}).startswith("not set")
    assert row(life, number)["home_only"] and row(life, number)["purpose"]["why"] == "the plants are at home"


class TestItsPurpose:
    def test_one_from_before_is_read(self, life):
        number = add(life, SCOOP, 21, recurrence="daily")
        db.add_message("phone", "user", "remind me at nine, I want two scoops a day spread out", {"section": "diablo"})
        life.judge.purposes[number] = {name: value for name, value in TWICE.items() if name != "by"}
        look(life)
        assert row(life, number)["purpose"]["why"] == TWICE["why"] and row(life, number)["purpose"]["by"] == "read"
        assert "two scoops a day spread out" in life.judge.prompts[0]

    def test_the_goal_he_gave_stays(self, life):
        assert "set" in reminders.call("add_reminder", {"text": SCOOP, "due": "2026-11-10T21:00", "recurrence": "daily", "why": "two a day for my training"}).lower()
        [found] = life.run(["list"])["result"]
        life.judge.purposes[found["id"]] = {"why": "something else", "room_min": 200}
        look(life)
        assert row(life, found["id"])["purpose"]["why"] == "two a day for my training"
        assert row(life, found["id"])["purpose"]["room_min"] == 200

    def test_until_it_is_read_it_comes_at_its_time(self, life):
        add(life, SCOOP, 21)
        life.judge.down = True
        go(life, 21)
        assert life.tick(0) == ["sent"]

    def test_one_nobody_can_read_keeps_its_minute(self, life):
        number = add(life, SCOOP, 21)
        for _ in range(replan.READ_TRIES + 1):
            replan.tick(life.now)
            life.now += replan.FAILED_S + 1
        assert row(life, number)["purpose"]["by"] == "read" and row(life, number)["purpose"]["room_min"] == 0

    def test_a_snooze_is_for_the_minute_he_named(self, life):
        add(life, SCOOP, 21, purpose=TWICE)
        life.judge.down = True
        go(life, 21)
        due(life)
        [found] = duereminders.open_ones(life.now)
        duereminders.answer({"action": {"client_id": found["client_id"]}, "answer": {"choices": [1], "text": ""}}, life.now)
        [again] = life.run(["list"])["result"]
        assert (again["purpose"]["why"], again["purpose"]["room_min"]) == (TWICE["why"], 0)


def test_an_older_remind_still_takes_a_reminder(monkeypatch, tmp_path):
    old = tmp_path / "remind"
    old.write_text("""#!/bin/sh
case "$*" in *--why=*) echo "remind: error: unrecognized arguments" >&2; exit 2;; esac
echo '{"ok": true, "message": "Reminder #3 set"}'
""")
    old.chmod(0o755)
    monkeypatch.setattr(reminders, "REMIND", str(old))
    assert reminders.call("add_reminder", {"text": SCOOP, "due": "+3h", "why": "two a day"}) == "Reminder #3 set"


def test_the_question_after_a_promise_is_not_asked_when_it_is_done(life):
    number = promised.set_question("Did you take your creatine?", life.now + 1800, life.now)
    ate("creatine", 12, 10, [6.5])
    life.judge.says[number] = {"verdict": "drop", "why": "you took it at 12:10"}
    go(life, 12, 31)
    assert due(life) == ["dropped"] and life.texts() == []


def test_one_kept_while_he_slept_is_judged_before_it_reaches_him(life):
    kept = add(life, "Water the plants.", 1, purpose={"why": "they need water", "room_min": 60, "by": "read"})
    other = add(life, "Take the bins out.", 1, purpose=MINUTE)
    life.judge.says = {kept: {"verdict": "say"}, other: {"verdict": "say"}}
    go(life, 1)
    life.asleep = True
    assert due(life) == ["sent", "sent"] and life.texts() == []
    life.now += 8 * 3600
    life.judge.says[kept] = {"verdict": "drop", "why": "it rained on them"}
    life.flush()
    assert life.texts() == ["Take the bins out."]


def test_nothing_changes_without_a_change(life):
    number = add(life, "Water the plants.", 16, purpose={"why": "they need water", "room_min": 360, "by": "read"})
    life.judge.says[number] = {"verdict": "say"}
    look(life)
    asked = len(life.judge.prompts)
    for _ in range(20):
        life.now += 60
        replan.tick(life.now)
    assert len(life.judge.prompts) == asked == 1


def test_the_days_of_the_eval_are_in_order(monkeypatch):
    from evals.replan import __main__ as bench

    monkeypatch.setattr(sys, "argv", ["evals.replan", "--dry"])
    assert bench.main() == 0


class TestSettle:
    NOW = at(18).timestamp()

    def look(self, **more):
        return {"now": self.NOW, "start": at(4).timestamp(), "records": [], "lately": [], "bed": at(2).timestamp(), "rows": [], **more}

    def item(self, purpose, state=planner.AHEAD, hour=21, **more):
        base = {"id": 1, "text": SCOOP, "repeats": "every day", "purpose": {"by": "read", **purpose}, "conditions": {}, **more}
        return planner.item(base, at(hour).timestamp(), at(hour).timestamp(), state)

    def move(self, hour, minute=0, days=0):
        return {"verdict": "move", "at": at(hour, minute, days).strftime("%Y-%m-%dT%H:%M"), "why": "so"}

    def test_it_stays_in_the_room_it_has(self):
        found = planner.settle(self.move(23, 30), self.item({"room_min": 60}), self.look())
        assert (found["do"], found["at"]) == ("move", at(22).timestamp())

    def test_a_repeating_one_stays_in_its_day(self):
        found = planner.settle(self.move(9, days=1), self.item({"room_min": 5000}), self.look(bed=None))
        assert found["at"] == at(3, 59).timestamp()

    def test_a_clock_limit_holds(self):
        found = planner.settle(self.move(23, 30), self.item({"room_min": 600, "not_after": "22:15"}), self.look())
        assert found["at"] == at(22, 15).timestamp()

    def test_a_few_minutes_are_no_move(self):
        assert planner.settle(self.move(21, 5), self.item({"room_min": 60}), self.look())["do"] == "say"

    def test_one_that_may_wake_him_is_never_moved(self):
        found = planner.settle(self.move(23), self.item({"room_min": 300}, conditions={"awake": False}), self.look())
        assert found["do"] == "say"

    def test_no_time_left_lets_it_go(self):
        found = planner.settle(None, self.item({"room_min": 600, "not_after": "17:00"}, planner.DUE, hour=16), self.look())
        assert (found["do"], found["why"]) == ("drop", planner.NO_ROOM)

    def test_one_never_too_late_outlives_its_day(self):
        for late, end in (("auto", "drop"), ("never", "say")):
            found = planner.settle(None, self.item({"room_min": 0}, planner.DUE, conditions={"late": late}), self.look(now=at(8, days=1).timestamp()))
            assert found["do"] == end

    def test_nonsense_from_the_model_changes_nothing(self):
        for at_text in ("", "soon", "2026-13-40T99:00"):
            assert planner.settle({"verdict": "move", "at": at_text, "why": ""}, self.item({"room_min": 300}), self.look())["do"] == "say"

    def test_no_dash_reaches_him(self):
        found = planner.settle({"verdict": "say", "text": "Your scoop \u2014 the first was at 17:10."}, self.item({"room_min": 300}, planner.DUE), self.look())
        assert found["text"] == "Your scoop, the first was at 17:10."
