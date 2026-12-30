"""No reminder reaches him where he cannot do it: the real scheduler, store and hub, with a made-up phone that says where it is."""

import math
import time
from unittest import mock

import pytest

from hub import athome, gatekeeper, jev, settings, think
from hub.parts.desktop import checkins
from hub.parts.phone import phone, reports, status, wakeup
from hub.parts.reminders import duereminders, ledger, place, replan
from tests.test_reminder_night import settle, world  # noqa: F401
from tests.test_replan import Judge, add, at, due, go, row

HOME_AT = "10.0000,20.0000"
NET, OTHER_NET = "Example Home", "Example Cafe"
PLANTS, ROUND, MAIL = "Water the plants.", "Do a round of practice.", "Tidy the hall."
BUS, MILK, CALL = "Leave now for the bus.", "Buy milk.", "Call Alex Example."


def purpose(where, critical=False, room=300, **more):
    return {"why": "an invented goal", "timing": "any time today", "room_min": room, "by": "read", "place": where, "critical": critical, **more}


class Says(dict):
    """The verdicts of the judge, which lets every other reminder come as it is."""

    def __contains__(self, which):
        return True

    def __missing__(self, which):
        return {"verdict": "say"}


class Phone:
    """His phone: what it reported last, and what it reports when it is asked. None for one that is offline."""

    def __init__(self, world):
        self.world, self.last, self.now, self.asked, self.clock = world, None, None, 0, None

    def report(self, metres=0, net="", age=0, accuracy=15, **more):
        lat = 10.0 + math.degrees(metres / athome.EARTH_M)
        sent = self.world.now - age
        return {"ts": sent, "network": {"type": "wifi", "ssid": net} if net else {"type": "cellular"},
                "location": {"lat": lat, "lon": 20.0, "ts": sent, "accuracy_m": accuracy, **more}}

    def answer(self, wait=8):
        self.asked += 1
        if self.now is not None:
            self.last = self.report(**self.now)
        return self.last, self.world.now

    def says(self, **where):
        """It reports by itself, and says the same when asked."""
        self.now = where
        self.last = self.report(**where)


@pytest.fixture
def town(world, monkeypatch, tmp_path):  # noqa: F811
    judge = world.judge = Judge(world)
    judge.says = Says()
    world.judged = False
    world.phone_at = Phone(world)
    world.at_desk = False
    monkeypatch.setenv(athome.KEY, HOME_AT)
    monkeypatch.setenv(athome.WIFI_KEY, NET)
    monkeypatch.setattr(time, "time", lambda: world.now)
    monkeypatch.setattr(think, "ask", judge.ask)
    monkeypatch.setattr(jev, "choose", lambda *_, **__: None)
    monkeypatch.setattr(reports, "last", lambda: world.phone_at.last)
    monkeypatch.setattr(status, "ask_phone", world.phone_at.answer)
    monkeypatch.setattr(checkins, "at_desk", lambda now=None: world.at_desk)
    settings.set_setting("bedtime.lights_out", "02:00")
    replan.forget()
    go(world, 12)
    world.phone_at.says(metres=0, net=NET)
    yield world
    replan.forget()


def silent(world):
    return (world.texts(), world.pings, world.said) == ([], [], [])


def wait(world, minutes, step=2):
    """Time goes by with the reminder service looking."""
    for _ in range(0, minutes, step):
        world.now += step * 60
        states = due(world)
    return states


def out(world, **more):
    world.phone_at.says(metres=9000, **more)


def home(world):
    world.phone_at.says(metres=0, net=NET)


class TestWhereHeIs:
    def state(self, town):
        athome.forget()
        return athome.known(town.now)

    def test_the_wifi_at_home_is_home_though_the_location_is_old_or_rough(self, town):
        town.phone_at.last = {**town.phone_at.report(9000, NET, accuracy=900), "location": {"lat": 10.5, "lon": 20.0, "ts": town.now - 7200, "accuracy_m": 15}}
        assert self.state(town)["state"] == athome.HOME
        town.now += athome.FRESH_S + 1
        assert self.state(town)["state"] == athome.UNKNOWN

    def test_moving_is_away_even_past_his_own_door(self, town):
        town.phone_at.last = town.phone_at.report(0, speed_mps=14)
        assert (self.state(town)["state"], self.state(town)["moving"]) == (athome.AWAY, True)
        town.phone_at.last = {**town.phone_at.report(0), "bluetooth": [{"name": "Example Car", "kind": "car"}]}
        assert self.state(town)["moving"]
        town.phone_at.last = town.phone_at.report(0, speed_mps=1)
        assert self.state(town)["state"] == athome.HOME
        with mock.patch.object(phone, "under_way", return_value=True):
            assert self.state(town)["moving"]

    def test_two_fixes_tell_that_he_moves_when_the_phone_does_not(self, town):
        town.phone_at.last = town.phone_at.report(3000)
        assert not self.state(town)["moving"]
        town.now += 120
        town.phone_at.last = town.phone_at.report(100)
        assert athome.known(town.now)["moving"]

    def test_last_seen_away_counts_for_hours_and_last_seen_home_does_not(self, town):
        town.phone_at.last = town.phone_at.report(9000, age=3 * 3600)
        assert (self.state(town)["state"], self.state(town)["sure"]) == (athome.AWAY, False)
        town.at_desk = True
        assert self.state(town)["state"] == athome.HOME
        town.at_desk = False
        town.phone_at.last = town.phone_at.report(9000, age=athome.LAST_S + 1)
        assert self.state(town)["state"] == athome.UNKNOWN
        town.phone_at.last = town.phone_at.report(0, age=3600)
        assert self.state(town)["state"] == athome.UNKNOWN

    def test_a_network_is_learned_at_home_and_one_he_carries_is_not(self, town, monkeypatch):
        monkeypatch.setenv(athome.WIFI_KEY, "")

        def seen(metres, net, times):
            for _ in range(times):
                town.now += 1800
                town.phone_at.last = town.phone_at.report(metres, net)
                self.state(town)

        seen(9000, OTHER_NET, 5)
        seen(0, NET, 2)
        assert not athome.is_home_network(NET)
        seen(0, NET, 1)
        assert athome.is_home_network(NET) and not athome.is_home_network(OTHER_NET)
        town.phone_at.last = town.phone_at.report(9000, NET)
        assert self.state(town)["state"] == athome.AWAY
        seen(9000, NET, 3)
        assert not athome.is_home_network(NET)
        assert HOME_AT[:4] not in settings.get(athome.NETWORKS)


class TestWhenItComesDue:
    def test_at_home_it_comes_without_asking_the_phone(self, town):
        add(town, PLANTS, 13, purpose=purpose("home", room=0))
        go(town, 13)
        home(town)
        assert due(town) == ["sent"]
        assert town.texts() == [PLANTS] and len(town.pings) == 1 and town.phone_at.asked == 0

    @pytest.mark.parametrize("where", [{"metres": 9000}, {"metres": 9000, "speed_mps": 25}, {"metres": 0, "speed_mps": 25}])
    def test_away_or_moving_it_waits_in_silence_and_comes_once_he_is_home(self, town, where):
        add(town, PLANTS, 13, purpose=purpose("home", room=0))
        go(town, 13)
        town.phone_at.says(**where)
        assert wait(town, 60) == ["pending"]
        assert silent(town) and not ledger.load()["entries"] and town.judge.prompts == []
        assert town.phone_at.asked <= 1
        home(town)
        assert wait(town, 4) == ["sent"]
        assert town.texts() == [PLANTS]

    def test_a_stale_report_is_asked_for_anew_once(self, town):
        add(town, PLANTS, 13, purpose=purpose("home", room=0))
        go(town, 13)
        assert due(town) == ["sent"] and town.phone_at.asked == 1

    def test_offline_the_ordinary_ones_wait_and_the_critical_ones_come(self, town):
        add(town, PLANTS, 13, purpose=purpose("home"))
        add(town, BUS, 13, purpose=purpose("out", True, room=0))
        town.phone_at.now = None
        go(town, 13)
        wait(town, 60)
        assert town.texts() == [BUS] and town.phone_at.asked == 1
        town.at_desk = True
        wait(town, 4)
        assert town.texts() == [PLANTS, BUS] or town.texts() == [BUS, PLANTS]

    @pytest.mark.parametrize("text, where, critical", [(BUS, "out", True), (MILK, "shop", False), (CALL, "anywhere", False), ("Take the pan off the stove.", "home", True)])
    def test_what_he_can_do_out_there_and_what_cannot_wait_comes_on_time(self, town, text, where, critical):
        add(town, text, 13, purpose=purpose(where, critical, room=0))
        go(town, 13)
        out(town)
        assert due(town) == ["sent"] and town.texts() == [text] and len(town.pings) == 1

    @pytest.mark.parametrize("text, comes", [("Water the plants.", False), ("Time for bed, lights out.", False), ("Take your creatine.", False), (BUS, True),
                                             (MILK, True), ("Your dentist appointment is at 14:00.", True), (CALL, True)])
    def test_until_it_is_read_its_words_say_what_it_takes(self, town, text, comes):
        add(town, text, 13)
        go(town, 13)
        out(town)
        assert due(town) == (["sent"] if comes else ["pending"])

    def test_every_kind_of_reminder_waits(self, town):
        """A repeating one, one that was moved, one he snoozed and one of a task's own words."""
        out(town)
        daily = add(town, PLANTS, 13, recurrence="daily", purpose=purpose("home"))
        moved = add(town, MAIL, 13, purpose=purpose("home"))
        town.run(["move", str(moved), f"@{int(at(13, 30).timestamp())}", "--because=later is better", "--slot", str(int(at(13).timestamp()))])
        go(town, 13, 40)
        assert due(town) == ["pending", "pending"] and silent(town)
        home(town)
        wait(town, 4)
        [found] = [each for each in ledger.load()["entries"].values()]
        assert found["reminder"] in (daily, moved)
        from hub import questions
        asked = dict(questions.get(found["question"]), answer={"choices": [1]})
        duereminders.answer(asked, town.now)
        out(town)
        town.pings.clear()
        texts = town.texts()
        wait(town, 30)
        assert (town.texts(), town.pings) == (texts, [])
        snoozed = max(town.run(["list", "--all"])["result"], key=lambda each: each["id"])
        assert (snoozed["purpose"]["place"], snoozed["purpose"]["critical"]) == ("home", False)

    def test_he_may_say_that_it_comes_wherever_he_is(self, town):
        number = add(town, PLANTS, 13, purpose=purpose("home"))
        town.run(["home", str(number), "off"])
        go(town, 13)
        out(town)
        assert due(town) == ["sent"]

    def test_a_snooze_of_that_one_comes_wherever_he_is_too(self, town):
        from hub import questions
        number = add(town, PLANTS, 13, purpose=purpose("home"))
        town.run(["home", str(number), "off"])
        go(town, 13)
        out(town)
        due(town)
        [found] = ledger.load()["entries"].values()
        duereminders.answer(dict(questions.get(found["question"]), answer={"choices": [1]}), town.now)
        assert wait(town, 14) == ["sent", "sent"] and len(town.pings) == 2

    @pytest.mark.parametrize("text, expected", [("Train leaves at 9:05", ("anywhere", True)), ("Catch train to Example Town", ("anywhere", True)),
                                                ("Call Alex about the desk", ("anywhere", False)), ("Train your legs", ("home", False))])
    def test_the_guess(self, text, expected):
        assert place.guess(text) == expected

    def test_run_now_comes_wherever_he_is(self, town):
        number = add(town, PLANTS, 13, purpose=purpose("home"))
        out(town)
        town.store.run_now(number, now=town.at())
        assert due(town) == ["sent"]

    def test_a_hub_that_can_never_tell_holds_nothing_on_a_guess(self, town, monkeypatch):
        monkeypatch.setenv(athome.KEY, "")
        monkeypatch.setenv(athome.WIFI_KEY, "")
        add(town, PLANTS, 13, purpose=purpose("home"))
        add(town, MAIL, 13, home_only=True)
        go(town, 13)
        assert sorted(due(town)) == ["pending", "sent"] and town.texts() == [PLANTS]


class TestComingHome:
    def test_several_that_waited_come_one_at_a_time_and_only_what_still_matters(self, town):
        out(town)
        _, second, _ = (add(town, text, 13, minute, purpose=purpose("home")) for minute, text in ((0, ROUND), (5, "Do a second round of practice."), (10, PLANTS)))
        go(town, 13, 15)
        wait(town, 60)
        assert silent(town)
        home(town)
        town.judge.says[second] = {"verdict": "drop", "why": "no first round was done today"}
        states = wait(town, 4)
        [came] = town.texts()
        assert came in (ROUND, PLANTS) and sorted(states) == ["dropped", "pending", "sent"] and states[1] == "dropped"
        prompt = town.judge.prompts[-1]
        assert prompt.count("It waited since") == 3
        for _ in range(6):
            home(town)
            states = wait(town, 4)
        assert sorted(town.texts()) == sorted([ROUND, PLANTS])
        one, other = sorted(each["sent_at"] for each in town.store.deliveries() if each["sent_at"])
        assert other - one >= place.SPACE_S
        assert states == ["sent", "dropped", "sent"] and len(town.pings) == 2

    def test_without_a_judgement_one_that_repeats_is_dropped_once_its_room_is_gone(self, town):
        out(town)
        town.judge.down = True
        add(town, PLANTS, 13, recurrence="daily", purpose=purpose("home", room=60))
        add(town, MAIL, 13, purpose=purpose("home", room=60))
        go(town, 13)
        wait(town, 120)
        home(town)
        assert sorted(wait(town, 6)) == ["dropped", "sent"] and town.texts() == [MAIL]

    def test_a_bedtime_that_waited_past_nine_still_comes_that_night(self, town):
        out(town)
        bed = add(town, "Time for bed, lights out.", 1, recurrence="daily", purpose=purpose("home"), home_only=True)
        go(town, 1)
        wait(town, 30)
        assert silent(town)
        home(town)
        assert (wait(town, 4), town.store.deliveries()[0]["last_error"]) == (["sent"], None) and row(town, bed)["next_local"] == "2026-11-12T01:00"

    def test_a_bedtime_holds_for_six_hours_past_the_end_of_the_day(self, town):
        out(town)
        add(town, "Time for bed, lights out.", 1, recurrence="daily", purpose=purpose("home", room=60))
        go(town, 1)
        wait(town, 240, 20)
        home(town)
        assert wait(town, 6) == ["sent"]

    def test_a_night_that_went_by_ends_a_bedtime(self, town):
        out(town)
        add(town, "Time for bed, lights out.", 1, recurrence="daily", purpose=purpose("home"))
        go(town, 1)
        wait(town, 180, 20)
        town.now = at(1).timestamp() + 6 * 3600
        home(town)
        assert due(town) == ["dropped"] and silent(town)


class TestEveryRoad:
    """What came due while he was home and is still open, when he has gone out since."""

    @pytest.fixture(autouse=True)
    def came(self, town, request):
        self.id = add(town, PLANTS, 13, purpose=purpose("home", room=0))
        if "slept" in request.node.name:
            add(town, CALL, 13, purpose=purpose("anywhere", room=0))
        go(town, 13)

    def entry(self):
        [found] = ledger.load()["entries"].values()
        return found

    def test_the_second_ping_waits(self, town):
        town.phone_result = {"state": "expired", "claimed": None}

        async def nobody(spec):
            town.pings.append(spec)
            return {"state": "expired"}

        with mock.patch.object(phone, "send", nobody):
            home(town)
            due(town)
        assert len(town.pings) == 1 and self.entry()["pushed"]["state"] == "queued"
        out(town)
        for _ in range(5):
            town.now += 400
            out(town)
            town.client.portal.call(duereminders.ping_again, town.phone, town.now)
        assert len(town.pings) == 1
        town.now += 400
        home(town)
        town.client.portal.call(duereminders.ping_again, town.phone, town.now)
        assert len(town.pings) == 2 and self.entry()["pushed"]["state"] == "shown"

    def test_the_card_and_the_line_at_the_desk_wait(self, town):
        home(town)
        due(town)
        out(town)
        with mock.patch.object(duereminders, "presence", return_value="desk"), mock.patch.object(duereminders, "show_card") as card:
            town.desk_look()
            assert town.said == [] and not card.called
            home(town)
            town.desk_look()
            assert town.said and card.called

    def test_the_line_said_again_waits(self, town):
        home(town)
        due(town)
        client = self.entry()["client_id"]
        duereminders.note(client, state="away")
        out(town)
        assert duereminders.say_again(client, town.now) is None and town.said == []
        town.now += duereminders.NOT_HOME_S + 1
        home(town)
        assert duereminders.say_again(client, town.now) and len(town.said) == 1

    def test_what_was_kept_while_he_slept_waits_and_the_rest_goes(self, town):
        town.asleep = True
        home(town)
        assert due(town) == ["sent", "sent"] and silent(town)
        town.now += 60
        out(town)
        town.flush()
        assert town.texts() == [CALL]
        town.now += 1200
        home(town)
        town.flush()
        assert sorted(town.texts()) == sorted([CALL, PLANTS]) and len(gatekeeper.held()) == 0

    def test_a_line_for_several_leaves_out_the_one_he_cannot_do(self, town):
        add(town, CALL, 13, 1, purpose=purpose("anywhere", room=0))
        go(town, 13, 2)
        home(town)
        due(town)
        ids = [each["client_id"] for each in ledger.load()["entries"].values()]
        for client_id in ids:
            duereminders.note(client_id, together=ids[0])
        out(town)
        with mock.patch.object(duereminders, "presence", return_value="desk"), mock.patch.object(duereminders, "show_card"):
            town.desk_look()
        assert town.said == [CALL]

    def test_one_kept_here_ends_after_a_week(self, town):
        out(town)
        item = {"client_id": f"remind-task-{self.id}-{int(at(13).timestamp())}-{int(town.now)}", "text": PLANTS}
        town.client.portal.call(wakeup.release, item)
        for _ in range(8):
            town.now += 24 * 3600
            out(town)
            town.client.portal.call(place.send_kept)
        assert not place.waiting() and silent(town)

    def test_one_the_wake_routine_hands_over_is_kept_here(self, town):
        out(town)
        item = {"client_id": f"remind-task-{self.id}-{int(at(13).timestamp())}-{int(town.now)}", "text": PLANTS}
        assert town.client.portal.call(wakeup.release, item)["held"]
        assert list(place.waiting()) == [item["client_id"]] and silent(town)
        town.now += place.RETRY_S + 1
        town.client.portal.call(place.send_kept)
        assert silent(town) and place.waiting()
        town.now += place.RETRY_S + 1
        home(town)
        town.client.portal.call(place.send_kept)
        town.client.portal.call(settle)
        assert town.texts() == [PLANTS] and not place.waiting()


class TestNudges:
    def test_the_bedtime_nudge_waits_until_he_is_home(self, town):
        async def nudge():
            return await gatekeeper.ping({"op": "notify", "text": "Bed."}, "bedtime", send=town.phone, up=True, need=athome.Need(athome.HOME), ask=True)

        out(town)
        assert town.client.portal.call(nudge)["state"] == gatekeeper.ELSEWHERE and town.pings == []
        town.now += 60
        home(town)
        athome.forget()
        assert town.client.portal.call(nudge)["state"] == "done" and len(town.pings) == 1

    def test_nothing_is_asked_of_an_empty_room(self, town):
        out(town)
        assert not checkins.say("Have you eaten?", "diablo", True, town.now)["ok"] and town.said == []
        home(town)
        assert checkins.say("Have you eaten?", "diablo", True, town.now)["ok"]

    def test_the_guard_and_a_wake_up_pass(self, town):
        out(town)

        async def urgent():
            return await gatekeeper.ping({"op": "notify", "text": "Up."}, "wake-up", send=town.phone, urgent=True, need=athome.Need(athome.HOME))

        assert town.client.portal.call(urgent)["state"] == "done"


class TestItsPlaceIsRead:
    def test_one_read_before_there_were_places_keeps_the_rest(self, town):
        old = {name: value for name, value in purpose("home", room=240).items() if name not in ("place", "critical")}
        number = add(town, PLANTS, 13, purpose=old)
        town.judge.places[number] = ("home", False)
        replan.tick(town.now)
        assert row(town, number)["purpose"] == {**row(town, number)["purpose"], **old, "place": "home", "critical": False}
        assert len(town.judge.placings) == 1
        replan.tick(town.now)
        assert len(town.judge.placings) == 1

    def test_one_that_cannot_be_placed_is_asked_about_three_times(self, town):
        add(town, PLANTS, 13, purpose={"why": "x", "room_min": 60, "by": "read"})
        for _ in range(6):
            replan.tick(town.now)
        assert len(town.judge.placings) == replan.READ_TRIES
