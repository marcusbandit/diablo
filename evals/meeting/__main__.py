"""Has Diablo sit in a whole online meeting on this machine: a meeting page of our own, two people with computer voices, his real seat with its Chrome, a real
Whisper that reads them, the real mind, and the notes at the end. It takes about a minute and a half, goes to nobody's meeting and pays for no speech.

    python -m evals.meeting

It needs Chrome, bwrap, openssl and espeak-ng, the packages of hub/parts/meetings/box/requirements.txt, and faster-whisper.
"""

import argparse
import asyncio
import os
import socket
import statistics
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))

ROBIN, KIM, HIS = "en-gb+m3", "en-us+f3", "en-us+m7"
SAYS = (
    ("Robin Example", ROBIN, "Good morning. Let us begin with the budget for the spring. I suggest forty thousand kroner."),
    ("Kim Example", KIM, "That is fine with me. I will send the numbers on Friday."),
    ("Robin Example", ROBIN, "Diablo, what did Kim promise to do?"),
    ("Kim Example", KIM, "Who can book the room for the next meeting?"),
    ("Robin Example", ROBIN, "I will book the room. Diablo, when is Alex back?"),
    ("Kim Example", KIM, "Thank you. Then we are done. Goodbye."),
)
KEY = "a-key-of-the-trial"


def reader(model):
    """Reads a clip with a Whisper of this machine."""
    import numpy
    from faster_whisper import WhisperModel

    whisper = WhisperModel(model, device="cpu", compute_type="int8", cpu_threads=6)
    took = []

    def read(pcm, language="en"):
        sound = numpy.frombuffer(pcm, dtype="<i2").astype("float32") / 32768
        wide = numpy.interp(numpy.arange(len(sound) * 2) / 2, numpy.arange(len(sound)), sound).astype("float32")
        began = time.time()
        text = " ".join(piece.text.strip() for piece in whisper.transcribe(wide, language=language, beam_size=1, hotwords="Diablo", condition_on_previous_text=False)[0])
        took.append(time.time() - began)
        return text

    read(b"\0" * 16000)
    took.clear()
    return read, took


def stand_ins(read):
    """His ears and his voice, on this machine and for nothing."""
    import fakemeeting

    from hub.parts.dialogue.ears import Ears
    from hub.parts.dialogue.voice import Voice

    class Utterance:
        def __init__(self):
            self.out = asyncio.Queue()

        async def say(self, text):
            self.out.put_nowait(await asyncio.to_thread(fakemeeting.voice, text, 160, HIS))

        async def end(self):
            self.out.put_nowait(None)

        async def sound(self):
            while (pcm := await self.out.get()) is not None:
                yield pcm

        async def cut(self):
            self.out.put_nowait(None)

    class Spoken(Voice):
        def utter(self):
            return Utterance()

    class Near(Ears):
        def warm(self):
            return

    return Near("en", read), Spoken("en")


async def talk_to_him(others, meeting, live):
    """The people: they come, speak one after the other, wait for his answer when they asked him, and end it."""
    import fakemeeting

    while not meeting.wrote:
        await asyncio.sleep(0.1)
    waits = []
    for name, who, words in SAYS:
        pcm = await asyncio.to_thread(fakemeeting.voice, words, 160, who)
        ends = await others.say(name, pcm) + len(pcm) / 16000
        print(f"{name}: {words}", flush=True)
        await asyncio.sleep(max(0, ends - time.time()))
        if "Diablo" not in words:
            await asyncio.sleep(1.6)
            continue
        at = len(meeting.pcm)
        while fakemeeting.begins(bytes(meeting.pcm[at:])) is None and time.time() < ends + 15:
            await asyncio.sleep(0.02)
        waits.append(None if fakemeeting.begins(bytes(meeting.pcm[at:])) is None else time.time() - ends)
        while any(talk.speech or talk.thought for talk in live.values()) or fakemeeting.begins(bytes(meeting.pcm[-8000:])) is not None:
            await asyncio.sleep(0.2)
        await asyncio.sleep(0.5)
    await meeting.over("The meeting has ended")
    return waits


async def trial(model):
    import fakemeeting
    from playwright.async_api import async_playwright

    from hub import owner, settings
    from hub.parts.artifacts import artifacts
    from hub.parts.browser.box import outside
    from hub.parts.connections import keyring
    from hub.parts.dialogue import holding, mind, talk
    from hub.parts.dialogue import store as said
    from hub.parts.dialogue.checking import Check
    from hub.parts.dialogue.talk import Brief, Talk
    from hub.parts.meetings import asking, seats, sitting, store
    from hub.parts.meetings.box import seat, service

    owner.full_name, owner.called = (lambda: "Alex Example"), (lambda: "Alex")
    read, took = await asyncio.to_thread(reader, model)
    meeting = fakemeeting.Meeting()
    await meeting.start()
    listening = socket.create_server(("127.0.0.1", 0))
    address = f"http://127.0.0.1:{listening.getsockname()[1]}"
    keyring.put(seats.KEYS, address, KEY)
    for key, value in {"meetings.address": address, "meetings.box": "this machine", "meetings.use": "on"}.items():
        settings.set_setting(key, value)

    async def hold(dialogue, language, whose, brief, opening, agree="", more="", **how):
        ears, voice = stand_ins(read)
        held = Talk(dialogue, ears, voice, mind.made(holding.told(language, whose, brief, agree, more)), Brief(language, whose, opening, Check(brief, agree, whose), **how))
        await held.prepare()
        return held

    holding.hold = hold
    with tempfile.TemporaryDirectory(prefix="dme-") as home:
        desk = service.Desk(KEY, Path(home), lambda where: seat.Chrome(where, outside.WayOut(look_up=meeting.look_up, connect=meeting.connect, own=list), trust_any=True))
        serving = asyncio.create_task(service.run(desk, listening))
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(executable_path=seat.program(), args=fakemeeting.others_flags())
            others = fakemeeting.Others(meeting, browser)
            await others.start()
            for name in ("Robin Example", "Kim Example"):
                await others.come(name, 180)
            asked = asking.Asked("https://meet.example.com/room/open", "example", "Weekly plan", time.time(), "en", "Alex is back on Monday.", "What Alex has to do himself.")
            row = store.get(store.begin(asked.link, asked.service, asked.title, asked.kept(), asked.at))
            _, waits = await asyncio.gather(sitting.one(row), talk_to_him(others, meeting, talk.live))
            await browser.close()
        await desk.stop()
        serving.cancel()
        await asyncio.gather(serving, return_exceptions=True)
    await meeting.stop()
    row, reading = store.get(row["id"]), statistics.median(took)
    print("\nWhat he wrote down")
    for line in said.lines(row["dialogue"]):
        print(f"  {line['name'] or line['who']}: {line['text']}")
    print(f"\nWhat the others heard of him\n  {await asyncio.to_thread(read, bytes(meeting.pcm))}")
    print(f"\nWhat Alex is told\n  {row['result']}\n\n{artifacts.get(row['artifact'])['content'] if row['artifact'] else 'No notes.'}")
    print(f"\nFrom the last word to his first sound, in the ears of the others: {', '.join('no answer' if wait is None else f'{wait:.2f} s' for wait in waits)}. This machine's Whisper took {reading:.2f} s a reading")


def main():
    asked = argparse.ArgumentParser(prog="python -m evals.meeting")
    asked.add_argument("--whisper", default="small", help="which Whisper reads them")
    asked = asked.parse_args()
    from hub import db
    from hub.parts.meetings.box import rooms

    os.environ[rooms.EXAMPLE] = "1"
    with tempfile.TemporaryDirectory() as folder:
        os.environ["DIABLO_CONNECTION_KEYS"] = str(Path(folder) / "keys" / "connections.json")
        db.init(str(Path(folder) / "eval.db"))
        asyncio.run(trial(asked.whisper))


main()
