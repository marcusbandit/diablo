import json
from pathlib import Path
from unittest import mock

import pytest

from hub import cues, feelings, personas

FACES = Path(__file__).resolve().parents[1] / "assets/faces"


def jev(**answers):
    asked = []

    def ask(state, questions, timeout=None, origin=""):
        asked.append((state, questions, origin))
        return answers
    ask.asked = asked
    return ask


@pytest.mark.parametrize("persona", personas.PERSONAS)
def test_every_feeling_has_faces_and_every_face_list_a_feeling(persona):
    table = json.loads((FACES / persona / "moments.json").read_text())
    assert set(feelings.FEELINGS) == set(table["feelings"])


def test_every_feeling_cue_she_can_write_names_a_feeling():
    moods = [c.id for c in cues.CATALOGUE if c.kind == cues.EMOTION]
    assert set(moods) <= set(feelings.FROM_CUES)
    assert set(feelings.FROM_CUES.values()) <= set(feelings.FEELINGS)


def test_a_sentence_written_with_a_cue_never_asks_jev():
    ask = jev()
    assert feelings.tag(["[excited] It shipped!", "[sad] But the cake is gone."], ask) == ["excited", "sad"]
    assert ask.asked == []


def test_only_the_open_sentences_are_asked_in_one_call():
    ask = jev(s2="teasing", s3="nonsense")
    assert feelings.tag(["[proud] Done.", "Told you so.", "It is Tuesday."], ask) == ["proud", "teasing", "plain"]
    assert len(ask.asked) == 1 and set(ask.asked[0][1]) == {"s2", "s3"} and ask.asked[0][2] == "jev feelings"


def test_jev_away_or_broken_leaves_her_plain():
    assert feelings.tag(["Hello there."], lambda *a, **k: None) == ["plain"]
    assert feelings.tag(["Hello there."], mock.Mock(side_effect=OSError)) == ["plain"]
    assert feelings.react("I got the job", mock.Mock(side_effect=OSError)) == ""


def test_she_reacts_to_what_he_said_unless_it_stirs_nothing():
    assert feelings.react("I got the job", jev(face="excited")) == "excited"
    assert feelings.react("What time is it", jev(face="plain")) == ""
    assert feelings.react("...", jev(face="excited")) == ""


def test_a_line_is_timed_by_its_words():
    said = feelings.spoken("[laughing] Ha, got you. Now I am hungry. Really hungry.")
    words = [[i * 0.5, i * 0.5 + 0.4] for i in range(9)]
    assert feelings.timed(said, ["joke", "sulky", "sulky"], words) == [[0.0, "joke"], [1.5, "sulky"]]
    assert feelings.timed(said, None, words) == []


def test_a_clip_of_unknown_length_is_tracked_by_its_letters():
    found = feelings.track("Aaaa aaaa. Bbbb bbbb.", jev(s1="happy", s2="sad"))
    assert [f for _, f in found] == ["happy", "sad"] and found[0][0] == 0 and found[1][0] == pytest.approx(0.5, abs=0.05)


def test_a_cue_takes_no_time_in_a_clip():
    assert feelings.track("[laughing] Aaaa. [sad] Bbbb.", jev()) == [[0, "joke"], [0.5, "sad"]]


def test_the_first_feeling_is_told_before_anybody_waits_for_it():
    told = []
    result = feelings.tag_soon(["[happy] Hi!", "[sad] Bye."], jev(), told.append)
    assert told == ["happy"] and result(0) == ["happy", "sad"]
    result = feelings.tag_soon(["Hi!"], jev(s1="friendly"), told.append)
    assert result(2) == ["friendly"] and told[-1] == "friendly"


def test_each_of_them_is_asked_about_by_name():
    for persona, name, other, they in ((personas.MILIM, "Milim", "Diablo", "she"), (personas.DIABLO, "Diablo", "Milim", "he")):
        ask = jev(s1="proud", face="amazed")
        assert feelings.tag(["Told you so."], ask, persona=persona) == ["proud"]
        assert feelings.react("I got the job", ask, persona=persona) == "amazed"
        for state, questions, _ in ask.asked:
            asked = str(questions)
            assert name in state and other not in state + asked and f"{they} " in asked
            assert (" she " in asked) == (they == "she")
