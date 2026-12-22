"""Online meetings, the hub's side (hub/parts/meetings): the card, a whole meeting with made-up people, the notes, and the line to the seat. The
seat itself is tested in test_meeting_box.py."""

import asyncio
import contextlib
import datetime as dt
import json
import sqlite3
import time
import types

import pytest
from fakedialogue import FakeEars, FakeLine, FakeMind, FakeVoice, run

from hub import db, deliver, events, gate, owner, parts, settings, think
from hub.parts.artifacts import artifacts
from hub.parts.browser import link as browser
from hub.parts.connections import keyring
from hub.parts.dialogue import holding, talk
from hub.parts.dialogue import store as said
from hub.parts.dialogue.checking import Check
from hub.parts.dialogue.line import FRAME
from hub.parts.dialogue.talk import Brief, Talk
from hub.parts.meetings import PART, asking, notes, routes, seats, setup, sitting, store, tool
from hub.parts.meetings.words import NAMES

LINK = "https://meet.google.com/abc-defg-hij"
ASKED = {"link": f"{LINK}?authuser=1", "title": "Weekly plan", "may_say": "He is back on Monday."}
CTX = types.SimpleNamespace(conv="main", guard="main", turn="t", persona="diablo", brain="api")
FOUND = {"result": "The budget is 40,000, and you send the numbers.", "decisions": ["The budget is 40,000."], "todo": [{"who": "Alex", "what": "sends the numbers", "by": "Friday"}, {"who": "", "what": "book a room", "by": ""}],
         "open": [], "topics": [{"title": "Budget", "points": ["Bo wants 40,000.", " "]}, {"title": "Nothing", "points": []}]}


class Room(FakeLine):
    """A meeting whose people the script plays."""

    def __init__(self, script):
        super().__init__(script)
        self.names, self.state, self.on_chat = ["Bo", "Karen"], "in", None


@pytest.fixture(autouse=True)
def world(tmp_path, monkeypatch):
    db.init(str(tmp_path / "hub.db"))
    monkeypatch.setenv("DIABLO_CONNECTION_KEYS", str(tmp_path / "keys" / "connections.json"))
    told, changes = [], []

    async def deliver_(text, *_, **more):
        told.append((text, more))

    monkeypatch.setattr(deliver, "deliver", deliver_)
    monkeypatch.setattr(events, "publish", changes.append)
    monkeypatch.setattr(holding, "lacks", lambda: [])
    monkeypatch.setattr(owner, "full_name", lambda: "Alex Example")
    monkeypatch.setattr(owner, "called", lambda: "Alex")
    monkeypatch.setattr(think, "ask", lambda *_, **__: FOUND)
    paired("http://203.0.113.5:8764")
    sitting._going.update(loop=None, wake=None, meeting="", talk=None, joining=None, stopped="")
    monkeypatch.setattr(said, "TRIES", (0.1, 0.1))
    talk.live.clear()
    yield types.SimpleNamespace(told=told, changes=changes)
    talk.live.clear()


def paired(address):
    keyring.put(seats.KEYS, address, "a-key-of-the-tests")
    settings.set_setting("meetings.address", address)
    settings.set_setting("meetings.box", "laptop")


def sat(monkeypatch, script, answers="Tak.", arguments=None, beside=None):
    """Has him sit in one meeting, from the tool to what he is told. `script` is who is there, or a Problem. `beside` runs at the same time."""
    seen = types.SimpleNamespace(line=None, joined=[], minds=[])

    async def join(link, name, notice, on_state=None):
        seen.joined.append((link, name, notice))
        await asyncio.sleep(2)
        if isinstance(script, Exception):
            raise script
        seen.line = Room(script)
        return seen.line

    async def hold(dialogue, language, whose, brief, opening, agree="", more="", **how):
        seen.brief = holding.told(language, whose, brief, agree, more)
        seen.mind = FakeMind(answers if callable(answers) else lambda _: answers)
        held = Talk(dialogue, FakeEars(), FakeVoice(), seen.mind, Brief(language, whose, opening, Check(brief, agree, whose), **how))
        await held.prepare()
        return held

    monkeypatch.setattr(seats, "join", join)
    monkeypatch.setattr(holding, "hold", hold)
    meeting = sitting.start(arguments or ASKED, {})

    async def go():
        await asyncio.gather(sitting.one(store.get(meeting)), *([beside(seen)] if beside else []))

    run(go())
    return store.get(meeting), seen


async def nobody(line):
    raise AssertionError("nobody should be there")


async def joining(seen):
    while not seen.joined:
        await asyncio.sleep(0.1)


def locked(work, when=lambda _: True, times=100):
    """The same work, on a database that is locked so many times."""
    left = [times]

    def tried(*details, **fields):
        if left[0] and when(fields):
            left[0] -= 1
            raise sqlite3.OperationalError("database is locked")
        return work(*details, **fields)

    return tried


def test_the_card_says_which_meeting_the_name_they_see_and_what_he_tells():
    card = asking.card({**ASKED, "at": f"{dt.datetime.now() + dt.timedelta(days=1):%Y-%m-%dT14:00}"})
    fields = {each["label"]: each["value"] for each in card["fields"]}
    assert card["question"] == "Join Weekly plan?" and fields["Where"] == "Google Meet" and fields["Link"] == LINK and fields["When"].endswith("14:00")
    assert fields["Name they see"] == "Diablo, AI assistant for Alex Example"
    assert "He is back on Monday." in card["body"] and "AI-assistent" in card["body"] and "sletter jeg noterne" in card["body"]


def test_a_passcode_in_the_link_stays_off_the_card():
    card = asking.card({**ASKED, "link": "https://example-org.zoom.us/j/12345678901?pwd=aB3.1"})
    assert "aB3.1" not in json.dumps(card)


@pytest.mark.parametrize("change", [{"link": "https://example.com/meet"}, {"link": ""}, {"title": ""}, {"language": "fr"}, {"at": "tomorrow"}, {"at": "2020-01-01T10:00"}, {"at": "2099-01-01T10:00"}, {"may_say": "x" * 1300}])
def test_what_is_no_meeting_is_refused(change):
    with pytest.raises(asking.Problem):
        asking.wanted({**ASKED, **change})


def test_a_long_name_still_says_that_he_is_an_assistant(monkeypatch):
    monkeypatch.setattr(owner, "full_name", lambda: "Alexander Bartholomew Montgomery Example-Sometown")
    assert asking.shown() == "Diablo, AI assistant for Alex"
    monkeypatch.setattr(owner, "called", lambda: "A" * 60)
    assert asking.shown() == "Diablo, AI assistant"


def test_he_joins_only_after_a_yes_to_exactly_that_meeting():
    join = next(each for each in PART.tools if each.name == "meeting_join")
    assert gate.does(join, ASKED) == gate.SPEAK and gate.asks(join, ASKED) and not join.to
    assert gate.digest(join, ASKED, asking.card(ASKED)) != gate.digest(join, {**ASKED, "may_say": "More."}, asking.card({**ASKED, "may_say": "More."}))


def test_he_listens_answers_when_his_name_is_said_and_gives_him_the_notes(monkeypatch, world):
    async def people(line):
        line.name = "Bo"
        await line.say("Budgettet er 40000 kroner.")
        await asyncio.sleep(3)
        line.name = "Karen"
        await line.say("Diablo, hvad sagde Bo?")
        await line.until("40000")
        await asyncio.sleep(2)
        await line.say("Fint. Vi ses.")
        await asyncio.sleep(3)
        await line.hang_up("they")

    row, seen = sat(monkeypatch, people, "Bo sagde 40000 kroner.")
    assert seen.joined == [("https://meet.google.com/abc-defg-hij?hl=en", "Diablo, AI assistant for Alex Example", asking.wanted(ASKED).notice)]
    assert [(each["who"], each["name"], each["text"]) for each in said.lines(row["dialogue"])] == [
        ("they", "Bo", "Budgettet er 40000 kroner."), ("they", "Karen", "Diablo, hvad sagde Bo?"), ("he", "", "Bo sagde 40000 kroner."), ("they", "Karen", "Fint. Vi ses.")]
    assert len(seen.mind.asked) == 1 and "Bo: Budgettet" in seen.mind.asked[0]
    kept = artifacts.whole(row["artifact"])
    text = json.dumps(kept, ensure_ascii=False)
    assert "Weekly plan" in text and "**Alex**: sends the numbers (Friday)" in text and "Bo, Karen" in text and "Nothing" not in text
    (words, more), = world.told
    assert words == "I was in Weekly plan. The budget is 40,000, and you send the numbers. The notes are here."
    assert more["objects"][0]["artifact"] == row["artifact"] and more["meta"] == {"brought": "an online meeting"}
    assert row["state"] == store.DONE and not talk.live and not any("Budget" in str(each) for each in world.changes)


def test_he_knows_nothing_about_him_but_what_the_card_says(monkeypatch):
    async def people(line):
        await line.hang_up("they")

    _, seen = sat(monkeypatch, people)
    assert "He is back on Monday." in seen.brief and "Weekly plan" in seen.brief and "agree to nothing" in seen.brief


def test_he_leaves_when_somebody_tells_him_to(monkeypatch):
    async def people(line):
        await line.say("Diablo, du må gerne gå nu.")
        await asyncio.sleep(30)

    row, seen = sat(monkeypatch, people, "Det gør jeg. Farvel. [hang up]")
    assert said.get(row["dialogue"])["why"] == "he" and "Farvel." in seen.line.hears()


@pytest.mark.parametrize("aloud", [True, False])
def test_when_somebody_wants_no_notes_they_are_deleted_and_he_goes(monkeypatch, world, aloud):
    async def people(line):
        line.name = "Bo"
        await line.say("Budgettet er 40000 kroner.")
        await asyncio.sleep(3)
        if aloud:
            await line.say("Jeg vil ikke have at du skriver det ned.")
        else:
            line.on_chat("Karen", "No notes, please.")
        await asyncio.sleep(30)

    row, seen = sat(monkeypatch, people)
    assert said.lines(row["dialogue"]) == [] and not row["artifact"] and "deleted my notes" in world.told[0][0]
    assert "sletter mine noter" in seen.line.written[-1] and seen.line.hears() == ""


def test_what_is_written_in_the_chat_counts_as_said(monkeypatch):
    async def people(line):
        line.on_chat("Karen", "Budgettet er 40000.")
        line.on_chat("Bo", "Diablo, hvornår er han tilbage?")
        await line.answered()
        await line.hang_up("they")

    row, seen = sat(monkeypatch, people, "På mandag.")
    assert [each["text"] for each in said.lines(row["dialogue"])] == ["Budgettet er 40000.", "Diablo, hvornår er han tilbage?", "På mandag."] and "Karen: Budgettet er 40000." in seen.mind.asked[0]


@pytest.mark.parametrize("code, words", [("refused", "did not let me in"), ("sign_in", "signed in"), ("captcha", "proof that I am a person"), ("nobody", "half an hour"), ("box_away", "laptop"), ("strange", "broke down")])
def test_when_he_is_not_let_in_he_says_why(monkeypatch, world, code, words):
    row, _ = sat(monkeypatch, browser.Problem(code))
    assert row["state"] == store.FAILED and world.told[0][0].startswith("I did not get into Weekly plan.") and words in world.told[0][0]


def test_he_calls_it_off_while_he_waits_to_be_let_in(monkeypatch, world):
    before = sitting.one

    async def one(row):
        async def soon():
            await asyncio.sleep(1)
            assert await sitting.stop()

        await asyncio.gather(before(row), soon())

    monkeypatch.setattr(sitting, "one", one)
    row, _ = sat(monkeypatch, None)
    assert row["state"] == store.FAILED and "called it off" in world.told[0][0]


def test_he_leaves_at_the_longest_time_without_a_word_out_loud(monkeypatch):
    settings.set_setting("meetings.most_hours", "0.5")

    async def people(line):
        await asyncio.sleep(3000)

    row, seen = sat(monkeypatch, people)
    assert said.get(row["dialogue"])["why"] == "limit" and seen.line.hears() == "" and "forlade" in seen.line.written[-1]


def test_a_meeting_waits_for_its_time_and_can_be_called_off(monkeypatch):
    later = f"{dt.datetime.now(owner.zone()) + dt.timedelta(hours=2):%Y-%m-%dT%H:%M}"
    meeting = sitting.start({**ASKED, "at": later}, {})
    assert store.in_state(store.COMING)[0]["at"] > time.time() + 7000 and not sitting.unfinished()
    with pytest.raises(asking.Problem, match="already"):
        sitting.start({**ASKED, "at": later}, {})
    row = store.get(meeting)
    assert sitting.call_off(meeting) and not sitting.call_off(meeting)
    run(sitting.one(row))
    assert store.get(meeting)["state"] == store.CALLED_OFF


def test_the_loop_joins_when_it_begins(monkeypatch):
    begun = []

    async def one(row):
        begun.append(row["id"])
        store.note(row["id"], state=store.DONE)

    monkeypatch.setattr(sitting, "one", one)

    async def work():
        keeping = asyncio.create_task(sitting.keep())
        await asyncio.sleep(0.05)
        meeting = await asyncio.to_thread(sitting.start, ASKED, {})
        for _ in range(100):
            if begun:
                break
            await asyncio.sleep(0.02)
        keeping.cancel()
        assert begun == [meeting]

    asyncio.run(work())


def test_a_restart_in_the_middle_leaves_and_keeps_the_notes_so_far(monkeypatch, world):
    left = []

    async def let_go():
        left.append(True)

    monkeypatch.setattr(seats, "let_go", let_go)
    meeting, dialogue = sitting.start(ASKED, {}), said.begin("meeting", "x", "x", "da")
    store.note(meeting, state=store.THERE, run="another", created=time.time() + 60, dialogue=dialogue, joined=time.time())
    said.add(dialogue, said.THEY, "Budgettet er 40000.", "Bo")
    asyncio.run(sitting.tidy())
    assert left and "restarted" in world.told[0][0] and store.get(meeting)["artifact"] and not sitting.unfinished()


def test_a_restart_while_the_notes_are_written_loses_nothing(monkeypatch, world):
    async def people(line):
        await line.say("Budgettet er 40000 kroner.")
        await asyncio.sleep(3)
        await line.hang_up("they")

    read = sitting.notes.read

    async def reading(_):
        assert sitting.restart_reasons()
        raise asyncio.CancelledError

    monkeypatch.setattr(sitting.notes, "read", reading)
    with pytest.raises(asyncio.CancelledError):
        sat(monkeypatch, people)
    assert not world.told and sitting.unfinished()
    monkeypatch.setattr(sitting.notes, "read", read)
    asyncio.run(sitting.tidy())
    assert len(world.told) == 1 and store.recent()[0]["artifact"] and not sitting.unfinished() and not sitting.restart_reasons()


@pytest.mark.parametrize("how", ["leave", "off", "part off"])
def test_he_is_called_back_while_nobody_has_let_him_in(monkeypatch, world, how):
    async def soon(seen):
        await joining(seen)
        waiting, = talk.live.values()
        assert said.get(waiting.id)["began"] is None
        if how == "leave":
            return await waiting.stop()
        sitting._going["loop"] = asyncio.get_running_loop()
        key = "meetings.use" if how == "off" else "components.meetings"
        settings.set_setting(key, "off")
        for hook in parts.hooks("setting changed"):
            hook(key)

    row, seen = sat(monkeypatch, nobody, beside=soon)
    assert row["state"] == store.FAILED and seen.line is None and "called it off" in world.told[0][0] and not talk.live


def test_he_is_called_back_the_moment_he_is_let_in(monkeypatch, world):
    before = sitting.joined

    async def joined(*details):
        line = await before(*details)
        assert await sitting.stop()
        return line

    monkeypatch.setattr(sitting, "joined", joined)
    row, seen = sat(monkeypatch, nobody)
    assert seen.line.ended == "he" and row["state"] == store.FAILED


def test_a_locked_database_neither_leaves_him_there_nor_ends_the_loop(monkeypatch, world):
    async def people(line):
        await line.say("Budgettet er 40000 kroner.")
        await asyncio.sleep(3)
        await line.hang_up("they")

    note = store.note
    monkeypatch.setattr(store, "note", locked(note, lambda fields: fields.get("state") in (store.THERE, store.DONE)))
    row, seen = sat(monkeypatch, people)
    assert row["state"] == store.JOINING and seen.line.ended == "they" and not world.told
    monkeypatch.setattr(store, "note", note)
    asyncio.run(sitting.tidy())
    assert not sitting.unfinished() and len(world.told) == 1
    heard = deliver.deliver
    monkeypatch.setattr(deliver, "deliver", locked(heard))
    row, _ = sat(monkeypatch, people)
    assert row["state"] == store.DONE and row["artifact"] and len(world.told) == 1 and sitting.unfinished()
    monkeypatch.setattr(deliver, "deliver", heard)
    asyncio.run(sitting.tidy())
    assert len(world.told) == 2 and store.get(row["id"])["artifact"] == row["artifact"] and not sitting.unfinished()


def test_one_that_began_long_ago_is_not_joined_when_the_hub_comes_back(monkeypatch, world):
    monkeypatch.setattr(asking, "moment", lambda *_: time.time() - 7200)
    meeting = sitting.start(ASKED, {})
    store.note(meeting, created=time.time() - 9000)
    asyncio.run(sitting.one(store.get(meeting)))
    assert "too late" in world.told[0][0]


def test_the_notes_are_a_plain_document():
    row = {"joined": 1000.0, "at": 0, "service": "zoom", "people": [], "title": "x"}
    text = notes.written(row, FOUND, 4600.0)
    assert "Zoom" in text.splitlines()[0] and [each for each in text.splitlines() if each.startswith("## ")] == ["## Decisions", "## Who does what", "## Notes"] and "- book a room" in text


class Service:
    """The seat's service as box/service.py speaks, without a browser."""

    def __init__(self):
        self.got, self.lines, self.stopped = [], [], 0
        self.refuse = None

    async def __aenter__(self):
        from websockets.asyncio.server import serve

        self.server = await serve(self.line, "127.0.0.1", 0)
        settings.set_setting("meetings.address", f"http://127.0.0.1:{self.server.sockets[0].getsockname()[1]}")
        keyring.put(seats.KEYS, seats.address(), "a-key-of-the-tests")
        return self

    async def __aexit__(self, *_):
        self.server.close()
        await self.server.wait_closed()

    async def line(self, socket):
        assert socket.request.headers[seats.HEADER] == "a-key-of-the-tests" and socket.request.path == "/line?seat=s1"
        self.lines.append(socket)
        with contextlib.suppress(Exception):
            async for got in socket:
                self.got.append(got if isinstance(got, bytes) else json.loads(got))
                if self.got[-1] == {"kind": "leave"}:
                    await self.tell(kind="state", state="ended", why="he")

    async def tell(self, **what):
        await self.lines[-1].send(json.dumps(what))

    async def until(self, ready):
        for _ in range(400):
            if ready():
                return
            await asyncio.sleep(0.01)
        raise AssertionError(f"it did not come: {self.got}")


def seated(work, **clock):
    async def go():
        async with Service() as service:
            line = seats.SeatLine("s1", "I take notes.", **clock)
            try:
                await service.until(lambda: service.lines)
                await work(service, line)
            finally:
                line.work.cancel()
                await asyncio.gather(line.work, return_exceptions=True)

    asyncio.run(go())


def test_the_line_carries_sound_both_ways_and_knows_what_is_left():
    async def work(service, line):
        await service.tell(kind="state", state="in", why="")
        await line.arrive()
        await service.lines[-1].send(b"\x01\x00" * (FRAME // 2))
        assert await anext(aiter(line.heard())) == b"\x01\x00" * (FRAME // 2)
        line.play(b"\x02\x00" * 12000)
        assert 1.4 < line.left() <= 1.5
        await service.until(lambda: sum(len(each) for each in service.got if isinstance(each, bytes)) == 24000)
        assert 1 < line.hush() <= 1.5 and line.left() == 0
        await service.until(lambda: {"kind": "hush"} in service.got)
        await line.hang_up("limit")
        assert line.ended == "limit" and service.got[-1] == {"kind": "leave"}

    seated(work)


def test_who_speaks_is_known_a_moment_longer_and_newcomers_are_told_too():
    now = [0.0]

    async def work(service, line):
        await service.tell(kind="state", state="in", why="")
        await line.arrive()
        await service.tell(kind="people", names=["Bo"])
        await service.tell(kind="speaker", who="Bo")
        await service.tell(kind="speaker", who="")
        await service.tell(kind="chat", who="Bo", text="Hi")
        await service.until(lambda: line.waiting)
        heard = []
        line.on_chat = lambda *each: heard.append(each)
        line.chat()
        assert line.speaker() == "Bo" and heard == [("Bo", "Hi")] and line.names == ["Bo"]
        now[0] = 100
        assert line.speaker() == ""
        await service.tell(kind="people", names=["Bo", "Karen"])
        await service.until(lambda: {"kind": "chat", "text": "I take notes."} in service.got)
        await service.tell(kind="people", names=["Bo"])
        await service.tell(kind="people", names=["Bo", "Karen"])
        await service.tell(kind="speaker", who="Karen")
        await service.until(lambda: line.speaker() == "Karen")
        assert service.got.count({"kind": "chat", "text": "I take notes."}) == 1

    seated(work, clock=lambda: now[0])


def test_he_leaves_when_everybody_else_is_gone_and_waits_longer_for_the_first():
    now = [0.0]

    async def work(service, line):
        await service.tell(kind="state", state="alone", why="")
        await line.arrive()
        now[0] = seats.ALONE_S + 1
        await service.lines[-1].send(bytes(FRAME))
        await asyncio.sleep(0.05)
        assert not line.ended
        await service.tell(kind="state", state="in", why="")
        await service.tell(kind="people", names=["Bo"])
        await service.tell(kind="state", state="alone", why="")
        await service.until(lambda: line.names and line.empty_since)
        now[0] += seats.ALONE_S + 1
        await service.lines[-1].send(bytes(FRAME))
        await service.until(lambda: line.ended)
        assert line.ended == "alone"
        await service.until(lambda: {"kind": "leave"} in service.got)

    seated(work, clock=lambda: now[0])


@pytest.mark.parametrize("state, why, code, ended", [("refused", "", "refused", "they"), ("refused", "nobody", "nobody", "they"), ("sign_in", "", "sign_in", "they"), ("captcha", "", "captcha", "they"),
                                                      ("ended", "", "early", "they"), ("crashed", "slow", "crashed", "lost")])
def test_an_end_before_he_is_in_says_what_it_was(state, why, code, ended):
    async def work(service, line):
        await service.tell(kind="state", state=state, why=why)
        with pytest.raises(browser.Problem) as problem:
            await line.arrive()
        assert problem.value.code == code and line.ended == ended

    seated(work)


def test_a_line_that_breaks_is_taken_up_again_and_given_up_in_the_end(monkeypatch):
    monkeypatch.setattr(seats, "AGAIN_S", 0.02)
    monkeypatch.setattr(seats, "BACK_S", 0.2)

    async def work(service, line):
        await service.tell(kind="state", state="in", why="")
        await line.arrive()
        await service.lines[-1].close()
        await service.until(lambda: len(service.lines) == 2)
        await service.lines[-1].send(bytes(FRAME))
        assert await anext(aiter(line.heard())) == bytes(FRAME) and not line.ended
        service.server.close()
        await service.lines[-1].close()
        await service.until(lambda: line.ended)
        assert line.ended == "lost" and [piece async for piece in line.heard()] == []

    seated(work)


@pytest.fixture
def client(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    app = FastAPI()
    app.include_router(routes.router)
    who = {"device": {"id": 1, "name": "phone", "waits": None}}
    app.dependency_overrides[routes.require_token] = lambda: who
    client = TestClient(app)
    client.who = who
    return client


def test_the_page_shows_no_link_and_no_key(client):
    sitting.start({**ASKED, "link": "https://zoom.us/j/12345678901?pwd=aB3.1", "at": f"{dt.datetime.now(owner.zone()) + dt.timedelta(hours=2):%Y-%m-%dT%H:%M}"}, {})
    found = client.get("/v1/meetings")
    assert found.json()["coming"][0]["title"] == "Weekly plan" and found.json()["ready"] and found.json()["box"] == "laptop"
    assert "zoom.us" not in found.text and "aB3.1" not in found.text and "a-key-of-the-tests" not in found.text
    meeting = found.json()["coming"][0]["id"]
    assert client.delete(f"/v1/meetings/coming/{meeting}").json()["coming"] == [] and client.delete(f"/v1/meetings/coming/{meeting}").status_code == 404


def test_only_he_changes_anything_and_anybody_may_leave(client):
    client.who.clear()
    client.who["master"] = True
    assert client.put("/v1/meetings", json={"on": True}).status_code == 403 and client.put("/v1/meetings", json={"most_hours": 2}).status_code == 403
    assert client.post("/v1/meetings/setup").status_code == 403
    assert client.put("/v1/meetings", json={"on": False}).json()["ready"] is False
    assert client.post("/v1/meetings/leave").status_code == 409


def test_it_is_set_up_beside_his_browser_and_counts_only_once_it_ran(monkeypatch):
    keyring.drop(seats.KEYS)
    ran = []

    def installer(name, parcel, stage):
        ran.append((name, sorted(each.name for each in parcel), stage))
        return {"address": "http://203.0.113.5:8764", "key": "new-key-of-the-tests"}

    def ask(path, body=None, wait=0, at=None):
        if len(ran) == 1:
            raise browser.Problem("no_start")

    monkeypatch.setattr(setup.browser_setup, "run", installer)
    monkeypatch.setattr(seats, "ask", ask)
    with pytest.raises(browser.Problem):
        setup.install("laptop")
    assert not seats.ready()
    setup.install("laptop")
    assert seats.ready() and seats.key() == "new-key-of-the-tests" and not setup.outdated()
    assert ran[0][0] == "laptop" and {"install.sh", "service.py", "outfit.sh", "sound.js"} <= set(ran[0][1]) and ran[0][2] == ".cache/diablo-meeting"


def test_the_brain_reads_a_meeting_back_leaves_and_calls_off(monkeypatch):
    async def people(line):
        line.name = "Bo"
        await line.say("Budgettet er 40000 kroner.")
        await asyncio.sleep(3)
        await line.hang_up("they")

    row, _ = sat(monkeypatch, people)
    coming = sitting.start({**ASKED, "at": f"{dt.datetime.now(owner.zone()) + dt.timedelta(hours=2):%Y-%m-%dT%H:%M}"}, {})
    found = json.loads(tool.follow({"do": "read"}, CTX))
    assert found["meeting"] == row["id"] and "Bo: Budgettet" in found["said"] and found["coming"][0]["meeting"] == coming
    asked = []

    def send(method, url, **_):
        asked.append((method, url.rpartition("/v1/")[2]))
        return types.SimpleNamespace(status_code=200)

    assert tool.follow({"do": "leave"}, CTX, send) == "left it" and tool.follow({"do": "call off", "meeting": f"{coming}/../x"}, CTX, send) == "called off"
    assert asked == [("POST", "meetings/leave"), ("DELETE", f"meetings/coming/{coming}x")]


def test_he_answers_to_his_name_as_it_is_heard():
    assert all(talk.named_in(text, NAMES) for text in ("Diablo, er du der?", "Hvad siger du, Diabolo?", "diablo"))
    assert not talk.named_in("Det er diabolsk.", NAMES)
