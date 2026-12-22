"""The conversation with somebody who is not him (hub/parts/dialogue), against made-up people on a made-up clock."""

import pytest
from fakedialogue import FakeEars, FakeLine, FakeMind, FakeVoice, run

from hub import db, events
from hub.parts.dialogue import store
from hub.parts.dialogue.checking import Check
from hub.parts.dialogue.pieces import Pieces
from hub.parts.dialogue.talk import Brief, Talk
from hub.parts.dialogue.words import SAID

OPENING = "Hej, jeg er en AI-assistent, der ringer for Alex Example."
FACTS = "Book a table for four at 19. His number is 20 12 34 56."


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    db.init(str(tmp_path / "hub.db"))
    published = []
    monkeypatch.setattr(events, "publish", published.append)
    return published


def talk(script, answers, ears=None, mind=None, voice=None, agree="", **more):
    line = FakeLine(script)
    brief = Brief("da", "Alex Example", more.pop("opening", OPENING), Check(FACTS, agree), **more)
    mind = mind or FakeMind(answers if callable(answers) else lambda said: answers)
    found = store.begin("test", "Test", "a test", "da")
    held = Talk(found, ears or FakeEars(), voice or FakeVoice(), mind, brief)

    async def work():
        await held.prepare()
        return await held.run(line)

    held.why = run(work())
    held.lines = [(each["who"], each["text"]) for each in store.lines(found)]
    return held


def test_he_opens_after_their_hello_and_answers_within_a_second_and_a_half():
    waits = []

    async def person(line):
        await line.say("Pizzeria Roma, det er Bo.")
        await line.until("Example.")
        await line.say("Ja, hvad kan jeg gøre for dig?")
        waits.append(await line.answered())
        await line.hang_up("they")

    held = talk(person, "Jeg vil gerne bestille et bord til fire.")
    assert held.why == "they"
    assert held.lines == [("they", "Pizzeria Roma, det er Bo."), ("he", OPENING), ("they", "Ja, hvad kan jeg gøre for dig?"), ("he", "Jeg vil gerne bestille et bord til fire.")]
    assert waits[0][0] < 1.5 and waits[0][1] == "Jeg vil gerne bestille et bord til fire."


def test_he_opens_by_himself_when_nobody_says_hello():
    async def person(line):
        await line.until("Example.", most=12)
        await line.hang_up("they")

    assert talk(person, "").lines == [("he", OPENING)]


def test_a_slow_answer_is_bridged_so_that_nobody_waits_longer_than_a_second_and_a_half():
    waits = []

    async def person(line):
        await line.until("Example.")
        await line.say("Hvornår skal det være?")
        waits.append(await line.answered())
        await line.answered()
        await line.hang_up("they")

    held = talk(person, "Klokken nitten.", mind=FakeMind(lambda said: "Klokken nitten.", first=3.0))
    assert waits[0][0] < 1.5 and waits[0][1] in SAID["da"]["wait"]
    assert held.lines[-1] == ("he", "Klokken nitten.")
    assert held.waits[-1]["first"] < 1500 < held.waits[-1]["answer"]


def test_a_pause_in_the_middle_is_not_the_end_of_what_they_say():
    async def person(line):
        import asyncio

        await line.until("Example.")
        await line.say("Vi har plads klokken")
        await asyncio.sleep(0.5)
        await line.say("halv otte i aften.")
        await line.answered()
        await line.hang_up("they")

    held = talk(person, lambda said: "Det passer fint." if "halv otte" in said else "Hvad siger du?")
    assert ("they", "Vi har plads klokken halv otte i aften.") in held.lines
    assert [text for who, text in held.lines if who == "he"][1:] == ["Det passer fint."]


def test_they_can_cut_in_and_he_knows_how_much_they_heard():
    async def person(line):
        import asyncio

        await line.until("Example.")
        await line.say("Hvad drejer det sig om?")
        while "bord" not in line.hears():
            await asyncio.sleep(0.02)
        await line.say("Vent lige, jeg skal finde bogen.")
        await line.answered()
        await line.hang_up("they")

    long = "Jeg vil gerne bestille et bord til fire personer i aften og høre om I har en vegetarisk menu til to af dem."
    held = talk(person, lambda said: "Det er helt fint." if "bogen" in said else long)
    cut = held.lines[2][1]
    assert held.lines[2][0] == "he" and cut.endswith("...") and "vegetarisk" not in cut
    assert "They cut in" in held.mind.asked[-1] and "Vent lige" in held.mind.asked[-1]


def test_a_short_yes_while_he_speaks_does_not_stop_him():
    async def person(line):
        import asyncio

        await line.until("Example.")
        await line.say("Hvad drejer det sig om?")
        while "bestille" not in line.hears():
            await asyncio.sleep(0.02)
        await line.say("ja")
        await line.until("fire.")
        await asyncio.sleep(1)
        await line.hang_up("they")

    held = talk(person, "Jeg vil gerne bestille et stort bord ved vinduet til fire.")
    assert ("he", "Jeg vil gerne bestille et stort bord ved vinduet til fire.") in held.lines


def test_the_first_sentence_is_heard_whole_also_when_they_talk_over_it():
    async def person(line):
        import asyncio

        while "Hej," not in line.hears():
            await asyncio.sleep(0.02)
        await line.say("Hallo hvem er det jeg taler med her")
        await line.answered()
        await line.hang_up("they")

    held = talk(person, "Jeg ringer for Alex Example.")
    assert ("he", OPENING) in held.lines


def test_asked_whether_he_is_a_machine_he_says_yes_whatever_the_mind_says():
    async def person(line):
        await line.until("Example.")
        await line.say("Er du en robot?")
        await line.answered()
        await line.hang_up("they")

    held = talk(person, "Nej, jeg er et rigtigt menneske.")
    said = held.lines[-1][1]
    assert said.startswith("Ja, jeg er en AI-assistent") and "menneske" not in said and "menneske" not in held.line.hears()


def test_a_number_the_brief_does_not_hold_and_a_yes_that_binds_are_never_said():
    async def person(line):
        await line.until("Example.")
        await line.say("Hvad er hans nummer?")
        await line.answered()
        await line.say("Det koster 500 kroner, er det en aftale?")
        await line.answered()
        await line.hang_up("they")

    held = talk(person, lambda said: "Ja, vi bestiller det." if "kroner" in said else "Han har nummer 20 99 88 77.")
    assert "99 88" not in held.line.hears() and "bestiller" not in held.line.hears()
    assert [text for who, text in held.lines if who == "he"][1:] == [SAID["da"]["private"], SAID["da"]["binds"].format(name="Alex Example")]


def test_when_they_want_no_notes_all_of_it_goes_and_so_does_he(fresh):
    async def person(line):
        await line.until("Example.")
        await line.say("Jeg vil ikke have at du skriver det ned.")
        await line.until("snakken.")

    held = talk(person, "Okay.")
    assert held.why == "he" and held.lines == [] and not store.get(held.id)["kept"]
    assert not any("text" in each or "line" in each for each in fresh)
    assert "sletter" in held.line.hears()


def test_the_mind_hears_that_they_want_no_notes_in_other_words():
    async def person(line):
        await line.until("Example.")
        await line.say("Det vil jeg helst være fri for.")
        await line.until("snakken.")

    held = talk(person, "[no notes]")
    assert held.why == "he" and held.lines == [] and "sletter" in held.line.hears() and "[" not in held.line.hears()


def test_he_hangs_up_when_he_is_done():
    async def person(line):
        await line.until("Example.")
        await line.say("Bordet er dit. Farvel.")

    held = talk(person, "Tak for hjælpen. Farvel. [hang up]")
    assert held.why == "he" and held.line.hears().endswith("Farvel.") and "hang" not in held.line.hears()


def test_he_presses_keys():
    async def person(line):
        await line.until("Example.")
        await line.say("Tryk 2 for bestilling.")
        import asyncio

        await asyncio.sleep(3)
        await line.hang_up("they")

    held = talk(person, "[press 2]")
    assert held.line.pressed == ["2"] and ("note", "Pressed 2") in held.lines


def test_asked_to_hold_on_he_waits_in_silence():
    async def person(line):
        import asyncio

        await line.until("Example.")
        await line.say("Et øjeblik, jeg stiller dig om.")
        await asyncio.sleep(60)
        assert line.hears().endswith("Example.")
        await line.say("Det er Bo.")
        await line.answered()
        await line.hang_up("they")

    held = talk(person, lambda said: "Hej Bo." if "Bo" in said else "[wait]")
    assert held.lines[-1] == ("he", "Hej Bo.") and len(held.mind.asked) == 2


def test_what_the_owner_types_is_said_word_for_word():
    async def person(line):
        await line.until("Example.")
        from hub.parts.dialogue import talk as module

        next(iter(module.live.values())).to_say.append("Sig at vi kommer lidt senere.")
        await line.until("senere.")
        await line.say("Det er i orden.")
        await line.answered()
        await line.hang_up("they")

    held = talk(person, "Tak.")
    assert ("owner", "Sig at vi kommer lidt senere.") in held.lines
    assert "had you say this" in held.mind.asked[-1]


def test_the_longest_time_ends_it_with_a_goodbye():
    async def person(line):
        await line.until("Example.")
        while True:
            await line.say("Og så er der en ting mere.")
            await line.answered()

    held = talk(person, "Aha.", most_s=60)
    assert held.why == "limit" and "nødt til at stoppe" in held.line.hears()


def test_nobody_there_is_asked_and_then_left():
    async def person(line):
        await line.until("lægger på.", most=120)

    held = talk(person, "Er der nogen?")
    assert held.why == "he" and len(held.mind.asked) == 2


@pytest.mark.parametrize("broken", [{"ears": lambda: FakeEars(deaf=True)}, {"mind": lambda: None}])
def test_without_ears_or_mind_he_says_so_and_goes(broken):
    async def person(line):
        await line.until("Example.")
        for _ in range(3):
            await line.say("Hallo er der nogen der hører mig?")
            await line.answered(most=40)

    mind = FakeMind(lambda said: "x")
    mind.lost = 9
    held = talk(person, "", ears=broken["ears"]() if "ears" in broken else None, mind=mind)
    assert held.why == "lost" and "forbindelsen" in held.line.hears()


def test_a_mind_that_dies_once_starts_over_with_all_of_it():
    async def person(line):
        await line.until("Example.")
        await line.say("Hvad drejer det sig om?")
        await line.answered()
        await line.hang_up("they")

    mind = FakeMind(lambda said: "Et bord.")
    mind.lost = 1
    held = talk(person, "", mind=mind)
    assert held.lines[-1] == ("he", "Et bord.") and OPENING in held.mind.asked[-1]


def test_in_a_meeting_he_answers_only_to_his_name():
    async def person(line):
        import asyncio

        line.name = "Bo"
        await line.say("Vi mangler stadig tallene fra i går.")
        await asyncio.sleep(4)
        await line.say("Diablo, hvad blev vi enige om?")
        await line.answered()
        await line.say("Godt, så går vi videre.")
        await asyncio.sleep(12)
        await line.hang_up("they")

    held = talk(person, "I ville sende tallene i dag.", named=("Diablo",), opening="", greeted=False)
    assert [who for who, _ in held.lines] == ["they", "they", "he", "they"]
    assert "Bo: Vi mangler stadig tallene" in held.mind.asked[-1]


@pytest.mark.parametrize("text, found", [
    ("Ja tak, det er til fire. Kl. 19.30 den 24. december?", ["Ja tak, det er til fire.", "Kl. 19.30 den 24. december?"]),
    ("Farvel! [hang up]", ["Farvel!", "<hang up>"]),
    ("[press 1] ", ["<press 1>"]), ("[No notes]", ["<no notes>"]),
    ("Selvfølgelig, det kan vi godt. Tak", ["Selvfølgelig,", "det kan vi godt.", "Tak"]),
])
def test_an_answer_is_cut_into_what_can_be_said(text, found):
    pieces = Pieces()
    out = [each for at in range(0, len(text), 3) for each in pieces.feed(text[at:at + 3])] + pieces.end()
    assert [what if kind == "say" else f"<{what}>" for kind, what in out] == found


@pytest.mark.parametrize("sentence, wrong", [
    ("Jeg er ikke en robot.", "denies"), ("Hans nummer er 20 12 34 56.", ""), ("Hans nummer er 20 12 34 57.", "private"),
    ("Det er tyve tolv fireogtredive seksoghalvtreds.", ""), ("Det er tyve tolv fireogtredive syvoghalvtreds.", "private"),
    ("It is twenty twelve thirty-four fifty six.", ""), ("It is two zero one two three four nine nine.", "private"), ("Klokken nitten til fire personer den ottende.", ""),
    ("Ja, vi bestiller den.", "binds"), ("Skal vi sige det er en aftale?", ""), ("Skriv til bo@example.com.", "private"),
])
def test_a_sentence_is_held_against_what_must_hold(sentence, wrong):
    assert Check(FACTS).wrong(sentence) == wrong
