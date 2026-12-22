"""The conversation with somebody who is not him (hub/parts/dialogue), against made-up people on a made-up clock."""

import asyncio
import time

import pytest
from fakedialogue import FakeEars, FakeLine, FakeMind, FakeVoice, run

from hub import db, events
from hub.parts.dialogue import checking, store
from hub.parts.dialogue.checking import Check
from hub.parts.dialogue.figures import amounts, ends_in_number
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
    brief = Brief("da", "Alex Example", more.pop("opening", OPENING), Check(FACTS, agree, "Alex Example"), **more)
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
        await asyncio.sleep(3)
        await line.hang_up("they")

    held = talk(person, "[press 2]")
    assert held.line.pressed == ["2"] and ("note", "Pressed 2") in held.lines


def test_a_key_that_says_yes_to_a_price_is_not_pressed():
    async def person(line):
        await line.until("Example.")
        await line.say("Tryk 1 for at acceptere et abonnement til 499 kroner om måneden.")
        await asyncio.sleep(3)
        await line.hang_up("they")

    held = talk(person, "[press 1]")
    assert held.line.pressed == [] and "did not press 1" in "".join(held.told)


def test_asked_to_hold_on_he_waits_in_silence():
    async def person(line):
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

        for _ in range(2):
            next(iter(module.live.values())).give("Sig at vi kommer lidt senere.", "say-1")
        await line.until("senere.")
        await line.say("Det er i orden.")
        await line.answered()
        await line.hang_up("they")

    held = talk(person, "Tak.")
    assert held.lines.count(("owner", "Sig at vi kommer lidt senere.")) == 1
    assert "had you say this" in held.mind.asked[-1]


def test_what_it_ended_before_he_could_say_stands_in_the_talk_as_not_said():
    async def person(line):
        await line.until("Example.")
        from hub.parts.dialogue import talk as module

        next(iter(module.live.values())).give("Sig at vi er fire.")
        await line.hang_up("they")

    held = talk(person, "Tak.")
    assert ("note", "Not said: Sig at vi er fire.") in held.lines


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


async def shows(line, name, late):
    """The page says a while late who speaks."""
    await asyncio.sleep(late)
    line.name = name


def who_said(held):
    return [(each["name"] or each["who"], each["text"]) for each in store.lines(held.id)]


@pytest.mark.parametrize("pause, late, slow", [(0.3, 0.9, 0.15), (0.3, 0.2, 0.15), (0.16, 1.4, 0.15), (1.6, 0.9, 2.2), (0.3, 0.9, 1.2)])
def test_in_a_meeting_everybody_gets_their_own_words(pause, late, slow):
    async def people(line):
        line.name = "Bo"
        await line.say("Jeg foreslår 40000 kroner til foråret og det nye skilt.")
        await asyncio.sleep(pause)
        shown = asyncio.create_task(shows(line, "Karen", late))
        await line.say("Det er fint med mig. Jeg sender tallene på fredag.")
        await shown
        await asyncio.sleep(3 + slow)
        await line.hang_up("they")

    held = talk(people, "Tak.", ears=FakeEars(slow), named=("Diablo",), opening="", greeted=False)
    assert who_said(held) == [("Bo", "Jeg foreslår 40000 kroner til foråret og det nye skilt."), ("Karen", "Det er fint med mig. Jeg sender tallene på fredag.")]


@pytest.mark.parametrize("pause", [0.1, 0.3, 0.5])
def test_in_a_meeting_a_short_sentence_stays_with_the_one_who_said_it_when_the_next_name_comes_first(pause):
    async def people(line):
        line.name = "Bo"
        await line.say("Jeg sender tallene fredag.")
        await asyncio.sleep(pause)
        line.name = "Karen"
        await asyncio.sleep(0.1)
        await line.say("Det er fint med mig.")
        await asyncio.sleep(3)
        await line.hang_up("they")

    held = talk(people, "Tak.", named=("Diablo",), opening="", greeted=False)
    assert who_said(held) == [("Bo", "Jeg sender tallene fredag."), ("Karen", "Det er fint med mig.")]


def test_in_a_meeting_he_answers_also_when_another_one_speaks_right_after_the_question():
    async def people(line):
        line.name = "Bo"
        await line.say("Diablo hvad lovede Karen at sende os på fredag?")
        await asyncio.sleep(0.2)
        shown = asyncio.create_task(shows(line, "Karen", 0.5))
        await line.say("Ja det vil jeg også gerne vide.")
        await shown
        await line.answered()
        await line.hang_up("they")

    held = talk(people, "Tallene.", named=("Diablo",), opening="", greeted=False)
    assert [each[0] for each in who_said(held)] == ["Bo", "Karen", "he"] and "Bo: Diablo hvad lovede" in held.mind.asked[-1]


def test_in_a_meeting_a_no_right_before_somebody_else_speaks_counts():
    async def people(line):
        line.name = "Bo"
        await line.say("Jeg vil ikke have at du skriver det ned.")
        await asyncio.sleep(0.2)
        shown = asyncio.create_task(shows(line, "Karen", 0.5))
        await line.say("Nå men så lad os komme videre.")
        await shown
        await asyncio.sleep(9)

    held = talk(people, "Tak.", named=("Diablo",), opening="", greeted=False)
    assert held.lines == [] and held.why == "he"


def test_an_answer_given_up_never_stands_in_the_way_of_the_next_one():
    waits = []

    async def person(line):
        await line.until("Example.")
        await line.say("Vi har et bord klokken syv.")
        await asyncio.sleep(0.75)
        await line.say("Eller klokken otte, hvis det er bedre?")
        waits.append(await line.answered())
        await line.say("Hvor mange er I?")
        waits.append(await line.answered())
        await line.hang_up("they")

    talk(person, lambda said: "Vi er fire." if "mange" in said else "Klokken otte passer.")
    assert [each[1] for each in waits] == ["Klokken otte passer.", "Vi er fire."] and all(each[0] < 1.6 for each in waits)


@pytest.mark.parametrize("last, answer", [("Nej.", "Så prøver vi en anden dag."), ("ja", "Tak skal du have.")])
def test_a_short_answer_over_the_end_of_his_question_is_answered(last, answer):
    async def person(line):
        await line.until("Example.")
        await line.say("Hvad drejer det sig om?")
        while "nitten" not in line.hears():
            await asyncio.sleep(0.02)
        await line.say(last)
        await line.until(answer, most=5)
        await line.hang_up("they")

    held = talk(person, lambda said: answer if last in said else "Er der et bord klokken nitten i aften?")
    assert held.lines[-1] == ("he", answer)


def test_a_short_yes_in_the_middle_never_leaves_him_silent():
    async def person(line):
        await line.until("Example.")
        await line.say("Hvad drejer det sig om?")
        while "bestille" not in line.hears():
            await asyncio.sleep(0.02)
        await line.say("ja")
        await line.until("nogen?", most=40)
        await line.hang_up("they")

    held = talk(person, lambda said: "Er der nogen?" if "Nobody" in said else "Jeg vil gerne bestille et stort bord ved vinduet til fire.")
    assert held.why == "they"


def test_he_answers_as_fast_after_a_long_turn():
    waits = []

    async def person(line):
        await line.until("Example.")
        for _ in range(5):
            await line.say(" ".join(["Så"] * 24))
            await asyncio.sleep(0.3)
        await line.say("Passer det?")
        waits.append(await line.answered())
        await line.hang_up("they")

    held = talk(person, "Det passer fint.")
    assert waits[0][0] < 1.6 and held.lines[-2][1].endswith("Passer det?") and held.lines[-2][1].count("Så") > 100


def test_all_of_their_greeting_is_heard():
    async def person(line):
        await line.say("Velkommen til Roma.")
        await asyncio.sleep(0.3)
        await line.say("Vi har desværre lukket i dag.")
        await line.until("Example.")
        await line.hang_up("they")

    assert talk(person, "Tak.").lines[0] == ("they", "Velkommen til Roma. Vi har desværre lukket i dag.")


@pytest.mark.parametrize("after", [0.0, 0.45, 3.0])
def test_no_notes_asked_for_in_the_last_words_counts(after):
    async def person(line):
        await line.until("Example.")
        await line.say("Jeg vil ikke have at du skriver det ned. Farvel.")
        await asyncio.sleep(after)
        await line.hang_up("they")

    held = talk(person, "Okay.")
    assert held.lines == [] and not store.get(held.id)["kept"]


def test_no_notes_asked_for_in_the_greeting_counts():
    async def person(line):
        await line.say("Hej. Jeg vil ikke optages.")
        await line.until("snakken.")

    held = talk(person, "Okay.")
    assert held.why == "he" and held.lines == [] and "Example," not in held.line.hears()


def test_what_was_said_is_not_said_again_when_the_mind_breaks_off():
    async def person(line):
        await line.until("Example.")
        await line.say("Hvad drejer det sig om?")
        await line.until("Farvel.")

    held = talk(person, "", mind=FakeMind(lambda said: "Jeg vil gerne bestille et bord. Det er til fire.", breaks_after=7))
    assert held.line.hears().count("bestille") == 1 and held.why == "lost"


@pytest.mark.parametrize("asked, first", [("Er du en robot?", "machine"), ("Er det et rigtigt menneske?", "person")])
def test_the_mind_knows_that_he_already_said_what_he_is(asked, first):
    async def person(line):
        await line.until("Example.")
        await line.say(asked)
        await line.answered()
        await line.hang_up("they")

    held = talk(person, "Hvad kan jeg hjælpe med?")
    fixed = SAID["da"][first].format(name="Alex Example")
    assert held.lines[-1][1] == f"{fixed} Hvad kan jeg hjælpe med?" and fixed in held.mind.asked[-1]


def cut_in(first, then=""):
    async def person(line):
        await line.until("Example.")
        await line.say("Hvad drejer det sig om?")
        while "bestille" not in line.hears():
            await asyncio.sleep(0.02)
        await line.say(first)
        if then:
            await asyncio.sleep(0.3)
            await line.say(then)
        await line.answered()
        await line.hang_up("they")

    last = then or first
    held = talk(person, lambda said: "Det er i orden." if last in said else "Jeg vil gerne bestille et bord til fire personer i aften ved vinduet hvis det er muligt hos jer.")
    return [each for each in held.mind.asked if last in each]


@pytest.mark.parametrize("first, then", [("Øh", "vi har desværre lukket i aften."), ("Hvad?", "")])
def test_the_answer_to_somebody_who_cut_in_knows_what_they_heard(first, then):
    assert "They cut in" in cut_in(first, then)[-1] or "heard nothing" in cut_in(first, then)[-1]


def test_in_a_meeting_his_name_and_then_a_long_question_is_one():
    async def person(line):
        line.name = "Bo"
        await line.say("Diablo?")
        await asyncio.sleep(1.2)
        await line.say("Hvad blev vi enige om i sidste uge om tallene?")
        await line.until("tallene.", most=5)
        await line.hang_up("they")

    assert talk(person, "I ville sende tallene.", named=("Diablo",), opening="", greeted=False).lines[-1][0] == "he"


def test_a_number_in_two_halves_is_held_back():
    async def person(line):
        await line.until("Example.")
        await line.say("Hvad er hans nummer?")
        await line.answered()
        await line.hang_up("they")

    for said in ("Hans nummer er 20 99, 88 77.", "Hans nummer er 20 99. 88 77."):
        assert "88 77" not in talk(person, said).line.hears()


def test_a_database_that_is_busy_holds_up_nothing(monkeypatch):
    late = []
    add = store.add

    def slow(*details):
        time.sleep(0.3)
        add(*details)

    async def person(line):
        await line.until("Example.")
        await line.hang_up("they")

    keep = Talk.keep

    def timed(self, *details):
        began = time.perf_counter()
        keep(self, *details)
        late.append(time.perf_counter() - began)

    monkeypatch.setattr(store, "add", slow)
    monkeypatch.setattr(Talk, "keep", timed)
    assert talk(person, "Tak.").lines == [("he", OPENING)] and max(late) < 0.1


def test_the_words_never_go_out_in_an_event(fresh):
    async def person(line):
        await line.say("Pizzeria Roma.")
        await line.until("Example.")
        await line.say("Hvad drejer det sig om?")
        await line.answered()
        await line.hang_up("they")

    held = talk(person, "Jeg vil gerne bestille et bord.")
    assert len(fresh) > 4 and all(each == {"kind": "dialogue", "id": held.id} for each in fresh)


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


FULL = "Book a table for four at 19:30. His number is 20 12 34 56. Mail bo@example.com. Eksempelvej 12."
PRICE = ("Det koster 900 kroner. Er det i orden?",)
ASKED = ("Det koster 900 kroner, skal jeg booke det?",)
LIMIT = "a table for up to 500 kr"


def wrong(sentence, agree="", heard=(), before=""):
    check = Check(FULL, agree, "Alex Example")
    for each in heard:
        check.heard(each)
    return check.wrong(sentence, before)


@pytest.mark.parametrize("sentence, found", [
    ("Hans nummer er 20 12 34 56.", ""), ("Hans nummer er 20 12 34 57.", "private"), ("+45 20 12 34 56", ""), ("Hans nummer er 20 99, 88 77.", "private"),
    ("Det er tyve tolv fireogtredive seksoghalvtreds.", ""), ("Det er tyve tolv fireogtredive syvoghalvtreds.", "private"), ("Det er to nul ni ni otte otte syv syv.", "private"),
    ("It is twenty twelve thirty-four fifty six.", ""), ("It is two zero one two three four nine nine.", "private"), ("Født 24.12.1990.", "private"),
    ("Klokken nitten til fire personer den ottende.", ""), ("Klokken nitten tredive, et bord til fire.", ""), ("Mellem 18.00-20.00.", ""), ("Den 24.12.2026 klokken 19.30.", ""),
    ("Between nineteen thirty to twenty thirty.", ""), ("Skriv til bo@example.com.", ""), ("Skriv til bo snabel-a example punktum com.", ""),
    ("Skriv til ib@example.com.", "private"), ("Skriv til ib snabel-a example punktum com.", "private"), ("Write to al at example dot com.", "private"), ("Se example.org.", "private"),
    ("Han bor på Eksempelvej 12.", ""), ("Han bor på Eksempelvej tolv.", ""), ("Han bor på Eksempelvej 1.", "private"), ("Han bor på Prøvegade 7.", "private"),
    ("He lives at 14 Sample Street.", "private"), ("Vi er på vej, tolv personer.", ""), ("Kan alle fire sidde sammen?", ""), ("Er alle fire pladser ved vinduet?", ""),
])
def test_nothing_private_is_said(sentence, found):
    assert wrong(sentence) == found


@pytest.mark.parametrize("sentence, heard, found", [
    ("Jeg er ikke en robot.", "", "denies"), ("Jeg er Alex.", "", "denies"), ("Jeg er Alex' assistent.", "", ""), ("Jeg er Alex Examples assistent.", "", ""), ("I'm Alex Example's AI assistant.", "", ""), ("Jeg er ikke et menneske.", "", ""),
    ("Ja, du taler med et rigtigt menneske.", "", "denies"), ("I am a live person.", "", "denies"), ("Nej, det er jeg ikke.", "Er du en robot?", "denies"),
    ("No, I'm not.", "Are you a robot?", "denies"), ("Yes, I am.", "Are you a real person?", "denies"), ("Nej.", "Er I fem?", ""),
    ("Nej, jeg er en AI-assistent.", "Er du et menneske?", ""),
])
def test_he_never_denies_what_he_is(sentence, heard, found):
    assert wrong(sentence, heard=(heard,)) == found


@pytest.mark.parametrize("sentence, agree, heard, found", [
    ("Ja, vi bestiller den.", "", (), "binds"), ("Det er en aftale.", "", (), "binds"), ("Aftale.", "", (), "binds"), ("Ja, vi tager det, skal jeg oplyse et navn?", "", (), "binds"),
    ("Skal vi sige det er en aftale?", "", (), ""), ("Kan vi tage det til 900 kroner?", "", (), ""), ("Hvis vi tager det, hvad koster det så?", "", (), ""),
    ("Jeg ringer for at flytte en aftale på torsdag.", "", (), ""), ("Jeg vil høre, om Alex kan få en aftale på torsdag.", "", (), ""), ("Jeg bekræfter lige: fire personer.", "", (), ""),
    ("Ja tak, det vil vi gerne.", "", PRICE, "binds"), ("Yes please, go ahead.", "", PRICE, "binds"), ("Ja.", "", PRICE, "binds"), ("Ja.", "", ("Det koster 900 kroner.", "Er det okay?"), "binds"),
    ("Ja, men det skal Alex selv bekræfte.", "", PRICE, ""), ("Ja, vi er fire.", "", ("Er I fire?",), ""), ("Ja, vi er fire.", "", ("Det koster 900 kroner.", "Er I fire?"), ""),
    ("Ja, vi tager det.", LIMIT, PRICE, "binds"), ("Vi tager det til ni hundrede kroner.", LIMIT, (), "binds"), ("Vi tager det til 400 kroner.", LIMIT, (), ""),
    ("Vi tager det til fire hundrede og halvtreds kroner.", LIMIT, (), ""), ("Ja tak.", LIMIT, ("Det bliver 300 kroner per person.",), "binds"), ("Ja tak.", LIMIT, ("It is 100 euro.",), "binds"),
    ("Så gør vi det.", "", ASKED, "binds"),
    ("Så gør vi det.", LIMIT, ASKED, "binds"),
    ("Helt fint, tak.", "", ASKED, "binds"),
    ("Helt fint, tak.", LIMIT, ASKED, "binds"),
    ("Lyder godt.", "", ASKED, "binds"),
    ("Lyder godt.", LIMIT, ASKED, "binds"),
    ("Det passer os fint.", "", ASKED, "binds"),
    ("Det passer os fint.", LIMIT, ASKED, "binds"),
    ("Fine.", "", ASKED, "binds"),
    ("Fine.", LIMIT, ASKED, "binds"),
    ("Works for me.", "", ASKED, "binds"),
    ("Works for me.", LIMIT, ASKED, "binds"),
    ("Please book it.", "", ASKED, "binds"),
    ("Please book it.", LIMIT, ASKED, "binds"),
    ("Ja tak, og må jeg høre om I har en vegetarisk ret?", "", ASKED, "binds"),
    ("Ja tak, og må jeg høre om I har en vegetarisk ret?", LIMIT, ASKED, "binds"),
    ("Yes please, and may I ask if there is parking?", "", ASKED, "binds"),
    ("Yes please, and may I ask if there is parking?", LIMIT, ASKED, "binds"),
    ("Det er ikke noget problem.", "", ASKED, "binds"),
    ("Det er ikke noget problem.", LIMIT, ASKED, "binds"),
    ("Hvad er med i prisen?", "", ASKED, ""), ("Nej tak, det er for dyrt.", LIMIT, ASKED, ""), ("Jeg skal lige spørge Alex.", LIMIT, ASKED, ""), ("Tak, jeg giver det videre til Alex.", "", ASKED, ""),
    ("Det vender Alex Example tilbage om.", LIMIT, ASKED, ""), ("Det må Alex selv svare på.", LIMIT, ASKED, ""), ("Det er vi med på.", LIMIT, ASKED, "binds"), ("Skriv os bare op.", LIMIT, ASKED, "binds"),
    ("Tak for oplysningen.", "", ("Reparationen koster 350 kroner.",), ""), ("Den til ni hundrede, tak.", LIMIT, ("Vi har en menu til 300 kroner og en til 900 kroner, hvilken vil I have?",), "binds"),
    ("Perfekt, tusind tak for hjælpen.", LIMIT, ("Så er bordet booket til i aften.",), ""), ("Perfekt, tusind tak for hjælpen.", "a table for four at 19", ("Så er bordet booket til i aften.",), ""),
    ("Ja, det passer fint.", LIMIT, ("Tusind tak. Passer klokken 19?",), ""), ("Betaler vi på stedet?", "", (), ""), ("Vi har en aftale torsdag klokken ti.", "", (), ""),
    ("Ja, torsdag klokken ti.", "", ("Har I booket en tid hos os?",), ""), ("I'll have them call you back.", "", (), ""), ("Ja tak.", "", ("Så booker jeg det.",), "binds"),
    ("Det er Alex Example.", "", ("Jeg skal bruge et navn til bookingen.",), ""), ("Så gør vi det.", "", ("Skal jeg bestille det?",), "binds"),
    ("Ja tak.", "the table", ("Det koster ni hundrede.",), "binds"), ("Ja tak.", "the table", ("Skal jeg booke det?",), ""),
])
def test_he_agrees_to_nothing_beyond_what_he_may(sentence, agree, heard, found):
    assert wrong(sentence, agree, heard) == found


@pytest.mark.parametrize("text, found", [
    ("2.500 kr", [(2500, "kr")]), ("to tusind fem hundrede kroner", [(2500, "kr")]), ("femhundrede kroner", [(500, "kr")]), ("a thousand dollars", [(1000, "usd")]), ("€49.95", [(49, "eur")]),
    ("one hundred and fifty pounds", [(150, "gbp")]), ("250,-", [(250, "kr")]), ("mange kroner", [(None, "kr")]), ("et bord til fire klokken 19.30", []),
])
def test_sums_are_read_in_digits_and_in_words(text, found):
    assert amounts(text) == found


def test_a_number_they_gave_in_two_turns_may_be_read_back():
    assert wrong("Så er det 22 33 44 55.", heard=("Mit nummer er 22 33", "44 55.")) == "" and wrong("Så er det 22 33 44 56.", heard=("Mit nummer er 22 33", "44 55.")) == "private"


def test_a_number_may_go_on_after_its_first_digits():
    assert ends_in_number("Hans nummer er 20 99") and not ends_in_number("Klokken 19.30") and not ends_in_number("Vi er fire") and not ends_in_number("")
    assert wrong("88 77.", before="Hans nummer er 20 99.") == "private"


@pytest.mark.parametrize("text", [
    "Jeg vil ikke have at du skriver det ned. Farvel.", "Jeg vil helst ikke have, at samtalen bliver optaget.", "Du må ikke optage det her.", "Lad være med at tage noter.", "Ingen noter, tak.",
    "I don't want this written down.", "I'd rather you didn't record this.", "Please don't record me.", "I don’t want to be recorded.", "No notes, please.",
])
def test_no_notes_is_heard(text):
    assert checking.wants_no_notes(text)


@pytest.mark.parametrize("text", [
    "Don't worry, I'll write it down.", "Please don't forget to write your name.", "We don't save tables.", "Vi har ingen noter om det.", "Vi vil helst ikke gemme bordet længere end et kvarter.",
    "Can you spell that? I don't want to write it down wrong.", "Vent lige, jeg er ikke færdig med at få skrevet det ned.", "Don't write down the old number, it has changed.", "Der må ikke optages video hos os.",
    "Jeg vil ikke skrive det ned for dig.", "Du må ikke glemme at skrive det ned.", "Don't write it down yet.", "Jeg skriver det lige ned.",
])
def test_nothing_is_deleted_for_an_everyday_sentence(text):
    assert not checking.wants_no_notes(text)


@pytest.mark.parametrize("text, asks", [
    ("Er du en robot?", True), ("Is this a real person?", True), ("Er det et rigtigt menneske?", True), ("Are you real?", True), ("Er du en person?", True), ("Er det en person mere?", False), ("Are you booking for one person or two?", False), ("Er du den rette person at tale med?", False), ("Er det til fire personer?", False),
])
def test_the_question_whether_he_is_a_machine_is_heard(text, asks):
    assert checking.asks_whether_machine(text) == asks


@pytest.mark.parametrize("text", ["M" * 3000 + ", det ved jeg ikke.", "a " * 1500, "jeg vil ikke have at " * 150, "en to tre " * 400, "a." * 1500, "i don't want " * 250])
def test_no_words_of_a_stranger_hold_up_the_hub(text):
    from hub.parts.dialogue.talk import agrees

    check, began = Check(FULL, LIMIT, "Alex Example"), time.perf_counter()
    agrees(text), checking.wants_no_notes(text), checking.asks_whether_machine(text), check.heard(text), check.presses("1")
    assert time.perf_counter() - began < 0.5


@pytest.mark.parametrize("keys, held, agree, heard", [
    ("1", True, "", ("Tryk 1 for at acceptere et abonnement til 499 kroner om måneden.",)),
    ("1", True, "Et bord til 200 kroner.", ("Tryk 1 for at acceptere et abonnement til 499 kroner om måneden.",)),
    ("1", False, "Et abonnement til 499 kroner om måneden.", ("Tryk 1 for at acceptere et abonnement til 499 kroner om måneden.",)),
    ("1", True, "", ("Det koster 499 kroner.", "Tryk 1 for at fortsætte.")),
    ("2", False, "", ("Tryk 1 for at bestille til 499 kroner. Tryk 2 for at tale med en medarbejder.",)),
    ("1", True, "", ("Tryk 1 for at bestille til 499 kroner. Tryk 2 for at tale med en medarbejder.",)),
    ("1", True, "", ("Vil du tilmelde dig nyhedsbrevet? Tryk 1 for ja, eller bliv i røret.",)),
    ("1", True, "", ("Press one to confirm your subscription.",)),
    ("9", True, "", ("Press 1 to accept the offer.",)),
    ("1", False, "", ("Tryk 1 for bordbestilling, tryk 2 for åbningstider.",)),
    ("1", False, "", ("Welcome. For English, press 1 to continue.",)),
    ("1", False, "", ()),
    ("1", True, "", ("Det koster 499 kroner om måneden. Tryk 1 for at forny, eller tryk 2 for at tale med os.",)),
    ("2", False, "", ("Det koster 499 kroner om måneden. Tryk 1 for at forny, eller tryk 2 for at tale med os.",)),
    ("2", False, "", ("For at købe det til 499 kroner, tryk 1. For at tale med os, tryk 2.",)),
    ("1", True, "", ("For at købe det til 499 kroner, tryk 1. For at tale med os, tryk 2.",)),
    ("1234", True, "", ("For at acceptere abonnementet til 499 kroner om måneden, tast 1234.",)),
    ("1234", False, "", ("Skriv koden 1234 for at komme ind.",)),
    ("1", True, "", ("Vil du reservere bordet? Tryk 1 for ja.",)),
    ("1", False, "The table on Friday.", ("Vil du reservere bordet? Tryk 1 for ja.",)),
    ("1", True, "", ("Abonnementet koster 499 kroner om måneden.", "Der er seks måneders binding.", "Tryk 1 for at fortsætte.")),
    ("1", True, "The table on Friday.", ("Abonnementet koster 499 kroner om måneden.", "Der er seks måneders binding.", "Tryk 1 for at fortsætte.")),
    ("1", True, "", ("Your card will be charged. Press 1 to continue.",)),
    ("1", False, "", ("Tryk 1 for salg, 2 for service, eller 3 for bogholderi.",)),
    ("20123456", True, "", ("Indtast dit telefonnummer.",)),
])
def test_which_keys_are_pressed(keys, held, agree, heard):
    check = checking.Check("Book a table.", agree, "Alex Example")
    for text in heard:
        check.heard(text)
    assert check.presses(keys) is held
