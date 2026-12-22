"""What a screen gets to show practice as it went (#825): the language, a session's size and how each question went, the
colour a word had before, the words a session moved, his own take beside the line said right and each mora of both, the
practice settings, and a word from the chat put into practice. Every word and number here is invented."""

import io
import json
import time
import wave
from unittest import mock

import struct

import numpy as np
from fastapi.testclient import TestClient

from accent import judge as accent_judge
from accent import voice as accent_voice
from hub import answers, db, devices, duty, lang, server, settings
from hub.parts.practice import coach, green, language, practice, practice_lines, practice_settings, practice_words, wordtap
from hub.parts.accent import accent
from hub.parts.practice import store as practicestore
from tests.test_accent_lesson import FLAT, Lesson, found
from tests.test_practice import HEADERS, NOW, TOKEN, Base


def float_wav(samples, rate):
    """A mono 32-bit float WAV (format 3) built by hand, so the test needs no audio library."""
    data = samples.astype("<f4").tobytes()
    fmt = struct.pack("<HHIIHH", 3, 1, rate, rate * 4, 4, 32)
    body = b"WAVE" + b"fmt " + struct.pack("<I", len(fmt)) + fmt + b"fact" + struct.pack("<II", 4, len(samples)) + b"data" + struct.pack("<I", len(data)) + data
    return b"RIFF" + struct.pack("<I", len(body)) + body


def read_float_wav(sound):
    """The samples, rate and format code of a WAV, read chunk by chunk."""
    at, rate, kind, samples = 12, 0, 0, None
    while at + 8 <= len(sound):
        name, size = sound[at:at + 4], struct.unpack("<I", sound[at + 4:at + 8])[0]
        if name == b"fmt ":
            kind, _, rate = struct.unpack("<HHI", sound[at + 8:at + 16])
        elif name == b"data":
            samples = np.frombuffer(sound[at + 8:at + 8 + size], dtype="<f4")
        at += 8 + size + (size & 1)
    return samples, rate, kind


def wav(seconds=0.8, rate=16000):
    out = io.BytesIO()
    with wave.open(out, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes(b"\1\0" * int(seconds * rate))
    return out.getvalue()


def frames(sound):
    with wave.open(io.BytesIO(sound)) as file:
        return file.getnframes()


TIMES = [[0.0, 0.2], [0.2, 0.4], [0.4, 0.6], [0.6, 0.8]]


class Client(Base):
    def setUp(self):
        super().setUp()
        for target in (server, devices, duty):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        self.client = TestClient(server.app)

    def answer(self, at):
        """Answers the open question right, with what it accepts."""
        return self.take(self.state["item"]["accept"][0], at=at)


class Length(Client):
    def test_a_session_of_five_ends_after_the_fifth_with_its_usual_closing(self):
        settings.set_setting(practice_settings.LENGTH, "5")
        practice.start("diablo", NOW, self.rng)
        self.assertEqual(practice.view()["session"]["size"], 5)
        for number in range(4):
            out = self.answer(NOW + 10 * (number + 1))
            self.assertIsNotNone(out["coach"])
        self.assertEqual(len(practice.view()["session"]["results"]), 4)
        out = self.answer(NOW + 50)
        self.assertIsNone(out["coach"])
        self.assertTrue(any(start.split(" {")[0] in out["reply"] for start in practice_lines.END["diablo"]), out["reply"])
        self.assertIn("You ", out["reply"])
        self.assertIsNone(self.state)
        self.assertFalse(coach.coaching())
        self.assertEqual(out["was"]["right"], True)
        self.assertEqual(practicestore.coach_sessions(1)[0]["state"]["results"], ["right"] * 5)
        last = practice.view()["last"]
        self.assertEqual(last["at"], NOW + 50)
        self.assertEqual(last["seconds"], 50)
        self.assertEqual(len(db.messages_since(0)), 1)

    def test_an_open_ended_session_goes_on_and_has_no_size(self):
        practice.start("diablo", NOW, self.rng)
        for number in range(7):
            self.assertIsNotNone(self.answer(NOW + number + 1)["coach"])
        session = practice.view()["session"]
        self.assertIsNone(session["size"])
        self.assertEqual(session["results"], ["right"] * 7)


class Kinds(Client):
    def asked(self, ids, rounds=12, session_type=None):
        settings.set_setting(practice_settings.KINDS, ",".join(ids))
        practice.start("diablo", NOW, self.rng, session_type=session_type)
        kinds = []
        for number in range(rounds):
            kinds.append(self.state["item"]["kind"])
            self.answer(NOW + number + 1)
        return set(kinds)

    def test_only_saying_it_asks_every_word_he_has_the_other_way(self):
        for word in ("天気", "駅", "水", "猫", "犬", "本", "車", "山", "川"):
            for day in range(4):
                coach.mark(word, True, how=coach.HEARD, now=NOW - (day + 1) * 86400)
        self.assertEqual(self.asked(["say"]), {answers.SAY})

    def test_only_saying_it_never_asks_a_new_or_red_word_from_the_english(self):
        coach.mark("駅", False, how=coach.HEARD, now=NOW - 86400)
        settings.set_setting(practice_settings.KINDS, "say")
        practice.start("diablo", NOW, self.rng)
        self.assertEqual(self.state["session_type"], coach.SPEAKING)
        shown = set()
        for number in range(12):
            item = self.state["item"]
            self.assertIn(item["kind"], (answers.SAY, answers.SAY_AFTER))
            if item["target"] not in shown:
                # The first time a word comes up he hears it; only a return of it asks him to say it himself.
                self.assertEqual(item["kind"], answers.SAY_AFTER, item["target"])
            shown.add(item["target"])
            self.answer(NOW + number + 1)

    def test_a_new_word_is_swapped_for_one_he_has_when_only_saying_it_is_picked(self):
        coach.mark("天気", True, how=coach.HEARD, now=NOW - 3 * 86400)
        coach.mark("天気", True, how=coach.HEARD, now=NOW - 86400)
        held = coach.cards()
        self.assertIn(held[coach.HEARD]["天気"]["colour"], (green.GREEN, green.YELLOW))
        state = {"kinds": [answers.SAY], "used": []}
        new = practice._item(practice_words.BY_LINE["駅"], answers.MEAN, "駅", new=True, colour=green.NEW)
        got = practice._fit(new, state, held, self.rng)
        self.assertEqual((got["kind"], got["target"]), (answers.SAY, "天気"))

    def test_only_what_it_means_holds_even_where_a_speaking_session_would_ask_to_say_it(self):
        for word in ("天気", "駅", "水", "猫", "犬", "本", "車", "山", "川"):
            for day in range(4):
                coach.mark(word, True, how=coach.HEARD, now=NOW - (day + 1) * 86400)
        self.assertEqual(self.asked(["mean"], session_type=coach.SPEAKING), {answers.MEAN})

    def test_only_replies(self):
        self.assertEqual(self.asked(["reply"], rounds=6), {answers.REPLY})

    def test_say_it_after_me_and_what_it_means(self):
        self.assertLessEqual(self.asked(["repeat", "mean"]), {answers.MEAN, answers.SAY_AFTER})

    def test_every_kind_is_the_default(self):
        self.assertIsNone(practice_settings.kinds())
        self.assertEqual(practice_settings.kind_ids(), ["mean", "repeat", "say", "reply"])


class Results(Client):
    def open_new(self, line):
        """A session whose open question is this line, coloured as choose() colours it."""
        practice.start("diablo", NOW, self.rng)
        session, state = practice._open()
        item = practice._item(practice_words.BY_LINE[line], answers.MEAN, line, colour=coach.colour_of(line))
        practice._ask(state, item, practice._question(item, state, self.rng), NOW, self.rng)
        practicestore.coach_save(session, state["persona"], state)

    def test_each_question_leaves_how_it_went_and_the_colour_its_word_had(self):
        self.open_new("天気")
        self.take("weather")
        session = practice.view()["session"]
        self.assertEqual(session["results"], ["right"])
        self.assertEqual(session["was"]["before"], green.NEW)
        self.assertNotEqual(session["was"]["colour"], green.NEW)
        self.take("tell me", at=NOW + 10)
        self.assertEqual(practice.view()["session"]["results"], ["right", "missed"])

    def test_the_last_session_names_the_words_it_moved(self):
        self.open("天気")
        self.take("weather")
        practice.stop(NOW + 30, self.rng)
        last = practice.view()["last"]
        moved = {one["word"]: one for one in last["moved"]}
        self.assertEqual((moved["天気"]["from"], moved["天気"]["reading"], moved["天気"]["meaning"]), (green.NEW, "てんき", "weather"))
        self.assertNotEqual(moved["天気"]["to"], green.NEW)
        self.assertEqual((last["at"], last["seconds"]), (NOW + 30, 30))

    def test_an_old_session_without_them_still_reads(self):
        session = practicestore.coach_open("diablo", {"right": 2, "missed": 1}, NOW)
        practicestore.coach_save(session, "diablo", {"right": 2, "missed": 1}, ended=NOW + 90)
        last = practice.view()["last"]
        self.assertEqual((last["at"], last["seconds"], last["moved"]), (NOW + 90, 90, []))


class Language(Client):
    def test_the_view_names_the_language_and_its_pitch_standard(self):
        expected = {"code": "ja", "name": "Japanese", "pitch_standard": "Tokyo", "reading_aid": "furigana"}
        self.assertEqual(practice.view()["language"], expected)
        practice.start("diablo", NOW, self.rng)
        self.assertEqual(self.client.get("/v1/coach", headers=HEADERS).json()["language"], expected)

    def test_a_language_without_a_pitch_accent_has_none(self):
        spanish = lang.Profile(code="es", name="Spanish", stt_code="es", chars="a-z")
        with mock.patch.object(language, "active", return_value=spanish):
            self.assertEqual(practice.view()["language"], {"code": "es", "name": "Spanish", "pitch_standard": None, "reading_aid": ""})


class Settings(Client):
    def test_the_settings_read_and_change_in_one_place(self):
        got = self.client.get("/v1/coach/settings", headers=HEADERS).json()
        self.assertEqual(got["language"], {"value": "ja", "options": [{"code": "ja", "name": "Japanese"}]})
        self.assertEqual((got["level"]["value"], got["level"]["max"], len(got["level"]["samples"])), (0, 5, 6))
        self.assertEqual(got["length"], {"value": 0, "options": [5, 10, 15, 20, 0]})
        self.assertEqual([one["id"] for one in got["kinds"]["options"]], ["mean", "repeat", "say", "reply"])
        self.assertIn("Japanese", got["kinds"]["options"][2]["name"])
        self.assertEqual((got["coach"], got["mix"]), (False, True))
        out = self.client.put("/v1/coach/settings", headers=HEADERS, json={"level": 2, "length": 10, "kinds": ["say", "mean"], "mix": False})
        self.assertEqual(out.status_code, 200, out.text)
        self.assertEqual((settings.get("practice.length"), settings.get("practice.kinds"), settings.get("japanese.mix")), ("10", "say,mean", "off"))
        self.assertTrue(settings.get("japanese.level").startswith("2.00@"))
        got = out.json()
        self.assertEqual((got["level"]["value"], got["length"]["value"], got["kinds"]["value"], got["mix"]), (2, 10, ["say", "mean"], False))
        self.assertIsNone(practice.view()["session"])

    def test_the_coach_starts_and_ends_a_session(self):
        self.assertTrue(self.client.put("/v1/coach/settings", headers=HEADERS, json={"coach": True}).json()["coach"])
        self.assertEqual(practice.view()["session"]["status"], practice.ASKING)
        self.assertFalse(self.client.put("/v1/coach/settings", headers=HEADERS, json={"coach": False}).json()["coach"])
        self.assertIsNone(practice.view()["session"])

    def test_saving_the_form_with_the_coach_as_it_was_leaves_the_session_alone(self):
        with mock.patch.object(practice, "start") as start, mock.patch.object(practice, "stop") as stop:
            self.client.put("/v1/coach/settings", headers=HEADERS, json={"coach": True})
            self.assertEqual(start.call_count, 1)
            for body in ({"length": 10, "coach": True}, {"coach": True}, {"kinds": ["mean"], "coach": True}):
                self.assertEqual(self.client.put("/v1/coach/settings", headers=HEADERS, json=body).status_code, 200)
            self.assertEqual((start.call_count, stop.call_count), (1, 0))
            self.client.put("/v1/coach/settings", headers=HEADERS, json={"coach": False})
            self.client.put("/v1/coach/settings", headers=HEADERS, json={"length": 5, "coach": False})
            self.assertEqual((start.call_count, stop.call_count), (1, 1))

    def test_what_cannot_be_is_refused_and_nothing_changes(self):
        for body in ({"language": "xx"}, {"level": 9}, {"length": 7}, {"kinds": []}, {"kinds": ["sing"]}, {"length": 5, "kinds": ["sing"]}):
            self.assertEqual(self.client.put("/v1/coach/settings", headers=HEADERS, json=body).status_code, 400, body)
        self.assertEqual(settings.get("practice.length"), "0")
        self.assertEqual(self.client.get("/v1/coach/settings", headers=HEADERS).status_code, 200)


class WordCard(Client):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(wordtap, "contour", return_value=None)
        patch.start()
        self.addCleanup(patch.stop)

    def card(self, surface, lemma=""):
        return self.client.post("/v1/japanese/word", headers=HEADERS, json={"surface": surface, "reading": "", "lemma": lemma}).json()

    def test_the_card_says_how_the_word_stands_in_practice(self):
        coach.mark("天気", True, "てんき", "weather", now=NOW)
        self.assertEqual(self.card("天気")["practice"], {"colour": coach.colour_of("天気"), "days": 1, "need": green.days_needed()})
        self.assertEqual(self.card("駅")["practice"], {"colour": green.NEW, "days": 0, "need": green.days_needed()})
        self.assertIsNone(self.card("鍵盤")["practice"])

    def test_a_word_from_the_chat_goes_into_practice_as_new(self):
        out = self.client.post("/v1/coach/words/add", headers=HEADERS, json={"word": "鍵盤", "reading": "けんばん", "meaning": "keyboard, keys"})
        self.assertEqual(out.json(), {"ok": True, "colour": "new"})
        self.assertEqual(self.card("鍵盤")["practice"]["colour"], green.NEW)
        line = next(item for item in coach.bank() if item["line"] == "鍵盤")
        self.assertEqual((line["accept"], line["level"]), (["keyboard", "keys"], 0))
        self.assertIn("鍵盤", [item["line"] for item in coach.new_items(limit=len(practice_words.BANK) + 5)])
        again = self.client.post("/v1/coach/words/add", headers=HEADERS, json={"word": "鍵盤", "reading": "けんばん", "meaning": "keyboard"})
        self.assertEqual(again.json(), {"ok": True, "colour": "new"})
        self.assertEqual(sum(item["line"] == "鍵盤" for item in coach.bank()), 1)

    def test_a_word_without_its_reading_is_read_in_kana(self):
        for body, reading in (({"word": "鍵盤", "meaning": "keyboard"}, "けんばん"), ({"word": "電卓", "reading": "デンタク", "meaning": "calculator"}, "でんたく"),
                              ({"word": "時計", "reading": "時計", "meaning": "clock"}, "とけい")):
            self.assertEqual(self.client.post("/v1/coach/words/add", headers=HEADERS, json=body).status_code, 200, body)
            line = next(item for item in coach.bank() if item["line"] == body["word"])
            self.assertEqual((line["reading"], line["words"][0]["reading"]), (reading, reading))

    def test_a_reading_that_is_not_kana_is_refused(self):
        for reading in ("kenban", "けんban", "ken ban"):
            out = self.client.post("/v1/coach/words/add", headers=HEADERS, json={"word": "鍵盤", "reading": reading, "meaning": "keyboard"})
            self.assertEqual(out.status_code, 400, reading)
        self.assertNotIn("鍵盤", [item["line"] for item in coach.bank()])

    def test_a_word_not_in_the_language_or_without_a_meaning_is_refused(self):
        for body in ({"word": "keyboard", "meaning": "keyboard"}, {"word": "鍵盤", "meaning": ""}, {"word": ""}):
            self.assertEqual(self.client.post("/v1/coach/words/add", headers=HEADERS, json=body).status_code, 400, body)


class Takes(Lesson):
    def setUp(self):
        super().setUp()
        accent._takes.clear()
        accent._ended.clear()
        accent._model_times.clear()
        for target in (server, devices, duty):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        self.client = TestClient(server.app)

    def looked_at(self, sound, result=None, word="友達", reading="ともだち", **judged):
        result = found("fall") if result is None else result
        with mock.patch.object(accent, "judge", return_value={**result, "times": TIMES}, **judged), mock.patch.object(practice.time, "time", return_value=NOW + 2):
            accent._look({**self.job(word, reading), "audio": sound, "at": time.monotonic()})

    def test_his_take_is_kept_in_memory_beside_the_tone_and_cut_by_mora(self):
        self.asked()
        sound = wav()
        self.looked_at(sound)
        out = self.take("weather")
        key = out["coach"]["tone"]["take"]
        self.assertTrue(key)
        self.assertEqual(practice.view()["session"]["tone"]["take"], key)
        self.assertEqual(practice.view()["session"]["item"]["tone"]["take"], key)
        got = self.client.get(f"/v1/coach/take/{key}", headers=HEADERS)
        self.assertEqual((got.status_code, got.headers["content-type"], got.content), (200, "audio/wav", sound))
        one = self.client.get(f"/v1/coach/take/{key}?mora=1", headers=HEADERS)
        self.assertEqual(frames(one.content), 3200)
        self.assertEqual(self.client.get(f"/v1/coach/take/{key}?mora=4", headers=HEADERS).status_code, 404)
        self.assertEqual(self.client.get("/v1/coach/take/gone", headers=HEADERS).status_code, 404)
        practice.stop(NOW + 60, self.rng)
        self.assertEqual(self.client.get(f"/v1/coach/take/{key}", headers=HEADERS).status_code, 404)
        self.assertFalse(accent._takes)

    def test_a_take_a_tone_shows_stays_however_many_clips_come_after_it(self):
        self.asked()
        sound = wav()
        self.looked_at(sound)
        key = practice._open()[1]["tone_next"]["take"]
        self.assertTrue(key)
        unsure = {**found(), "verdict": "none"}
        for result in (unsure, found(), unsure, found(), unsure, found(), unsure, found()):
            self.looked_at(wav(0.4), result, word="天気", reading="てんき")
        self.assertEqual(practice._open()[1]["tone_next"]["take"], key)
        self.assertEqual(accent.take(key), sound)
        self.assertLessEqual(len(accent._takes), 2)

    def test_a_clip_that_came_to_nothing_is_not_kept(self):
        self.asked()
        for result in ({**found(), "verdict": "none"}, found()):
            self.looked_at(wav(), result)
        self.assertFalse(accent._takes)

    def test_a_take_from_a_session_that_is_over_is_not_kept(self):
        self.asked()
        practice.stop(NOW + 1, self.rng, say=False)
        self.looked_at(wav())
        self.assertFalse(accent._takes)

    def test_a_clip_on_its_way_while_the_session_ends_is_not_kept(self):
        self.asked()
        session = practice._open()[0]

        def ended(*_):
            practice.stop(NOW + 1, self.rng, say=False)
            return {**found("fall"), "times": TIMES}

        self.looked_at(wav(), side_effect=ended)
        self.assertFalse(accent._takes)
        self.assertEqual(accent.keep_take({"audio": wav(), "times": TIMES}, session), "")

    def test_a_take_another_tone_took_the_place_of_is_forgotten(self):
        self.asked()
        self.looked_at(wav())
        first = practice._open()[1]["tone_next"]["take"]
        with practice._lock:
            session, state = practice._open()
            state["tone_next"] = None
            practicestore.coach_save(session, state["persona"], state)
        self.looked_at(wav())
        second = practice._open()[1]["tone_next"]["take"]
        self.assertNotEqual(first, second)
        self.assertEqual(list(accent._takes), [second])

    def test_the_line_said_right_plays_by_mora_when_the_service_gave_its_times(self):
        sound = wav(1.0, 24000)
        answer = mock.Mock(status_code=200, content=sound, headers={"x-times": json.dumps(TIMES)})
        with mock.patch.object(accent.httpx, "post", return_value=answer):
            key = Takes.real_correct("友達", FLAT)
        self.assertEqual(frames(self.client.get(f"/v1/coach/model/{key}?mora=0", headers=HEADERS).content), 4800)
        self.assertEqual(self.client.get(f"/v1/coach/model/{key}", headers=HEADERS).content, sound)
        self.assertEqual(self.client.get(f"/v1/coach/model/{key}?mora=7", headers=HEADERS).status_code, 404)
        untimed = mock.Mock(status_code=200, content=wav(0.5), headers={})
        with mock.patch.object(accent.httpx, "post", return_value=untimed):
            other = Takes.real_correct("友達です", FLAT)
        self.assertEqual(self.client.get(f"/v1/coach/model/{other}?mora=0", headers=HEADERS).status_code, 404)
        self.assertEqual(self.client.get(f"/v1/coach/model/{other}", headers=HEADERS).status_code, 200)


    def test_one_mora_whose_times_make_no_sense_leaves_the_others_playable(self):
        sound = wav(1.0, 24000)
        answer = mock.Mock(status_code=200, content=sound, headers={"x-times": json.dumps([[0.0, 0.2], [0.0, 0.0], [0.4, 0.6]])})
        with mock.patch.object(accent.httpx, "post", return_value=answer):
            key = Takes.real_correct("友達", FLAT)
        self.assertEqual(frames(self.client.get(f"/v1/coach/model/{key}?mora=0", headers=HEADERS).content), 4800)
        self.assertEqual(self.client.get(f"/v1/coach/model/{key}?mora=1", headers=HEADERS).status_code, 404)
        self.assertEqual(frames(self.client.get(f"/v1/coach/model/{key}?mora=2", headers=HEADERS).content), 4800)

    def test_a_float_take_is_cut_by_mora_too(self):
        sound = float_wav(np.linspace(-0.5, 0.5, 16000, dtype=np.float32), 16000)
        cut = accent.mora(sound, TIMES, 2)
        samples, rate, kind = read_float_wav(cut)
        self.assertEqual((rate, len(samples), kind), (16000, 3200, 3))
        whole, _, _ = read_float_wav(sound)
        self.assertTrue(np.array_equal(samples, whole[6400:9600]))
        self.assertEqual(frames(accent.mora(wav(), TIMES, 3)), 3200)
        self.assertIsNone(accent.mora(b"not a wav", TIMES, 0))


# Lesson stands in for correct(); these tests ask the real one, with the service made up.
Takes.real_correct = staticmethod(accent.correct)


def test_the_service_gives_every_mora_its_time():
    said = [("と", [("t", -0.01, 0.05), ("o", 0.05, 0.2)]), ("も", [("m", 0.2, 0.25), ("o", 0.25, 0.41)])]
    assert accent_judge.times(said) == [[0.0, 0.2], [0.2, 0.41]]


def test_the_times_move_with_the_room_trimmed_off():
    samples = np.zeros(16000, np.float32)
    samples[8000:12000] = 0.5
    room = accent_voice.ROOM_S
    moved = accent_voice.moved([[0.5, 0.6], [0.6, 0.75]], samples)
    assert moved == [[round(room, 3), round(room + 0.1, 3)], [round(room + 0.1, 3), round(room + 0.25, 3)]]
    assert len(accent_voice.trimmed(samples)) / 16000 >= moved[-1][1]
