"""Phone calls (hub/parts/calls): which numbers, what the card says, what it costs, and a whole call against a made-up person."""

import asyncio
import json
import sqlite3
import time
import types

import pytest
from fakedialogue import FakeEars, FakeLine, FakeMind, FakeVoice, run

from hub import db, deliver, devices, events, gate, loops, parts, settings, think, tools
from hub.parts.calls import PART, asking, calling, numbers, providers, routes, store, tool
from hub.parts.connections import keyring
from hub.parts.dialogue import holding, talk
from hub.parts.dialogue import store as said
from hub.parts.dialogue.checking import Check
from hub.parts.dialogue.talk import Brief, Talk

ASKED = {"who": "Restaurant Havnen", "number": "20 12 34 56", "why": "et bord på fredag", "task": "Book a table for four on Friday at 19.", "may_say": "The name is Alex Example."}
CTX = types.SimpleNamespace(conv="main", guard="main", turn="t", persona="diablo", brain="api")


class Problem(Exception):
    def __init__(self, code, answered=False):
        self.code, self.answered = code, answered


class Held(FakeLine):
    """A line that tells when the phone company knows that it is over."""

    def __init__(self, script, over):
        super().__init__(script)
        self.over = over

    async def hang_up(self, why="he"):
        if not self.ended:
            self.over()
        await super().hang_up(why)


class Phone:
    """Stands where the line does. `script` is who answers, or a Problem."""

    Problem = Problem

    def __init__(self, script):
        self.script, self.dialled, self.let, self.checked = script, [], [], []
        self.line, self.gone = None, True

    def Account(self, host, user, password, caller, **more):
        return types.SimpleNamespace(host=host, user=user, password=password, caller=caller, **more)

    async def check(self, account):
        self.checked.append(account)
        if account.password == "wrong":
            raise Problem("password")

    async def dial(self, account, number, most_s, on_state=None, on_kept=None):
        self.dialled.append((number, most_s))
        on_kept({"call": "x"})
        await asyncio.sleep(3)
        if isinstance(self.script, Exception):
            on_kept(None)
            raise self.script
        self.line = Held(self.script, lambda: on_kept(None) if self.gone else None)
        return self.line

    async def let_go(self, account, kept):
        self.let.append(kept)
        return self.gone


@pytest.fixture(autouse=True)
def world(tmp_path, monkeypatch):
    db.init(str(tmp_path / "hub.db"))
    monkeypatch.setenv("DIABLO_CONNECTION_KEYS", str(tmp_path / "keys" / "connections.json"))
    told, changes = [], []

    async def deliver_(text, *_, **more):
        told.append(text)

    monkeypatch.setattr(deliver, "deliver", deliver_)
    monkeypatch.setattr(events, "publish", changes.append)
    monkeypatch.setattr(holding, "lacks", lambda: [])
    monkeypatch.setattr(think, "ask", lambda *_, **__: {"result": "The table is booked for Friday at 19.", "left": ""})
    monkeypatch.setattr(providers, "account", lambda: object())
    keyring.put(providers.KEY, "sip.zadarma.com", "example-password")
    for key, value in {"calls.use": "on", "calls.provider": "zadarma", "calls.user": "1000"}.items():
        settings.set_setting(key, value)
    monkeypatch.setattr(said, "TRIES", (0.1, 0.1))
    calling._going.update(loop=None, wake=None, call="", talk=None, dialling=None, stopped="")
    talk.live.clear()
    return types.SimpleNamespace(told=told, changes=changes, deliver=deliver_)


def made(monkeypatch, script, answers="Tak. [hang up]", arguments=None, beside=None):
    """Has one call made, from the tool to what he is told. `beside` runs at the same time."""
    phone = script if isinstance(script, Phone) else Phone(script)
    monkeypatch.setattr(calling, "phone", lambda: phone)

    async def hold(dialogue, language, owner, brief, opening, agree="", more="", **how):
        phone.brief = holding.told(language, owner, brief, agree, more)
        held = Talk(dialogue, FakeEars(), FakeVoice(), FakeMind(answers if callable(answers) else lambda _: answers), Brief(language, owner, opening, Check(brief + opening, agree), **how))
        await held.prepare()
        return held

    monkeypatch.setattr(holding, "hold", hold)
    call = calling.start(arguments or ASKED, {})

    async def go():
        await asyncio.gather(calling.one(store.get(call)), *([beside(phone)] if beside else []))
        await said.written(store.get, call)

    run(go())
    return store.get(call), phone


def left_by_another_hub(call):
    store.note(call, run="another")


@pytest.mark.parametrize("text, full", [("20 12 34 56", "+4520123456"), ("+45 33-12-34-56", "+4533123456"), ("0045 70 12 34 56", "+4570123456"), ("(80) 12 34 56", "+4580123456")])
def test_an_ordinary_number_is_called(text, full):
    assert numbers.checked(text).full == full


@pytest.mark.parametrize("text", ["112", "+45112", "0045 112", "+45 1 1 2", "114", "1813", "118", "90 12 34 56", "+4590123456", "0045 9012 3456", "3712 3456 7890", "37 12 34 56", "116117", "10 12 34 56",
                                  "+46 8 123 45 67", "0046812345678", "+1 900 123 4567", "tel:20123456", "20123456;ext=1", "20123456,,1", "+4520123456@example.com", "++4520123456", "", "2012345", "201234567", "٢٠١٢٣٤٥٦", "9\uff10 12 34 56", "3\uff17 12 34 56", "9\u0660123456", None])
def test_every_other_number_is_refused(text):
    with pytest.raises(numbers.Refused):
        numbers.checked(text)


def test_a_number_abroad_is_called_once_he_put_it_on_the_list():
    assert numbers.checked("+46 8 123 45 67", {"+4681234567": 0.1}).kind == numbers.ABROAD
    settings.set_setting("calls.abroad", json.dumps([{"number": "+4681234567", "price": 0.1}]))
    assert {"label": "Highest price", "value": "€1.50"} in asking.card({**ASKED, "number": "+4681234567"})["fields"]


def test_the_card_says_who_the_number_why_what_he_may_say_and_the_highest_price():
    card = asking.card({**ASKED, "may_agree": "A deposit of 200 kr."})
    fields = {each["label"]: each["value"] for each in card["fields"]}
    assert fields == {"Who": "Restaurant Havnen", "Number": "+45 20 12 34 56", "Why": "et bord på fredag", "Language": "Danish", "At most": "10 minutes", "Highest price": "€0.80"}
    assert "Book a table for four" in card["body"] and "Alex Example" in card["body"] and "deposit of 200" in card["body"] and "AI-assistent" in card["body"]


def test_the_buttons_of_the_card_say_what_they_do():
    made_tool = tools.get("call_make")
    shown = gate.card(made_tool, ASKED, gate.MONEY)
    assert [each["label"] for each in shown["options"]] == ["Yes, make the call", "No, don't call"] and shown["money"]


def test_nobody_is_called_for_a_name_nobody_gave(monkeypatch):
    monkeypatch.undo()
    monkeypatch.setattr("hub.localenv.get", lambda key: "")
    assert "name" in [each for each, _ in holding.lacks()]


def test_nothing_the_mind_is_told_is_missing_on_the_card(monkeypatch):
    async def person(line):
        await line.say("Restaurant Havnen.")

    _, phone = made(monkeypatch, person)
    card = asking.card(ASKED)
    for line in (ASKED["task"], ASKED["may_say"], ASKED["why"], ASKED["who"]):
        assert line in phone.brief and (line in card["body"] or line in str(card["fields"]))


def test_no_call_without_his_yes_to_exactly_that_one():
    made_tool = next(each for each in PART.tools if each.name == "call_make")
    assert gate.does(made_tool, ASKED) == gate.MONEY and gate.asks(made_tool, ASKED) and not made_tool.asks
    first, other = (gate.digest(made_tool, each, asking.card(each)) for each in (ASKED, {**ASKED, "number": "20 12 34 57"}))
    assert first != other
    settings.set_setting("calls.most_minutes", "20")
    assert gate.digest(made_tool, ASKED, asking.card(ASKED)) != first


def test_a_number_alone_is_no_call_for_a_standing_order():
    from hub.parts.orders import authority

    assert "call_make" not in (*authority.READS, *authority.ACTS)
    with pytest.raises(authority.Unfit):
        authority.clean([{"do": "call_make", "to": "+4520123456"}], types.SimpleNamespace(kind="mail", fields=()))


def test_a_whole_call(monkeypatch, world):
    async def person(line):
        await line.say("Restaurant Havnen, det er Bo.")
        await line.until("det.")
        await line.say("Ja, det kan vi godt.")
        await asyncio.sleep(20)

    row, phone = made(monkeypatch, person, "Tusind tak. Farvel. [hang up]")
    assert phone.dialled == [("+4520123456", 600)] and row["state"] == store.DONE
    lines = [each["text"] for each in said.lines(row["dialogue"])]
    assert lines[1].startswith("Hej, jeg er en AI-assistent, der ringer for Alex Example om et bord på fredag.") and lines[-1] == "Tusind tak. Farvel."
    assert world.told == ["I called Restaurant Havnen. The table is booked for Friday at 19."]
    assert 0 < row["cost"] < row["expected"] and store.spent() == pytest.approx(row["cost"])
    assert said.get(row["dialogue"])["state"] == "over" and not talk.live
    assert not any("20123456" in str(each) or "Bo" in str(each) for each in world.changes)


@pytest.mark.parametrize("code, words", [("busy", "busy"), ("no_answer", "Nobody answered"), ("password", "password")])
def test_a_call_nobody_took_costs_no_minute(monkeypatch, world, code, words):
    row, _ = made(monkeypatch, Problem(code))
    assert row["state"] == store.FAILED and words in world.told[0] and row["cost"] < 0.05


async def nobody(line):
    raise AssertionError("nobody should be on the line")


def test_he_hangs_up_while_it_rings(monkeypatch, world):
    async def soon(phone):
        while not phone.dialled:
            await asyncio.sleep(0.1)
        ringing, = talk.live.values()
        assert calling.restart_reasons() and said.get(ringing.id)["began"] is None
        await ringing.stop()

    row, phone = made(monkeypatch, nobody, beside=soon)
    assert row["state"] == store.FAILED and "stopped" in world.told[0] and phone.line is None and not talk.live


def by_the_begun_minute(price):
    """Signs in to a company of his own choice."""
    keyring.put(providers.KEY, "sip.example.com", "example-password")
    for key, value in {"calls.provider": "other", "calls.host": "sip.example.com", "calls.price": price, "calls.month_cap": "100"}.items():
        settings.set_setting(key, value)


def test_he_hangs_up_the_moment_they_pick_up(monkeypatch, world):
    before = calling.dialled

    async def dialled(*details):
        line = await before(*details)
        assert await calling.stop()
        return line

    monkeypatch.setattr(calling, "dialled", dialled)
    by_the_begun_minute("0.5")
    row, phone = made(monkeypatch, nobody)
    assert phone.line.ended == "he" and row["state"] == store.FAILED and said.lines(row["dialogue"]) == []
    assert row["cost"] >= 0.5 and "before" not in world.told[0]


def test_a_call_that_fails_after_their_yes_costs_a_begun_minute(monkeypatch, world):
    row, _ = made(monkeypatch, Problem("refused", answered=True))
    assert row["cost"] >= providers.cost(row["price"], 1, 0) > 0
    assert made(monkeypatch, Problem("refused"))[0]["cost"] < row["cost"]


def test_a_call_that_waits_for_the_one_before_is_called_off(monkeypatch, world):
    call = calling.start(ASKED, {})
    assert asyncio.run(calling.stop()) and not asyncio.run(calling.stop())
    row = store.get(call)
    assert row["state"] == store.FAILED and row["cost"] == 0 and "stopped" in world.told[0]
    phone = Phone(nobody)
    monkeypatch.setattr(calling, "phone", lambda: phone)
    run(calling.one(row))
    assert not phone.dialled and len(world.told) == 1


def test_a_talk_that_is_over_is_not_the_one_he_hangs_up(monkeypatch, world):
    async def person(line):
        await line.say("Hej.")
        await line.hang_up("they")

    async def summing(*_, **__):
        assert not await calling.stop()

    monkeypatch.setattr(calling.summing, "read", summing)
    row, _ = made(monkeypatch, person)
    assert row["state"] == store.DONE


def by_the_page(client):
    assert client.put("/v1/calls", json={"on": False}).status_code == 200


def by_the_part(client):
    settings.set_setting("components.calls", "off")
    for hook in parts.hooks("setting changed"):
        hook("components.calls")


@pytest.mark.parametrize("switch", [by_the_page, by_the_part])
def test_switching_calls_off_stops_one_nobody_has_answered(monkeypatch, client, world, switch):
    async def soon(phone):
        while not phone.dialled:
            await asyncio.sleep(0.1)
        calling._going["loop"] = asyncio.get_running_loop()
        switch(client)

    row, phone = made(monkeypatch, nobody, beside=soon)
    assert row["state"] == store.FAILED and phone.line is None


def test_a_call_that_waits_is_not_made_with_the_part_off(monkeypatch, world):
    settings.set_setting("components.calls", "off")
    row, phone = made(monkeypatch, nobody)
    assert not phone.dialled and row["state"] == store.FAILED


def test_the_hub_lets_go_of_a_call_before_anything_else(monkeypatch):
    from hub import server

    done = []

    def noted(name):
        async def note(*_):
            done.append(name)
        return note

    monkeypatch.setattr(server.loops, "end", noted("loops"))
    monkeypatch.setattr(server.brains, "close_all", noted("brains"))
    monkeypatch.setattr(server.sandbox, "close", lambda: None)
    asyncio.run(server.on_shutdown())
    assert done == ["loops", "brains"]


def test_calls_switched_off_while_he_gets_ready_are_not_dialled(monkeypatch, world):
    before = calling.dialled

    async def dialled(*details):
        settings.set_setting("calls.use", "off")
        return await before(*details)

    monkeypatch.setattr(calling, "dialled", dialled)
    row, phone = made(monkeypatch, nobody)
    assert not phone.dialled and "turned off" in world.told[0]


def locked(work, *others, times=100):
    """The same work, on a database that is locked so many times."""
    left = [times]

    def tried(*details, **fields):
        if left[0] and all(other(details, fields) for other in others):
            left[0] -= 1
            raise sqlite3.OperationalError("database is locked")
        return work(*details, **fields)

    return tried


def test_a_locked_database_never_leaves_somebody_alone_on_the_line(monkeypatch, world):
    async def person(line):
        await line.say("Restaurant Havnen.")
        await line.until("det.")
        await asyncio.sleep(10)

    monkeypatch.setattr(store, "note", locked(store.note, lambda _, fields: fields.get("state") == store.TALKING))
    row, phone = made(monkeypatch, person)
    assert row["state"] == store.DONE and phone.line.ended == "he" and "AI-assistent" in str(said.lines(row["dialogue"]))


def test_what_cannot_be_written_or_told_never_ends_the_loop(monkeypatch, world):
    async def person(line):
        await line.say("Restaurant Havnen.")
        await line.until("det.")
        await line.hang_up("they")

    monkeypatch.setattr(deliver, "deliver", locked(deliver.deliver))
    row, _ = made(monkeypatch, person)
    assert row["state"] == store.DONE and row["cost"] is not None and "booked" in row["result"] and world.told == [] and calling.unfinished()
    monkeypatch.setattr(deliver, "deliver", world.deliver)
    asyncio.run(calling.tidy())
    assert "booked" in world.told[0] and not calling.unfinished()
    note = store.note
    monkeypatch.setattr(store, "note", locked(note, lambda _, fields: fields.get("state") == store.DONE))
    row, _ = made(monkeypatch, person)
    assert row["state"] == store.TALKING
    monkeypatch.setattr(store, "note", note)
    asyncio.run(calling.tidy())
    assert store.get(row["id"])["state"] == store.DONE and not calling.unfinished()


def test_a_database_that_is_locked_for_a_moment_changes_nothing(monkeypatch, world):
    async def person(line):
        await line.hang_up("they")

    monkeypatch.setattr(store, "note", locked(store.note, lambda _, fields: fields.get("state") == store.DONE, times=1))
    row, _ = made(monkeypatch, person)
    assert row["state"] == store.DONE and len(world.told) == 1


def test_he_hangs_up_in_the_middle(monkeypatch, world):
    async def person(line):
        await line.until("det.")
        assert await calling.stop()
        await asyncio.sleep(5)

    row, _ = made(monkeypatch, person)
    assert row["state"] == store.DONE and said.get(row["dialogue"])["why"] == "he"


def test_a_call_that_breaks_off_is_not_told_as_one_that_never_connected(monkeypatch, world):
    async def person(line):
        await line.until("det.")
        await line.hang_up("they")

    run = calling.holding.Talk.run

    async def breaks(self, line):
        await run(self, line)
        raise RuntimeError("something nobody thought of")

    monkeypatch.setattr(calling.holding.Talk, "run", breaks)
    row, _ = made(monkeypatch, person)
    assert row["state"] == store.DONE and "broke off in the middle" in world.told[0] and "did not go through" not in world.told[0]


def test_when_they_want_no_notes_he_is_told_to_call_himself(monkeypatch, world):
    async def person(line):
        await line.until("det.")
        await line.say("Jeg vil ikke have at du skriver det ned.")
        await line.until("snakken.")
        await asyncio.sleep(5)

    row, _ = made(monkeypatch, person)
    assert said.lines(row["dialogue"]) == [] and "deleted" in world.told[0]


def test_the_monthly_limit_counts_what_is_set_aside_and_one_call_goes_at_a_time():
    settings.set_setting("calls.month_cap", "1")
    first = calling.start(ASKED, {})
    with pytest.raises(asking.Problem, match="one at a time"):
        calling.start(ASKED, {})
    store.note(first, state=store.DONE)
    with pytest.raises(asking.Problem, match="limit"):
        calling.start(ASKED, {})
    store.note(first, cost=0.1)
    calling.start(ASKED, {})


def test_a_refused_call_leaves_his_yes_standing():
    with pytest.raises(gate.NotDone):
        tool.make({**ASKED, "number": "112"}, CTX)
    assert store.recent() == []


def test_a_restart_in_the_middle_hangs_up_and_the_call_counts_in_full(monkeypatch, world):
    phone = Phone(None)
    monkeypatch.setattr(calling, "phone", lambda: phone)
    call = calling.start(ASKED, {})
    left_by_another_hub(call)
    dialogue = said.begin("call", "x", "y", "da")
    store.note(call, state=store.TALKING, kept=json.dumps({"call": "x"}), dialogue=dialogue)
    said.add(dialogue, said.THEY, "Hej.")
    asyncio.run(calling.tidy())
    row = store.get(call)
    assert phone.let == [{"call": "x"}] and row["state"] == store.DONE and row["cost"] is None and store.spent() == row["expected"]
    assert "restarted" in world.told[0] and not calling.unfinished()


def test_a_call_that_was_never_dialled_is_not_made_after_a_restart(monkeypatch, world):
    phone = Phone(None)
    monkeypatch.setattr(calling, "phone", lambda: phone)
    call = calling.start(ASKED, {})
    left_by_another_hub(call)
    asyncio.run(calling.tidy())
    assert store.get(call)["cost"] == 0 and not phone.dialled and "before it was made" in world.told[0]


def test_a_clock_that_is_behind_dials_nobody_twice(monkeypatch, world):
    phone = Phone(nobody)
    monkeypatch.setattr(calling, "phone", lambda: phone)
    call = calling.start(ASKED, {})
    left_by_another_hub(call)
    store.note(call, state=store.TALKING, kept="{}", created=time.time() + 60)
    asyncio.run(calling.tidy())
    run(calling.one(store.get(call)))
    assert phone.let == [{}] and not phone.dialled and store.get(call)["state"] == store.DONE


def test_a_restart_while_a_call_is_summed_up_loses_nothing(monkeypatch, world):
    async def person(line):
        await line.say("Restaurant Havnen.")
        await line.until("det.")
        await line.hang_up("they")

    read = calling.summing.read

    async def summing(*_, **__):
        assert calling.restart_reasons()
        raise asyncio.CancelledError

    monkeypatch.setattr(calling.summing, "read", summing)
    with pytest.raises(asyncio.CancelledError):
        made(monkeypatch, person)
    assert world.told == [] and calling.unfinished()
    monkeypatch.setattr(calling.summing, "read", read)
    asyncio.run(calling.tidy())
    assert len(world.told) == 1 and "booked" in world.told[0] and not calling.unfinished() and not calling.restart_reasons()


def test_a_hang_up_nobody_confirmed_is_tried_again_and_counts_in_full(monkeypatch, client, world):
    async def person(line):
        await line.until("det.")
        await calling.stop()

    phone = Phone(person)
    phone.gone = False
    row, _ = made(monkeypatch, phone)
    assert row["state"] == store.DONE and row["kept"] and row["cost"] < row["expected"]
    assert store.spent() == row["expected"] and calling.unfinished()
    asyncio.run(calling.tidy())
    assert phone.let == []
    store.note(row["id"], ended=time.time() - calling.GRACE_S - 1)
    asyncio.run(calling.tidy())
    assert len(phone.let) == 1 and calling.unfinished()
    assert client.delete("/v1/calls/account").status_code == 409
    phone.gone = True
    asyncio.run(calling.tidy())
    assert len(phone.let) == 2 and not calling.unfinished() and store.spent() == row["expected"]


def test_a_hub_that_goes_down_stops_the_ringing(monkeypatch, world):
    rang = []

    class Slow(Phone):
        async def dial(self, *details, **more):
            try:
                await asyncio.sleep(40)
            finally:
                await asyncio.sleep(1)
                rang.append("let go")

    phone = Slow(nobody)
    monkeypatch.setattr(calling, "phone", lambda: phone)

    async def hold(dialogue, language, owner, brief, opening, agree="", more="", **how):
        return Talk(dialogue, FakeEars(), FakeVoice(), FakeMind(lambda _: "Tak."), Brief(language, owner, opening, Check(brief, agree), **how))

    monkeypatch.setattr(holding, "hold", hold)
    calling.start(ASKED, {})

    async def go():
        loop = asyncio.create_task(calling.keep())
        await asyncio.sleep(5)
        assert talk.live
        monkeypatch.setattr(loops, "running", {"calls": loop})
        await loops.end()
        assert loop.done()

    run(go())
    assert rang == ["let go"] and not talk.live


def test_the_price_of_a_call_stays_what_it_was_when_he_said_yes(monkeypatch, client):
    async def person(line):
        await line.until("det.")
        answers.append(client.delete("/v1/calls/account").status_code)
        answers.append(client.put("/v1/calls/account", json={"provider": "mifon", "user": "x", "password": "y"}).status_code)
        settings.set_setting("calls.price", "0.01")
        await asyncio.sleep(60)
        await line.hang_up("they")

    answers = []
    by_the_begun_minute("2")
    row, _ = made(monkeypatch, person, "[wait]")
    assert answers == [409, 409] and 4 < row["cost"] < 5 and client.delete("/v1/calls/account").status_code == 200


def test_a_company_of_his_own_is_counted_in_begun_minutes():
    price = {"begin": 0.0, "minute": 0.5, "whole": True}
    assert providers.cost(price, 61, 0) == 1.0 and providers.most(price, 10) == 6.0


def test_calls_switched_off_after_his_yes_are_not_made(monkeypatch, world):
    settings.set_setting("calls.use", "off")
    row, phone = made(monkeypatch, None)
    assert not phone.dialled and "turned off" in world.told[0] and row["cost"] == 0


@pytest.fixture
def client(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    app = FastAPI()
    app.include_router(routes.router)
    who = {"device": {"id": 1, "name": "phone", "waits": None}}
    app.dependency_overrides[routes.require_token] = lambda: who
    phone = Phone(None)
    monkeypatch.setattr(calling, "phone", lambda: phone)
    client = TestClient(app)
    client.who, client.phone = who, phone
    return client


def test_he_signs_in_to_a_phone_account_and_the_password_never_comes_back(client):
    client.delete("/v1/calls/account")
    assert client.get("/v1/calls").json()["account"] is False
    assert client.put("/v1/calls", json={"on": True}).status_code == 409
    body = {"provider": "zadarma", "user": "1234", "password": "wrong", "caller": "32 12 34 56"}
    assert "password is wrong" in client.put("/v1/calls/account", json=body).json()["detail"] and not providers.keyed()
    found = client.put("/v1/calls/account", json={**body, "password": "a-good-password"})
    assert found.status_code == 200 and "a-good-password" not in found.text and client.phone.checked[-1].caller == "+4532123456"
    assert client.put("/v1/calls", json={"on": True, "month_cap": 8, "most_minutes": 5}).json()["month_cap"] == 8
    assert providers.keyed() and "a-good-password" not in json.dumps(settings.get_all())


def test_a_busy_database_holds_up_nobody_while_he_signs_in(monkeypatch, client):
    kept, keep = [], routes.keep_account
    monkeypatch.setattr(routes, "keep_account", lambda *details: kept.append(asyncio._get_running_loop()) or keep(*details))
    assert client.put("/v1/calls/account", json={"provider": "zadarma", "user": "1234", "password": "a-good-password"}).status_code == 200
    assert kept == [None]


def test_only_he_changes_anything_and_anybody_turns_it_off(client):
    client.who.clear()
    client.who["master"] = True
    assert client.put("/v1/calls", json={"month_cap": 90}).status_code == 403
    assert client.put("/v1/calls", json={"on": False, "month_cap": 90}).status_code == 403
    assert client.put("/v1/calls/account", json={"provider": "zadarma", "user": "x", "password": "y"}).status_code == 403
    assert client.delete("/v1/calls/account").status_code == 403
    assert client.put("/v1/calls", json={"on": False}).json()["on"] is False
    assert client.post("/v1/calls/hang-up").status_code == 409


def test_numbers_abroad_go_on_the_list_whole(client):
    assert client.put("/v1/calls", json={"abroad": [{"number": "20123456", "price": 0.1}]}).status_code == 400
    assert client.put("/v1/calls", json={"abroad": [{"number": "0046 8 123 45 67", "price": 0.1}]}).json()["abroad"] == [{"number": "+4681234567", "price": 0.1}]


def test_the_brain_reads_a_call_back(monkeypatch):
    async def person(line):
        await line.until("det.")
        await line.hang_up("they")

    row, _ = made(monkeypatch, person)
    found = json.loads(tool.follow({"do": "read"}, CTX))
    assert found["call"] == row["id"] and "AI-assistent" in found["said"]
    assert devices.his({"device": None}) is False
