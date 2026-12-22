"""The pronunciation check on lines whose accent is known for sure, since their pitch is drawn onto a made voice
(accent/voice.py). evals/accent scores it on native speakers; this holds the promises: a wrong accent is named with its mora, and
anything doubtful is never called wrong. Needs the models (deploy/accent-install.sh --files) and accent/requirements.txt."""

import http.client
import json
import threading
from http.server import ThreadingHTTPServer
from urllib.parse import quote

import numpy as np
import pytest

from accent import accents, beats, falls, judge, service, sounds, voice
from evals.accent import alter, data
from hub.parts.practice import pitch

RATE = 16000


@pytest.fixture(scope="module")
def desk():
    made = service.Desk(data.MODELS)
    made._load()
    return made


@pytest.fixture(scope="module")
def mouth(desk):
    """Says a word with the accent it is given, in a man's range, as deep and as wide as asked."""
    def say(line, kana, accent, middle=120, wide=1.0, late=0.0):
        contour = data.one_phrase(pitch.morae(kana), accent)
        base = desk.voice.made(line)
        said, _ = desk.tools.aligner.align(desk.tools.aligner.hear(base), pitch.morae(kana))
        places, heights = voice.tune(contour)
        return alter.alter(base, alter.edges(said), lambda place: np.interp(place, places + late, heights) * wide, middle), contour

    return say


WORDS = [("友達", "ともだち", 0), ("先生", "せんせい", 3), ("飲み物", "のみもの", 2), ("食べ物", "たべもの", 3), ("図書館", "としょかん", 2)]


LENGTHS = [("飛行機", "ひこうき", 2, 2), ("学校", "がっこう", 0, 1), ("雑誌", "ざっし", 0, 1), ("先生", "せんせい", 3, 1), ("病院", "びょういん", 0, 1),
           ("美味しいです", "おいしいです", 3, 3)]


def test_a_contour_gives_its_accent_back():
    for count in range(2, 7):
        for accent in range(count + 1):
            assert judge.accent_of(data.one_phrase(["か"] * count, accent)[0]) == accent


def test_the_right_accent_is_never_called_wrong(desk, mouth):
    found = [desk.judge(*_args(line, mouth(line, kana, accent, down))) for line, kana, accent in WORDS for down in (110, 180)]
    assert not [one for one in found if one["verdict"] == "off"]
    assert sum(one["verdict"] == "right" for one in found) >= 4


@pytest.mark.parametrize("late", [0.0, 0.3, 0.5])
def test_the_steps_of_the_card_said_late_or_wide_are_not_called_wrong(desk, mouth, late):
    lines = [(line, kana, accent) for line, kana, accent, *_ in (*WORDS, *LENGTHS)]
    found = {(line, middle): desk.judge(*_args(line, mouth(line, kana, accent, middle, 1.4, late))) for line, kana, accent in lines for middle in (110, 120, 180)}
    assert not {key: one["problems"] for key, one in found.items() if any(told["kind"] in ("fall", "no fall", "early", "late") for told in one["problems"])}


def _args(line, said):
    return said[0], line, said[1]


def test_a_wrong_accent_is_caught_where_it_fell_and_is_never_called_right(desk, mouth):
    caught = 0
    for line, kana, accent in WORDS:
        target = data.one_phrase(pitch.morae(kana), accent)
        for wrong in {1, 2, 3} - {accent, *(desk.listed.accepted(line, target, judge.accent_of)[0] or ())}:
            audio, _ = mouth(line, kana, wrong)
            found = desk.judge(audio, line, target)
            assert found["verdict"] != "right", (line, wrong)
            for problem in found["problems"]:
                if problem["kind"] in ("fall", "early", "late"):
                    caught += 1
                    assert problem["said"] == wrong and problem["mora"] == wrong - 1
                    assert problem["kind"] == ("fall" if not accent else "early" if wrong < accent else "late")
    assert caught >= 4


def test_a_word_with_two_accents_is_right_either_way(desk, mouth):
    audio, contour = mouth("電車", "でんしゃ", 1)
    assert 1 in desk.listed.accepted("電車", data.one_phrase(pitch.morae("でんしゃ"), 0), judge.accent_of)[0]
    assert desk.judge(audio, "電車", data.one_phrase(pitch.morae("でんしゃ"), 0))["verdict"] != "off"


def test_an_accent_no_dictionary_backs_is_never_called_wrong(desk, mouth):
    audio, _ = mouth("友達", "ともだち", 2)
    flat = data.one_phrase(pitch.morae("ともだち"), 0)
    assert not [one for one in judge.judge(audio, flat, desk.tools, [None])["problems"] if one["kind"] == "fall"]


def test_a_fall_after_the_last_mora_is_flat_until_something_follows(desk, mouth):
    audio, _ = mouth("花", "はな", 0)
    assert desk.judge(audio, "花", data.one_phrase(["は", "な"], 2))["verdict"] != "off"


@pytest.mark.parametrize("spoil", [
    lambda audio, rng: np.zeros(RATE, np.float32),
    lambda audio, rng: rng.normal(0, 0.1, RATE).astype(np.float32),
    lambda audio, rng: audio[: RATE // 10],
    lambda audio, rng: alter.noisy(audio, 0, rng),
    lambda audio, rng: audio * 0.0005,
    lambda audio, rng: np.zeros(0, np.float32),
    lambda audio, rng: np.zeros(RATE * 19, np.float32),
])
def test_what_cannot_be_heard_gets_no_verdict(desk, mouth, spoil):
    audio, _ = mouth("友達", "ともだち", 2)
    found = desk.judge(spoil(audio, np.random.default_rng(1)), "友達", data.one_phrase(pitch.morae("ともだち"), 0))
    assert found["verdict"] == "none" and found["why"] and not found["problems"]


def test_a_recording_cut_close_to_the_voice_needs_more_certainty(desk, mouth):
    audio, contour = mouth("飲み物", "のみもの", 2)
    said, _ = desk.tools.aligner.align(desk.tools.aligner.hear(audio), pitch.morae("のみもの"))
    close = audio[int((said[0][1][0][1] - 0.02) * RATE):int((said[-1][1][-1][2] + 0.02) * RATE)]
    assert judge.judge(audio, contour, desk.tools)["clear"] > judge.NOISE_DB
    found = judge.judge(close, contour, desk.tools)
    assert found["clear"] is None and not [one for one in found["problems"] if one["kind"] in ("long", "stress")]


@pytest.mark.parametrize("room", [None, (0.35, 30), (1.5, 30), (4.0, 30), (0.35, 17)])
def test_another_word_gets_no_verdict_however_much_room_is_around_it(desk, mouth, room):
    for said, kana, asked, other in (("図書館", "としょかん", "飲み物", "のみもの"), ("友達", "ともだち", "先生", "せんせい"), ("先生", "せんせい", "友達", "ともだち")):
        audio, _ = mouth(said, kana, 2)
        found = desk.judge(alter.room(audio, 3, *room) if room else audio, asked, data.one_phrase(pitch.morae(other), 2))
        assert (found["verdict"], found["why"]) == ("none", "words"), (said, asked)


@pytest.mark.parametrize("seconds, under", [(0.35, 30), (4.0, 30), (6.0, 30), (0.35, 15)])
def test_the_voice_is_found_in_any_room(desk, mouth, seconds, under):
    audio, _ = mouth("友達", "ともだち", 2)
    start, end = judge.spoken(audio)
    voice = audio[start:end]
    first, last = judge.spoken(alter.room(voice, 2, seconds, under))
    lead = int(seconds * RATE)
    assert abs(first - lead) < 0.12 * RATE and abs(last - lead - len(voice)) < 0.2 * RATE


def test_one_clipped_mora_makes_the_next_no_longer():
    said = [("う", [("u", 0.0, 0.06)]), ("ら", [("r", 0.06, 0.18), ("a", 0.18, 0.34)]), ("み", [("m", 0.34, 0.4), ("i", 0.4, 0.55)])]
    assert not judge._lengths(beats.beats(said, beats.load()), data.one_phrase(["う", "ら", "み"], 3), False)


def test_his_pitch_comes_back_mora_by_mora(desk, mouth):
    audio, contour = mouth("友達", "ともだち", 2)
    phrase = desk.judge(audio, "友達", contour)["phrases"][0]
    assert len(phrase["his"]) == len(phrase["held"]) == 4
    assert all(0 <= place <= 1 and abs(height) < 24 for mora in phrase["his"] for place, height in mora)
    json.dumps(phrase)


def timed(morae, lengths, pace=1.0):
    """An alignment with every mora as long as asked, in beats of 0.15 s: a third of it the consonant, when it has one."""
    said, at = [], 0.0
    for mora, length in zip(morae, lengths):
        spans, names = [], {"っ": ["cl"], "ん": ["N"]}.get(mora) or sounds.TABLE[mora]
        for number, name in enumerate(names):
            share = 1.0 if len(names) == 1 else (1 / 3, 2 / 3)[number]
            spans.append((name, at, at + share * length * 0.15 * pace))
            at = spans[-1][2]
        said.append((mora, spans))
    return said


@pytest.mark.parametrize("pace", [0.7, 1.0, 1.8])
def test_a_beat_that_is_not_held_is_short_at_any_pace(pace):
    fits = beats.load()
    for kana, spot, kind in (("けっこんした", 1, "stop"), ("りんごです", 1, "nasal"), ("おかあさんです", 2, "long")):
        morae = pitch.morae(kana)
        for length, called in ((1.0, False), (0.12, True)):
            lengths = [1.0] * len(morae)
            lengths[spot - 1:spot + 1] = [0.7 if called else 1.0, length]
            said = timed(morae, lengths, pace)
            problems = judge._lengths(beats.beats(said, fits), data.one_phrase(morae, 0), False)
            assert [(one["kind"], one["mora"], one["of"]) for one in problems] == ([("short", spot, kind)] if called else []), (kana, length, problems)


def test_a_last_mora_that_is_drawn_out_makes_nothing_before_it_short():
    for kana in ("りんご", "ひこうき", "でんしゃ", "がっこうへ"):
        morae = pitch.morae(kana)
        said = timed(morae, [1.0] * (len(morae) - 1) + [4.0])
        assert not judge._lengths(beats.beats(said, beats.load()), data.one_phrase(morae, 0), False), kana


def test_a_line_said_slowly_is_not_held_too_long(desk, mouth):
    for line, kana, accent, _ in LENGTHS:
        audio, contour = mouth(line, kana, accent)
        aligned, _ = desk.tools.aligner.align(desk.tools.aligner.hear(audio), pitch.morae(kana))
        slow = alter.alter(audio, alter.edges(aligned), stretch=np.full(len(aligned), 1.7))
        assert not [one for one in desk.judge(slow, line, contour)["problems"] if one["kind"] in ("short", "long")], line


def test_the_room_before_a_word_is_no_part_of_its_first_mora(desk, mouth):
    heard = 0
    for line, kana, accent in (("内堀", "うちぼり", 0), ("浮世絵", "うきよえ", 3), ("友達", "ともだち", 0)):
        audio, contour = mouth(line, kana, accent)
        start, end = judge.spoken(audio)
        plain = judge.judge(audio[start:end], contour, desk.tools)["phrases"][0]["held"][0]
        for seed in range(4):
            found = judge.judge(alter.room(audio[start:end], seed), contour, desk.tools)
            assert not found["phrases"] or abs(found["phrases"][0]["held"][0] - plain) < 0.06, (line, seed)
            heard += bool(found["phrases"])
            assert not [one for one in found["problems"] if one["kind"] in ("short", "long")], (line, seed)
    assert heard >= 8


def test_the_morae_that_hold_are_known():
    assert sounds.holds(["が", "っ", "こ", "う"]) == [False, True, False, True]
    assert sounds.holds(["せ", "ん", "せ", "い"]) == [False, True, False, True]
    assert sounds.holds(["お", "い", "し", "い"]) == [False, False, False, True]


def test_accents_know_what_follows_a_word(desk):
    def right(line, kana, accent):
        return desk.listed.accepted(line, data.one_phrase(pitch.morae(kana), accent), judge.accent_of)[0]

    assert right("食べます", "たべます", 3) == [3]
    assert right("食べます", "たべます", 2) is None
    assert 0 in right("友達が", "ともだちが", 0)
    assert right("食べません", "たべません", 4) == [4]
    assert right("友達です。", "ともだちです", 5) == right("友達です", "ともだちです", 5) == [5]
    assert right("男の", "おとこの", 3) is None and right("男の", "おとこの", 0) is None
    assert right("男が", "おとこが", 3) == [3]
    assert accents.count("きょう") == 2


def test_the_pitch_it_draws_is_the_one_on_the_steps():
    for count in range(2, 6):
        for accent in range(count + 1):
            contour = data.one_phrase(["か"] * count, accent)
            _, heights = voice.tune(contour)
            mora = heights[::2]
            steps = [high for _, high in contour[0]["moras"]]
            assert all((after - before > 2) == (next_one > one) and (before - after > 2) == (next_one < one)
                       for before, after, one, next_one in zip(mora, mora[1:], steps, steps[1:]))


def test_a_version_that_is_not_sure_to_be_right_is_not_said(desk):
    with pytest.raises(voice.Unsaid):
        with_doubt = voice.Voice("/nonexistent")
        with_doubt.say("先生", data.one_phrase(pitch.morae("のみもの"), 2), desk.tools)


def test_the_network_gives_a_chance_for_every_place():
    chance = falls.falls(np.array([[0, 0, 0], [3, 3, 3], [-4, -3, -5]], float), falls.load())
    assert len(chance) == 3 and abs(chance.sum() - 1) < 1e-6 and chance.argmax() == 2
    assert falls.falls(np.full((3, 3), np.nan), falls.load()) is None


def _drawn(count, accent, wide, late):
    """The heights of a phrase said as the card draws it."""
    places, heights = voice.tune(data.one_phrase(["か"] * count, accent))
    high = np.array([[float(np.interp(at + spot - late, places, heights)) * wide for spot in (0.65, 0.4, 0.9)] for at in range(count)])
    return high - np.median(high[:, 0])


@pytest.mark.parametrize("middle", [100, 130, 170, 220])
def test_the_steps_as_the_card_draws_them_are_right_in_any_voice(middle):
    """Natives let the voice fall late, and a learner copies the steps. Both are right."""
    wrong = {}
    for count in range(2, 8):
        for accent in range(count):
            for wide in (0.6, 1.0, 1.6):
                for late in (0.0, 0.2, 0.4, 0.6):
                    chance = falls.falls(_drawn(count, accent, wide, late), falls.load(), middle)
                    if np.argmax(chance) != accent and chance.max() >= judge.OFF_SURE:
                        wrong[count, accent, wide, late] = chance.round(2)
    assert not wrong


@pytest.mark.parametrize("middle", [100, 120, 180])
def test_a_whispered_last_mora_hides_whether_the_voice_fell_into_it(middle):
    for count in range(3, 7):
        for wide in (0.7, 1.0, 1.4):
            high = _drawn(count, 0, wide, 0.0)
            high[-1] = np.nan
            assert falls.falls(high, falls.load(), middle).max() < judge.OFF_SURE, (count, wide)


class Asked:
    """The service on this box, with a desk of the test's own."""

    def __init__(self, desk):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), service.handler_for(desk))
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def __call__(self, method, path, body=b"", line=None):
        ask = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=20)
        ask.request(method, path, body, {"X-Line": quote(json.dumps(line))} if line else {})
        answer = ask.getresponse()
        return answer.status, answer.read()


LINE = {"line": "友達", "contour": data.one_phrase(["と", "も", "だ", "ち"], 0)}


def test_the_service_judges_and_says(desk, mouth):
    ask = Asked(desk)
    status, sound = ask("POST", "/say", json.dumps({"line": "食べ物", "contour": data.one_phrase(pitch.morae("たべもの"), 3)}))
    assert status == 200 and sound[:4] == b"RIFF"
    audio, _ = mouth("友達", "ともだち", 0)
    status, found = ask("POST", "/judge", (audio * 32767).astype("<i2").tobytes(), LINE)
    assert status == 200 and json.loads(found)["verdict"] in ("right", "none")
    assert json.loads(ask("POST", "/judge", voice.wav(audio), LINE)[1])["verdict"] == json.loads(found)["verdict"]
    assert ask("POST", "/judge", b"RIFFnonsense", LINE)[0] == 400
    assert json.loads(ask("GET", "/health")[1])["ok"] is True
    assert ask("GET", "/judge")[0] == 404


@pytest.mark.parametrize("line", [None, {"line": "a"}, {"line": "a", "contour": []}, {"line": "a", "contour": [{"moras": [["か", 2]]}]},
                                  {"line": "a", "contour": [{"moras": [["か", 0]] * 61}]}])
def test_a_request_without_a_line_is_refused(desk, line):
    assert Asked(desk)("POST", "/judge", b"\0" * 100, line)[0] == 400


def test_a_recording_that_is_too_long_is_refused(desk):
    assert Asked(desk)("POST", "/judge", b"\0" * (service.MOST_BYTES + 2), LINE)[0] == 413


def test_a_wav_no_microphone_makes_is_refused_before_it_is_read(desk):
    for rate in (1, 100, 192000):
        assert Asked(desk)("POST", "/judge", voice.wav(np.zeros(4000, np.float32), rate), LINE)[0] == 400


def test_a_box_without_the_models_is_a_fault_and_no_refusal():
    for path, body, line in (("/judge", b"\0" * 32000, LINE), ("/say", json.dumps(LINE).encode(), None)):
        assert Asked(service.Desk("/nonexistent"))("POST", path, body, line)[0] == 500


def test_only_a_few_may_wait_and_the_next_is_told_busy():
    desk, go, done = service.Desk("/nonexistent"), threading.Event(), []
    waiting = [threading.Thread(target=lambda: done.append(desk.in_turn(go.wait))) for _ in range(service.WAITING + 1)]
    for one in waiting:
        one.start()
    while desk.inside <= service.WAITING:
        pass
    with pytest.raises(service.Busy):
        desk.in_turn(go.wait)
    go.set()
    for one in waiting:
        one.join(5)
    assert len(done) == service.WAITING + 1 and desk.inside == 0


def test_the_models_go_when_nobody_asks():
    now = [0.0]
    desk = service.Desk("/nonexistent", clock=lambda: now[0])
    now[0] = service.IDLE + 1
    assert not desk.idle()
    desk.tools = object()
    assert desk.idle()
    with desk.request():
        assert not desk.idle()
    assert not desk.idle()
    now[0] *= 3
    assert desk.idle()
    desk.in_turn(lambda: None)
    assert not desk.idle()


def test_only_the_tailnet_may_ask():
    assert service.allowed("100.64.0.5") and service.allowed("127.0.0.1") and service.allowed("::ffff:100.64.0.5")
    assert not service.allowed("192.0.2.7") and not service.allowed("198.51.100.4") and not service.allowed("nonsense")
