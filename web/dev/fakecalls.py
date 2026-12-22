"""The phone calls of the fake hub. A made up phone company takes any password but "wrong", and Restaurant Havnen answers whoever is called, in real time and
without a sound, so setting it up, a call as it goes on, a line of his own and hanging up can all be tried for nothing."""

import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))

SAYS = (
    "Restaurant Havnen, det er Bo.", "Ja, det kan vi godt. Hvor mange bliver I?", "Vi har plads klokken 19 eller klokken 20.30. Hvad passer bedst?",
    "Fint. Er der nogen allergier, vi skal kende til?", "Det skriver jeg på. Så er bordet reserveret til fredag klokken 19.", "Selv tak. Farvel.",
)
ANSWERS = (
    "Tak. Det drejer sig om et bord på fredag.", "Vi bliver fire.", "Klokken 19 passer fint. Bordet skal stå i navnet Alex Example.", "Ja, en af gæsterne spiser ikke fisk.",
    "Så det er fredag klokken 19 til fire personer. Mange tak for hjælpen.", "Farvel. [hang up]",
)
CALL = {"who": "Restaurant Havnen", "number": "20 12 34 56", "why": "et bord på fredag", "task": "Book a table for four on Friday at 19, or between 18.30 and 19.30. One of the guests eats no fish.",
        "may_say": "The booking is in the name of Alex Example.", "may_agree": "The table on Friday."}
RESULT = "The table is booked for Friday at 19, for four people, in the name of Alex Example. They know that one guest eats no fish."
last = {}


def ready():
    from fakedialogue import FakeEars, FakeLine, FakeMind, FakeVoice

    from hub import think
    from hub.parts.calls import asking, calling
    from hub.parts.calls.sip import calling as sip
    from hub.parts.dialogue import holding
    from hub.parts.dialogue.checking import Check
    from hub.parts.dialogue.talk import Brief, Talk

    async def person(line):
        for said in SAYS:
            await line.say(said)
            await line.answered(most=60)
        await line.hang_up("they")

    class Phone:
        Problem, Account = sip.Problem, sip.Account

        @staticmethod
        async def check(account):
            if account.password == "wrong":
                raise sip.Problem("password")

        @staticmethod
        async def dial(account, number, most_s, on_state=None, on_kept=None):
            import asyncio

            await asyncio.sleep(2.5)
            return FakeLine(person)

        @staticmethod
        async def let_go(account, kept):
            return True

    async def hold(dialogue, language, owner, brief, opening, agree="", more="", **how):
        answers = iter(ANSWERS)
        held = Talk(dialogue, FakeEars(), FakeVoice(), FakeMind(lambda _: next(answers, "Ja.")), Brief(language, owner, opening, Check(brief + opening, agree or "x"), **how))
        await held.prepare()
        return held

    asked = think.ask

    def ask(system, prompt, *more, **named):
        return {"result": RESULT, "left": ""} if "phone call" in prompt else asked(system, prompt, *more, **named)

    calling.phone, asking.name = (lambda: Phone), (lambda: "Alex Example")
    holding.hold, holding.lacks, think.ask = hold, (lambda: []), ask


def seed(now):
    from hub import settings
    from hub.parts.calls import providers, store
    from hub.parts.connections import keyring
    from hub.parts.dialogue import store as said

    keyring.put(providers.KEY, "sip.zadarma.com", "example-password")
    for key, value in {"calls.use": "on", "calls.provider": "zadarma", "calls.user": "100234", "calls.caller": "+4532123456"}.items():
        settings.set_setting(key, value)
    for who, why, state, cost, before, result in (
        ("Example Bikes", "en cykel til reparation", store.DONE, 0.21, 90000, "I called Example Bikes. The bike is ready on Thursday after 14. The repair costs 350 kr., and you have to say yes to it yourself."),
        ("Sometown Library", "en bog", store.FAILED, 0.02, 180000, "I called Sometown Library. Nobody answered."),
    ):
        call = store.begin("+4520123457", who, {"why": why}, 0.8, {"begin": 0.0, "minute": 0.03, "whole": 0}, 100, now=now - before)
        dialogue = said.begin("call", who, why, "da", now=now - before)
        if state == store.DONE:
            for speaker, text in ((said.THEY, "Example Bikes, goddag."), (said.HE, "Hej, jeg er en AI-assistent, der ringer for Alex Example om en cykel til reparation."), (said.THEY, "Den er klar torsdag efter klokken 14. Det bliver 350 kroner."),
                                  (said.HE, "Tak. Det skal Alex Example selv bekræfte."), (said.THEY, "Det er i orden.")):
                said.add(dialogue, speaker, text, at=now - before)
        said.note(dialogue, state=said.OVER, began=now - before, ended=now - before + 80, result=result)
        store.note(call, state=state, cost=cost, dialogue=dialogue, result=result, ended=now - before + 80, told=now)


def answer(text, conv="main"):
    """What the canned brain does when he asks for a call, through the real tool. None for anything else."""
    from hub import toolcall

    def run():
        return toolcall.run("call_make", CALL, toolcall.Call(brain="api", conv=conv, turn=""))

    if text.startswith("[answer to question"):
        if last.pop("asked", 0) < time.time() - 600:
            return None
        said = run()
        return ("I'm calling them now." if said.startswith("The call is being made") else said), []
    if re.search(r"\bcall\b|\bphone\b", text.lower()):
        last["asked"] = time.time()
        said = run()
        return ("I put the call on a card for you." if said.startswith("Not run yet") else said), []
    return None
