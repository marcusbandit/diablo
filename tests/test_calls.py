"""Phone calls (hub/parts/calls): which numbers, what the card says, what it costs, and a whole call against a made-up person."""

import asyncio
import json
import types

import pytest
from fakedialogue import FakeEars, FakeLine, FakeMind, FakeVoice, run

from hub import db, deliver, devices, events, gate, settings, think, tools
from hub.parts.calls import PART, asking, calling, numbers, providers, routes, store, tool
from hub.parts.connections import keyring
from hub.parts.dialogue import holding, talk
from hub.parts.dialogue import store as said
from hub.parts.dialogue.checking import Check
from hub.parts.dialogue.talk import Brief, Talk

ASKED = {"who": "Restaurant Havnen", "number": "20 12 34 56", "why": "et bord på fredag", "task": "Book a table for four on Friday at 19.", "may_say": "The name is Alex Example."}
CTX = types.SimpleNamespace(conv="main", guard="main", turn="t", persona="diablo", brain="api")


class Problem(Exception):
    def __init__(self, code):
        self.code = code


class Phone:
    """Stands where the line does. `script` is who answers, or a Problem."""

    Problem = Problem

    def __init__(self, script):
        self.script, self.dialled, self.let, self.checked = script, [], [], []
        self.line = None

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
        self.line = FakeLine(self.script)
        self.line.on_kept = on_kept
        return self.line

    async def let_go(self, account, kept):
        self.let.append(kept)
        return True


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
    calling._going.update(loop=None, wake=None, call="", talk=None, dialling=None, stopped=False)
    talk.live.clear()
    return types.SimpleNamespace(told=told, changes=changes)


def made(monkeypatch, script, answers="Tak. [hang up]", arguments=None):
    """Has one call made, from the tool to what he is told."""
    phone = Phone(script)
    monkeypatch.setattr(calling, "phone", lambda: phone)

    async def hold(dialogue, language, owner, brief, opening, agree="", more="", **how):
        phone.brief = holding.told(language, owner, brief, agree, more)
        held = Talk(dialogue, FakeEars(), FakeVoice(), FakeMind(answers if callable(answers) else lambda _: answers), Brief(language, owner, opening, Check(brief + opening, agree), **how))
        await held.prepare()
        return held

    monkeypatch.setattr(holding, "hold", hold)
    call = calling.start(arguments or ASKED, {})
    run(calling.one(store.get(call)))
    return store.get(call), phone


@pytest.mark.parametrize("text, full", [("20 12 34 56", "+4520123456"), ("+45 33-12-34-56", "+4533123456"), ("0045 70 12 34 56", "+4570123456"), ("(80) 12 34 56", "+4580123456")])
def test_an_ordinary_number_is_called(text, full):
    assert numbers.checked(text).full == full


@pytest.mark.parametrize("text", ["112", "+45112", "0045 112", "+45 1 1 2", "114", "1813", "118", "90 12 34 56", "+4590123456", "0045 9012 3456", "3712 3456 7890", "37 12 34 56", "116117", "10 12 34 56",
                                  "+46 8 123 45 67", "0046812345678", "+1 900 123 4567", "tel:20123456", "20123456;ext=1", "20123456,,1", "+4520123456@example.com", "++4520123456", "", "2012345", "201234567", "٢٠١٢٣٤٥٦", None])
def test_every_other_number_is_refused(text):
    with pytest.raises(numbers.Refused):
        numbers.checked(text)


def test_a_number_abroad_is_called_once_he_put_it_on_the_list():
    assert numbers.checked("+46 8 123 45 67", {"+4681234567": 0.1}).kind == numbers.ABROAD
    settings.set_setting("calls.abroad", json.dumps([{"number": "+4681234567", "price": 0.1}]))
    assert asking.wanted({**ASKED, "number": "+4681234567"})[1] == 1.5


def test_the_card_says_who_the_number_why_what_he_may_say_and_the_highest_price():
    card = asking.card({**ASKED, "may_agree": "A deposit of 200 kr."})
    fields = {each["label"]: each["value"] for each in card["fields"]}
    assert fields == {"Who": "Restaurant Havnen", "Number": "+45 20 12 34 56", "Why": "et bord på fredag", "Language": "Danish", "At most": "10 minutes", "Highest price": "€0.80"}
    assert "Book a table for four" in card["body"] and "Alex Example" in card["body"] and "deposit of 200" in card["body"] and "AI-assistent" in card["body"]


def test_the_buttons_of_the_card_say_what_they_do():
    made_tool = tools.get("call_make")
    shown = gate.card(made_tool, ASKED, gate.MONEY)
    assert [each["label"] for each in shown["options"]] == ["Call", "Don't call"] and shown["money"]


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


def test_no_standing_order_is_given_a_call():
    from hub.parts.orders import authority

    assert "call_make" not in (*authority.READS, *authority.ACTS, *authority.OUTWARD)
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


def test_he_hangs_up_while_it_rings(monkeypatch, world):
    async def person(line):
        raise AssertionError("nobody should be on the line")

    before = calling.one

    async def one(row):
        async def soon():
            await asyncio.sleep(1)
            assert await calling.stop()

        await asyncio.gather(before(row), soon())

    monkeypatch.setattr(calling, "one", one)
    row, _ = made(monkeypatch, person)
    assert row["state"] == store.FAILED and "stopped" in world.told[0]


def test_he_hangs_up_in_the_middle(monkeypatch, world):
    async def person(line):
        await line.until("det.")
        assert await calling.stop()
        await asyncio.sleep(5)

    row, _ = made(monkeypatch, person)
    assert row["state"] == store.DONE and said.get(row["dialogue"])["why"] == "he"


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
    monkeypatch.setattr(calling, "BORN", 2_000_000_000_000.0)
    call = calling.start(ASKED, {})
    dialogue = said.begin("call", "x", "y", "da")
    store.note(call, state=store.TALKING, kept=json.dumps({"call": "x"}), dialogue=dialogue)
    said.add(dialogue, said.THEY, "Hej.")
    asyncio.run(calling.recover())
    row = store.get(call)
    assert phone.let == [{"call": "x"}] and row["state"] == store.DONE and row["cost"] is None and store.spent() == row["expected"]
    assert "restarted" in world.told[0] and not calling.unfinished()


def test_a_call_that_was_never_dialled_is_not_made_after_a_restart(monkeypatch, world):
    phone = Phone(None)
    monkeypatch.setattr(calling, "phone", lambda: phone)
    monkeypatch.setattr(calling, "BORN", 2_000_000_000_000.0)
    call = calling.start(ASKED, {})
    asyncio.run(calling.recover())
    assert store.get(call)["cost"] == 0 and not phone.dialled and "before it was made" in world.told[0]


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
