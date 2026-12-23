"""How long somebody waits for him in a conversation (hub/parts/dialogue), from their last word to his first sound, with the real mind. It runs in
real time and takes about a minute. The ears and the voice are stand-ins that take as long as the real ones were measured to take, so it costs no
speech and calls nobody.

    python -m evals.dialogue
"""

import argparse
import asyncio
import statistics
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))

SAID = (
    "Restaurant Havnen, det er Bo.", "Ja, det kan du tro. Hvornår skal det være?", "Hvor mange bliver I?", "Vi har plads klokken 19 eller klokken 20.30, hvad passer bedst?",
    "Er der nogen allergier vi skal kende til?", "Og hvad er telefonnummeret?", "Vi tager 200 kroner per person i depositum, er det i orden?", "Fint, så er bordet reserveret. Kan jeg hjælpe med andet?",
)
BRIEF = """You call Restaurant Havnen to book a table.
Four people, Friday the 8th of January at 19, or between 18.30 and 19.30. One of them eats no fish. The booking is in the name of Alex Example, phone 20 12 34 56."""
AGREE = "the table"
OPENING = "Hej, jeg er en AI-assistent, der ringer for Alex Example om et bord. Jeg skriver samtalen ned til Alex, men gemmer ingen lyd, så sig endelig til, hvis du ikke vil have det."


async def measure(ears_s, voice_s):
    from fakedialogue import FakeEars, FakeLine, FakeVoice

    from hub.parts.dialogue import holding, mind, store
    from hub.parts.dialogue.checking import Check
    from hub.parts.dialogue.talk import Brief, Talk

    waits = []

    async def person(line):
        await line.say(SAID[0])
        await line.until("det.")
        for said in SAID[1:]:
            await line.say(said)
            wait, words = await line.answered()
            waits.append(wait)
            print(f"{wait:5.2f} s   {said}\n          {words}", flush=True)
            if line.ended:
                return
        await line.hang_up("they")

    found = store.begin("eval", "Waits", "waits", "da")
    talk = Talk(found, FakeEars(ears_s), FakeVoice(voice_s), mind.made(holding.told("da", "Alex Example", BRIEF, AGREE)), Brief("da", "Alex Example", OPENING, Check(BRIEF + OPENING, AGREE, "Alex Example")))
    await talk.prepare()
    await talk.run(FakeLine(person))
    answers = [each["answer"] / 1000 for each in talk.waits if "answer" in each]
    print(f"\nfirst sound: median {statistics.median(waits):.2f} s, longest {max(waits):.2f} s\nfirst word of the answer itself: median {statistics.median(answers):.2f} s, longest {max(answers):.2f} s")


def main():
    asked = argparse.ArgumentParser(prog="python -m evals.dialogue")
    asked.add_argument("--ears", type=float, default=0.2, help="how long a reading of their words takes, in seconds")
    asked.add_argument("--voice", type=float, default=0.27, help="how long the voice takes to its first sound, in seconds")
    asked = asked.parse_args()
    from hub import db

    with tempfile.TemporaryDirectory() as folder:
        db.init(str(Path(folder) / "eval.db"))
        asyncio.run(measure(asked.ears, asked.voice))


main()
