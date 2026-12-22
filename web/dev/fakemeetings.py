"""The online meetings of the fake hub. Setting the seat up works at once, everybody lets him in, and three people talk in it in real time and without a
sound, so a meeting as it goes on, a line of his own, leaving and the notes can all be tried without a browser."""

import datetime as dt
import re
import time

SAYS = (
    ("Bo Example", "Good morning. Shall we begin with the budget?", 1.5), ("Karen Example", "Yes. We need 40,000 kroner for the spring, and that is with the new sign.", 3),
    ("Bo Example", "That is fine with me. I'll send you the numbers on Friday.", 2), ("Karen Example", "Diablo, can you say what we have so far?", 7),
    ("Bo Example", "Right. Who books the room for the next one?", 2), ("Karen Example", "I'll do that.", 4), ("Bo Example", "Then we are done. Goodbye.", 3),
)
ANSWER = "The budget for the spring is 40,000 kroner with the new sign, and Bo sends the numbers on Friday."
JOIN = {"link": "https://meet.google.com/abc-defg-hij", "title": "Weekly plan", "language": "en", "may_say": "He is back on Monday.", "look_for": "What he has to do himself."}
FOUND = {
    "result": "The budget for the spring is 40,000 kr. with the new sign. You have to say yes to it before Friday.",
    "decisions": ["The budget for the spring is 40,000 kr., with the new sign."],
    "todo": [{"who": "Bo Example", "what": "sends the numbers", "by": "Friday"}, {"who": "Karen Example", "what": "books the room for the next meeting", "by": ""}],
    "open": ["Whether the sign is up before the first of May."],
    "topics": [{"title": "Budget", "points": ["Karen Example asked for 40,000 kr. for the spring.", "Bo Example agreed."]}, {"title": "Next meeting", "points": ["It needs a bigger room."]}],
}
last = {}


def ready():
    import asyncio

    from fakedialogue import FakeEars, FakeLine, FakeMind, FakeVoice

    from hub import think
    from hub.parts.browser import setup as browser_setup
    from hub.parts.dialogue import holding
    from hub.parts.dialogue.checking import Check
    from hub.parts.dialogue.talk import Brief, Talk
    from hub.parts.meetings import seats

    async def people(line):
        for name, said, rest in SAYS:
            line.name = name
            await line.say(said)
            await asyncio.sleep(rest)
        line.ended = line.ended or "they"

    class Room(FakeLine):
        def __init__(self):
            super().__init__(people)
            self.names, self.state, self.on_chat = ["Bo Example", "Karen Example"], "in", None

    async def join(link, name, notice, on_state=None):
        await asyncio.sleep(3)
        return Room()

    async def let_go():
        return None

    def run(name, *_, **more):
        time.sleep(2)
        return {"address": "http://198.51.100.7:8764", "key": "example-key"}

    def ask(path, body=None, **_):
        time.sleep(2)
        return {"seat": "", "state": ""}

    before = holding.hold

    async def hold(dialogue, language, owner, brief, opening, agree="", more="", **how):
        if how.get("place") != "meeting":
            return await before(dialogue, language, owner, brief, opening, agree=agree, more=more, **how)
        held = Talk(dialogue, FakeEars(), FakeVoice(), FakeMind(lambda _: ANSWER), Brief(language, owner, opening, Check(brief, agree, owner), **how))
        await held.prepare()
        return held

    asked, installed = think.ask, browser_setup.run

    def think_(system, prompt, *more, **named):
        return FOUND if "notes of this online meeting" in prompt else asked(system, prompt, *more, **named)

    seats.join, seats.let_go, seats.ask, holding.hold, think.ask = join, let_go, ask, hold, think_
    browser_setup.run = lambda name, *more, **named: run(name) if named.get("parcel") else installed(name, *more, **named)


def seed(now):
    from hub import settings
    from hub.parts.connections import keyring
    from hub.parts.dialogue import store as said
    from hub.parts.meetings import notes, seats, store
    from hub.parts.meetings.box import parcel

    keyring.put(seats.KEYS, "http://198.51.100.7:8764", "example-key")
    for key, value in {"meetings.address": "http://198.51.100.7:8764", "meetings.box": "laptop", "meetings.version": parcel.version()}.items():
        settings.set_setting(key, value)
    store.begin("https://zoom.us/j/12345678901", "zoom", "Garden club", {}, now + 26 * 3600, now=now)
    for title, service, state, before, result in (
        ("Board of the garden club", "teams", store.DONE, 95000, "I was in Board of the garden club. The fence is painted in May, and you bring the brushes. The notes are here."),
        ("Parents' evening", "zoom", store.FAILED, 200000, "I did not get into Parents' evening. It only lets in people who are signed in, and I join as a guest."),
    ):
        meeting = store.begin(f"https://example.com/{service}", service, title, {}, now - before, now=now - before)
        dialogue = said.begin("meeting", title, title, "en", now=now - before)
        kept = ""
        if state == store.DONE:
            for name, text in (("Kim Example", "We paint the fence in May. Is that fine with everybody?"), ("Robin Example", "Yes, if somebody brings the brushes.")):
                said.add(dialogue, said.THEY, text, name, at=now - before)
            row = {**store.get(meeting), "joined": now - before, "people": ["Kim Example", "Robin Example"]}
            kept = notes.keep(row, {**FOUND, "decisions": ["The fence is painted in May."], "todo": [{"who": "Alex Example", "what": "brings the brushes", "by": "May"}], "open": [], "topics": []}, now - before + 1500)["id"]
        said.note(dialogue, state=said.OVER, began=now - before, ended=now - before + 1500, result=result)
        store.note(meeting, state=state, dialogue=dialogue, artifact=kept, result=result, joined=now - before if kept else None, ended=now - before + 1500, told=now)


def answer(text, conv="main"):
    """What the canned brain does when he wants somebody in a meeting, through the real tool. None for anything else."""
    from hub import toolcall

    def run():
        return toolcall.run("meeting_join", last["given"], toolcall.Call(brain="api", conv=conv, turn=""))

    if text.startswith("[answer to question"):
        if last.pop("asked", 0) < time.time() - 600:
            return None
        said = run()
        return ("I'm joining it." if said.startswith(("Joining now", "He will join")) else said), []
    if re.search(r"\bmeeting\b", text.lower()):
        later = "tomorrow" in text.lower()
        last.update(asked=time.time(), given={**JOIN, **({"at": f"{dt.datetime.now() + dt.timedelta(days=1):%Y-%m-%dT14:00}"} if later else {})})
        said = run()
        return ("I put the meeting on a card for you." if said.startswith("Not run yet") else said), []
    return None
