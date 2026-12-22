"""What a conversation is made of (hub/parts/dialogue): the voice against a voice service on this machine, the mind against a claude that is a script, the
quiet, and the routes."""

import asyncio
import sys
import textwrap

import pytest
from fakecartesia import FakeCartesia

from hub import db, events, settings
from hub.parts.dialogue import holding, keeping, mind, routes, store, talk
from hub.parts.dialogue.line import FRAME, RATE, SILENCE, seconds
from hub.parts.dialogue.quiet import Quiet, wav
from hub.parts.dialogue.voice import Mute, Streamed, Whole

LOUD = (b"\x00\x10" + b"\x00\xf0") * (FRAME // 4)


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    db.init(str(tmp_path / "hub.db"))
    monkeypatch.setattr(events, "publish", lambda event: None)
    monkeypatch.setitem(settings.DEFAULTS, "tts_api_key", "test-key") if hasattr(settings, "DEFAULTS") else None
    talk.live.clear()
    yield
    talk.live.clear()


async def heard(utterance):
    return b"".join([pcm async for pcm in utterance.sound()])


def test_the_voice_says_sentences_as_they_come_and_starts_anew_when_it_was_forgotten():
    async def work():
        async with FakeCartesia(forgets_s=0.1) as service:
            voice = Streamed("da", url=service.url)
            utterance = voice.utter()
            listening = asyncio.create_task(heard(utterance))
            await utterance.say("Hej med dig.")
            await utterance.say("Jeg ringer om et bord.")
            async with asyncio.timeout(10):
                while utterance.context:
                    await asyncio.sleep(0.02)
            await utterance.say("Er der plads?")
            await utterance.end()
            pcm = await asyncio.wait_for(listening, 5)
            await voice.close()
            return service, pcm

    service, pcm = asyncio.run(work())
    said = [each for each in service.got if each.get("transcript")]
    assert [each["transcript"] for each in said] == ["Hej med dig. ", "Jeg ringer om et bord. ", "Er der plads? "]
    assert said[0]["context_id"] == said[1]["context_id"] != said[2]["context_id"]
    assert said[0]["output_format"] == {"container": "raw", "encoding": "pcm_s16le", "sample_rate": RATE} and said[0]["language"] == "da"
    assert seconds(pcm) == pytest.approx(sum(len(each["transcript"]) for each in said) * 0.01, abs=0.02)


def test_the_voice_connects_again_when_the_service_hung_up():
    async def work():
        async with FakeCartesia(drops_after=3) as service:
            voice = Streamed("da", url=service.url)
            await voice.ready(["Et."])
            with pytest.raises(Mute):
                await voice.ready(["To."])
            await voice.ready(["Tre."])
            await voice.close()
            return voice.made("Et."), voice.made("To."), voice.made("Tre."), len(service.keys)

    one, two, three, sockets = asyncio.run(work())
    assert one and three and not two and sockets == 2


def test_a_voice_that_refuses_is_mute():
    async def work():
        async with FakeCartesia(refuses=True) as service:
            voice = Streamed("da", url=service.url)
            with pytest.raises(Mute):
                await voice.ready(["Hej."])
            await voice.close()
        voice = Streamed("da", url=service.url)
        with pytest.raises(Mute):
            await voice.ready(["Hej."])

    asyncio.run(work())


def test_when_one_sentence_fails_none_goes_on_after_the_end():
    async def work():
        async with FakeCartesia(refuses=True) as service:
            voice = Streamed("da", url=service.url)
            with pytest.raises(Mute):
                await voice.ready([f"Nummer {at}." for at in range(8)])
            await voice.close()
            sent = len(service.got)
            await asyncio.sleep(0.2)
            with pytest.raises(Mute):
                await voice.utter().say("Hej.")
            return sent, len(service.got), len([task for task in asyncio.all_tasks() if "Voice" in str(task) or "make" in str(task)])

    before, after, left = asyncio.run(work())
    assert before == after and not left


def test_a_cut_sentence_gives_no_more_sound():
    async def work():
        async with FakeCartesia() as service:
            voice = Streamed("da", url=service.url)
            utterance = voice.utter()
            await utterance.say("Hej.")
            await utterance.cut()
            pcm = await asyncio.wait_for(heard(utterance), 2)
            await asyncio.sleep(0.05)
            await voice.close()
            return pcm, service.got[-1]

    pcm, last = asyncio.run(work())
    assert last.get("cancel") and len(pcm) in (0, int(0.05 * RATE) * 2)


def test_any_other_voice_says_whole_sentences_in_their_order():
    async def work():
        voice = Whole("da", speak=lambda sentence: sentence.encode())
        utterance = voice.utter()
        for each in ("En. ", "To. "):
            await utterance.say(each)
        await utterance.end()
        return await heard(utterance)

    assert asyncio.run(work()) == b"En. To. "


CLAUDE = """
import json, sys, time
for line in sys.stdin:
    event = json.loads(line)
    if event["type"] == "control_request":
        continue
    said = event["message"]["content"]
    if said == "die":
        sys.exit(1)
    if said == "fail":
        print(json.dumps({"type": "result", "is_error": True, "result": "overloaded"}), flush=True)
        continue
    for word in ("Du", " sagde", " " + said):
        print(json.dumps({"type": "stream_event", "event": {"delta": {"text": word}}}), flush=True)
    print(json.dumps({"type": "result", "is_error": False, "result": "x"}), flush=True)
"""


def test_one_claude_answers_again_and_again_and_a_dead_one_is_started_anew():
    async def work():
        held = mind.Claude("system", command=[sys.executable, "-c", textwrap.dedent(CLAUDE)])
        await held.open()
        first = held.process.pid
        one = "".join([piece async for piece in held.answer("hej")])
        pieces = held.answer("to")
        assert await anext(pieces) == "Du"
        await pieces.aclose()
        three = "".join([piece async for piece in held.answer("tre")])
        same = held.process.pid == first
        with pytest.raises(mind.Lost):
            async for _ in held.answer("die"):
                pass
        await held.process.wait()
        five = "".join([piece async for piece in held.answer("fem")])
        await held.close()
        return one, three, same, five

    assert asyncio.run(work()) == ("Du sagde hej", "Du sagde tre", True, "Du sagde fem")


def test_a_failed_turn_is_no_empty_answer_and_two_answers_wait_for_each_other():
    async def work():
        held = mind.Claude("system", command=[sys.executable, "-c", textwrap.dedent(CLAUDE)])

        async def whole(said):
            return "".join([piece async for piece in held.answer(said)])

        with pytest.raises(mind.Lost):
            await whole("fail")
        both = await asyncio.wait_for(asyncio.gather(whole("en"), whole("to")), 10)
        await held.close()
        return both

    assert asyncio.run(work()) == ["Du sagde en", "Du sagde to"]


def test_a_voice_that_fails_at_once_leaves_no_mind_behind(monkeypatch):
    held = mind.Claude("system", command=[sys.executable, "-c", "import time; time.sleep(60)"])
    started = []

    class Dumb(Whole):
        async def ready(self, texts):
            raise Mute("no voice")

    async def work():
        opening = held.open

        async def slowly():
            await asyncio.sleep(0.05)
            await opening()
            started.append(held.process)

        held.open = slowly
        monkeypatch.setattr(mind, "made", lambda system: held)
        monkeypatch.setattr(holding.voice, "made", lambda language: Dumb("da"))
        monkeypatch.setattr(holding.ears.Ears, "warm", lambda self: None)
        with pytest.raises(Mute):
            await holding.hold("x", "da", "Alex Example", "A table.", "Hej.")

    asyncio.run(work())
    assert started and started[0].returncode is not None


def test_a_reading_that_comes_after_they_were_done_is_not_counted():
    from hub.parts.dialogue.ears import Ears

    async def work():
        ears = Ears("da", read=lambda pcm: "for sent")
        for _ in range(20):
            ears.feed(LOUD, True)
        looking = asyncio.create_task(ears.look())
        await asyncio.sleep(0)
        ears.over()
        return await looking, ears.text, ears.length

    assert asyncio.run(work()) == ("", "", 0)


def test_the_claude_of_a_talk_has_no_tools_and_does_not_think_long():
    argv = mind.Claude("system", command=None)
    argv.command = None
    import hub.think as think

    held = think.claude_bin
    think.claude_bin = lambda: "claude"
    try:
        said = argv.argv()
    finally:
        think.claude_bin = held
    assert said[said.index("--tools") + 1] == "" and "--strict-mcp-config" in said and said[said.index("--model") + 1] == "claude-opus-5-5"
    assert said[said.index("--effort") + 1] == "medium"


def test_the_mind_knows_only_its_brief():
    said = holding.told("da", "Alex Example", "Book a table for four.", agree="the table")
    assert "Book a table for four." in said and "the table" in said and "Danish" in said and "{" not in said


def test_quiet_and_speech_are_told_apart_over_a_noisy_line():
    quiet = Quiet()
    noise = (b"\x40\x00" + b"\xc0\xff") * (FRAME // 4)
    for _ in range(100):
        assert not quiet.feed(noise)
    assert not quiet.feed(LOUD)
    for _ in range(4):
        quiet.feed(LOUD)
    assert quiet.talking and quiet.lasted == pytest.approx(0.1)
    for _ in range(10):
        quiet.feed(SILENCE)
    assert not quiet.talking and quiet.still == pytest.approx(0.2)
    assert wav(LOUD)[:4] == b"RIFF" and wav(LOUD)[-len(LOUD):] == LOUD


def test_what_a_restart_cut_off_is_closed_and_old_words_go():
    now = 1_000_000_000
    old, new = store.begin("call", "Old", "x", "da", now=now - 100 * 86400), store.begin("call", "New", "x", "da", now=now)
    for each in (old, new):
        store.add(each, store.HE, "Hej.")
    assert {each["id"] for each in keeping.close_cut(now)} == {old, new}
    assert store.get(new)["why"] == "cut" and store.left_open() == []
    assert store.tidy(now) == 1 and store.lines(old) == [] and store.lines(new) and not store.get(old)["kept"]


class Going:
    def __init__(self):
        self.now, self.to_say, self.stopped = {"who": "they", "name": "", "text": "Hallo"}, [], False
        self.ids = []

    def give(self, text, client_id=""):
        self.to_say.append(text)
        self.ids.append(client_id)

    async def stop(self):
        self.stopped = True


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


def test_he_follows_a_talk_says_something_in_it_and_hangs_up(client):
    found = store.begin("call", "A call", "x", "da")
    store.add(found, store.HE, "Hej.")
    going = talk.live[found] = Going()
    shown = client.get("/v1/dialogues/live").json()["dialogues"][0]
    assert shown["lines"][0]["text"] == "Hej." and shown["now"]["text"] == "Hallo" and shown["live"]
    assert client.post(f"/v1/dialogues/{found}/say", json={"text": " Vi er  fire. ", "client_id": "say-1"}).status_code == 200
    assert going.to_say == ["Vi er fire."] and going.ids == ["say-1"]
    assert client.delete(f"/v1/dialogues/{found}/words").status_code == 409
    assert client.post(f"/v1/dialogues/{found}/hang-up").status_code == 200 and going.stopped
    talk.live.clear()
    assert client.post(f"/v1/dialogues/{found}/say", json={"text": "x"}).status_code == 409
    assert client.delete(f"/v1/dialogues/{found}/words").status_code == 200 and store.lines(found) == []
    assert client.get("/v1/dialogues/none").status_code == 404


def test_only_he_puts_words_in_his_mouth_and_anybody_can_stop_it(client):
    found = store.begin("call", "A call", "x", "da")
    going = talk.live[found] = Going()
    client.who.clear()
    client.who["master"] = True
    assert client.post(f"/v1/dialogues/{found}/say", json={"text": "x"}).status_code == 403 and not going.to_say
    assert client.delete(f"/v1/dialogues/{found}/words").status_code == 403
    assert client.post(f"/v1/dialogues/{found}/hang-up").status_code == 200
