"""How he said a word, between the questions of a lesson (hub/parts/accent/accent.py, hub/parts/practice/accent_lesson.py). No service runs here: what it
would find is made up, and a lesson goes on whether it answers or not."""

import json
import random
import threading
import time
from unittest import mock

import httpx
from fastapi.testclient import TestClient

from hub import answers, db, devices, duty, server, settings
from hub.parts.practice import accent_lesson, coach, practice, practice_tones
from hub.parts.accent import accent
from hub.parts.practice import pitch
from hub.parts.practice import store as practicestore
from tests.test_practice import HEADERS, NOW, TOKEN, Base

FLAT = [{"moras": [["と", 0], ["も", 1], ["だ", 1], ["ち", 1]], "drop": False}]
WAV = b"RIFF" + bytes(60)


def found(kind=None, sure=0.99, **more):
    """What the service says of a clip of 友達, right or with one thing off."""
    phrase = {"accent": 0, "said": 0, "sure": sure, "verdict": "right", "his": [[[0.5, -2.0]], [[0.5, 2.0]], [[0.2, 2.0], [0.8, -2.0]], [[0.5, -4.0]]],
              "held": [0.1, 0.1, 0.1, 0.1]}
    problem = {"kind": kind, "phrase": 0, "mora": 1, "accent": 0, "said": 2, "sure": sure, **more}
    return {"verdict": "off" if kind else "right", "why": "", "phrases": [phrase], "problems": [problem] if kind else []}


class Lesson(Base):
    def setUp(self):
        super().setUp()
        for clear in (accent._clips, accent._lines, accent._models, accent._queue):
            clear.clear()
        accent._work.update(thread=None, away=0.0)
        for patch in (mock.patch.object(accent, "base", return_value="http://127.0.0.1:9"), mock.patch.object(accent, "correct", return_value="m1"),
                      mock.patch.object(pitch, "once", return_value=FLAT)):
            patch.start()
            self.addCleanup(patch.stop)

    def job(self, word="友達", reading="ともだち", **more):
        return {"line": word, "reading": reading, "word": word, "meaning": "friend", "colour": "yellow", "session": practice._open()[0], "own": "", "again": None, **more}

    def hears(self, result, at=NOW + 2, **more):
        practice.heard_him(self.job(**more), FLAT, result, now=at, rng=self.rng)

    def asked(self, at=NOW):
        """A question that is not about 友達, with one after it that is not either."""
        self.open("天気")
        session, state = practice._open()
        while "友達" in (state["plan"]["item"]["target"], state["plan"]["item"]["line"]):
            practice._plan(state, at, self.rng)
        practicestore.coach_save(session, state["persona"], state)

    def toned(self):
        self.asked()
        self.hears(found("fall"))
        return self.take("weather")


class Between(Lesson):
    def test_a_clear_mistake_is_taught_at_the_next_gap_and_the_question_that_was_ready_comes_after(self):
        self.asked()
        ready = self.state["plan"]["item"]["line"]
        before = self.state["question"]
        self.hears(found("fall"))
        self.assertEqual(self.state["question"], before)
        out = self.take("weather")
        self.assertEqual(out["verdict"], answers.RIGHT)
        tone = out["coach"]["tone"]
        self.assertEqual((out["coach"]["line"], out["coach"]["kind"], tone["kind"]), ("友達", answers.SAY_AFTER, "fall"))
        self.assertEqual(out["say"][-2], "友達。")
        self.assertIn("も", out["say"][1])
        again = self.take("友達", at=NOW + 9)
        self.assertEqual(again["coach"]["line"], ready)
        self.assertIsNone(again["coach"]["tone"])

    def test_the_lines_hold_one_thing_that_was_off_and_one_way_to_put_it_right(self):
        out = self.toned()
        told = out["say"][1]
        self.assertTrue(any(told.startswith(line.format(line="ともだち", was="も", mora="", next="")[:12]) for line in practice_tones.OFF["fall"]))
        self.assertEqual(len(out["say"]), 5)
        self.assertNotIn("!", " ".join(out["say"]))

    def test_a_try_marks_no_card_and_counts_as_no_question(self):
        self.toned()
        before = json.dumps([coach.words(), self.state["right"], self.state["missed"], self.state["count"]])
        self.take("友達", at=NOW + 9)
        self.assertEqual(json.dumps([coach.words(), self.state["right"], self.state["missed"], self.state["count"]]), before)

    def test_he_may_pass_or_say_nothing_and_the_lesson_goes_on(self):
        for passes in (lambda: self.take("I don't know", at=NOW + 9), lambda: practice.silence(self.state["item"]["id"], NOW + 20, self.rng),
                       lambda: practice.silence(self.state["item"]["id"], NOW + 20, self.rng, spoke=True)):
            self.toned()
            out = passes()
            self.assertNotEqual(out["coach"]["line"], "友達")
            self.assertEqual(out["coach"]["status"], practice.ASKING)
            practice.stop(NOW + 30, self.rng)

    def test_a_question_about_it_goes_to_the_main_brain_and_the_try_stays_open(self):
        self.toned()
        self.assertIsNone(self.take("what does pitch mean in Japanese", at=NOW + 9))
        self.assertEqual(self.state["item"]["line"], "友達")

    def test_the_second_try_is_told_at_the_gap_after_it(self):
        for result, came in ((found(), "better"), (found("fall"), "same")):
            self.toned()
            said = self.state["item"]["tone"]["said"]
            self.take("友達", at=NOW + 9)
            problem = {"kind": "fall", "phrase": 0, "mora": 1, "accent": 0, "said": 2, "sure": 0.99}
            self.hears(result, at=NOW + 10, again=said, problem=problem)
            item = self.state["item"]
            out = self.take(item["accept"][0], at=NOW + 12)
            self.assertIn(out["say"][-2], [line.format(line="ともだち") for line in practice_tones.LINES[came]])
            self.assertEqual(out["coach"]["tone"]["result"], came)
            self.assertEqual(len(out["coach"]["tone"]["before"]), 1)
            practice.stop(NOW + 30, self.rng)
            db._conn.execute("DELETE FROM japanese_said")

    def test_a_second_try_that_cannot_be_told_is_not_spoken_of(self):
        self.toned()
        self.hears({"verdict": "none", "why": "noise", "phrases": [], "problems": []}, at=NOW + 10, again=1, problem={"kind": "fall"})
        self.assertNotIn("tone_say", self.state)

    def test_the_question_that_was_ready_survives_a_question_of_his(self):
        self.toned()
        ready = self.state["plan"]["item"]["line"]
        self.assertIsNone(self.take("what does pitch mean in Japanese", at=NOW + 9))
        back = practice.resume(now=NOW + 12, rng=self.rng)
        self.assertEqual(back["coach"]["line"], "友達")
        self.assertEqual(self.take("友達", at=NOW + 20)["coach"]["line"], ready)

    def test_what_was_not_said_because_of_an_order_is_said_when_practice_goes_on(self):
        self.asked()
        self.hears(found("fall"))
        session, state = practice._open()
        out = practice._taken(session, state["item"]["id"], "weather, and turn off the lights", "voice", None, answers.RIGHT, "", NOW + 3, self.rng, passed=True)
        self.assertEqual(out["say"], [])
        told = self.state["item"]["tone"]["say"]
        self.assertEqual(practice.resume(now=NOW + 6, rng=self.rng)["say"][1:], told)
        self.assertNotEqual(practice.resume(now=NOW + 12, rng=self.rng)["say"][1:], told)

    def test_the_result_waits_while_the_next_question_is_about_the_same_word(self):
        self.asked()
        self.hears(found("fall", sure=0.85))
        self.hears(found(), at=NOW + 3)
        session, state = practice._open()
        plan = json.loads(json.dumps(state["plan"]))
        state["plan"]["item"].update(target="友達", line="友達", kind=answers.SAY, accept=["ともだち", "友達"])
        practicestore.coach_save(session, state["persona"], state)
        out = self.take("weather", at=NOW + 5)
        self.assertNotIn("ともだち", " ".join(out["say"]))
        self.assertIsNone(out["coach"]["tone"])
        session, state = practice._open()
        state["plan"] = plan
        practicestore.coach_save(session, state["persona"], state)
        out = self.take("友達", at=NOW + 9)
        self.assertIn("ともだち", out["say"][-2])
        self.assertEqual(out["coach"]["tone"]["result"], "better")

    def test_a_correction_that_waits_goes_when_he_says_the_word_right(self):
        self.asked()
        self.hears(found("fall"))
        self.hears(found(), at=NOW + 4)
        self.assertIsNone(self.state["tone_next"])

    def test_what_is_said_at_a_gap_is_kept_with_the_line(self):
        self.asked()
        self.hears(found("fall", sure=0.85))
        self.hears(found(), at=NOW + 3)
        out = self.take("weather", at=NOW + 5)
        self.assertIn("ともだち", out["reply"])
        self.assertEqual([row["text"] for row in practicestore.coach_lines(practice._open()[0], 9) if row["role"] == "assistant"][-1], out["reply"])


    def test_the_meaning_beside_a_line_is_that_of_the_whole_line(self):
        item = {"kind": answers.SAY, "line": "明日は雨です", "reading": "あしたはあめです", "meaning": "it will rain tomorrow", "target": "雨",
                "words": [{"word": "雨", "reading": "あめ", "meaning": "rain"}]}
        self.assertEqual(practice._job(1, item, ["明日は雨です"], answers.RIGHT)["meaning"], "it will rain tomorrow")
        self.assertEqual(practice._job(1, item, ["雨でした"], answers.RIGHT)["meaning"], "")

    def test_every_clip_that_is_kept_is_told_to_the_screens(self):
        self.asked()
        with mock.patch.object(practice.events, "publish") as sent:
            self.hears(found())
            self.hears({"verdict": "none", "why": "noise", "phrases": [], "problems": []})
        self.assertEqual([call.args[0]["kind"] for call in sent.call_args_list], [practice.KIND])


class Pace(Lesson):
    def test_one_unsure_mistake_is_kept_but_not_spoken_of_until_it_comes_again(self):
        self.asked()
        self.hears(found("fall", sure=0.85))
        self.assertIsNone(self.state.get("tone_next"))
        self.assertEqual(accent.standing()["友達"]["off"], 1)
        self.hears(found("fall", sure=0.85), at=NOW + 3)
        self.assertIsNotNone(self.state["tone_next"])

    def test_a_second_one_waits_for_questions_and_time_to_pass(self):
        self.toned()
        self.take("友達", at=NOW + 9)
        self.hears(found("fall"), at=NOW + 12)
        self.assertIsNone(self.state.get("tone_next"))
        session, state = practice._open()
        state["count"] += accent_lesson.GAP_QUESTIONS
        practicestore.coach_save(session, state["persona"], state)
        self.hears(found("fall"), at=NOW + 20)
        self.assertIsNone(self.state.get("tone_next"))
        self.hears(found("fall"), at=NOW + 5 + accent_lesson.GAP_S)
        self.assertIsNotNone(self.state["tone_next"])

    def test_old_news_is_let_go(self):
        self.asked()
        self.hears(found("fall"))
        out = self.take("weather", at=NOW + 10 + accent_lesson.FRESH_S)
        self.assertIsNone(out["coach"]["tone"])

    def test_it_never_comes_right_before_a_question_about_the_same_word(self):
        self.asked()
        session, state = practice._open()
        state["plan"]["item"]["target"] = "友達"
        practicestore.coach_save(session, state["persona"], state)
        self.hears(found("fall"))
        self.assertIsNone(self.take("weather")["coach"]["tone"])

    def test_a_word_that_is_right_after_it_was_off_is_told_and_one_that_always_was_mostly_not(self):
        self.asked()
        self.hears(found())
        self.assertNotIn("tone_say", self.state)
        self.hears(found("fall", sure=0.85))
        self.hears(found())
        self.assertTrue(self.state["tone_say"])
        self.assertEqual(self.state["tone_result"]["result"], "better")

    def test_what_is_off_in_a_line_of_his_own_counts_only_in_the_word_it_was_about(self):
        contour = [{"moras": [["い", 0], ["い", 1]], "drop": False}, *FLAT]
        result = found("fall")
        self.assertIsNone(accent_lesson.problem(result, "ともだち", contour))
        result["problems"][0]["phrase"] = 1
        self.assertEqual(accent_lesson.problem(result, "ともだち", contour)["kind"], "fall")

    def test_a_word_that_went_wrong_comes_back_to_be_said(self):
        self.open("友達", answers.SAY)
        self.take("友達")
        practicestore.japanese_said_add({"word": "友達", "line": "友達", "reading": "ともだち", "at": NOW, "right": 0, "problem": "fall"})
        self.assertEqual(accent.returning(NOW + 10), [])
        self.assertEqual(accent.returning(NOW + 400), ["友達"])
        _, state = practice._open()
        state["used"] = []
        with mock.patch.object(practice, "TONE_CHANCE", 1.0), mock.patch.object(coach, "working", return_value=["友達"]):
            item = practice.choose(state, NOW + 400, random.Random(1))
        self.assertIn(item["kind"], (answers.SAY, answers.SAY_AFTER))
        self.assertEqual(item["line"], "友達")
        state["resaid"] = ["友達"]
        with mock.patch.object(practice, "TONE_CHANCE", 1.0), mock.patch.object(coach, "working", return_value=["友達"]):
            self.assertFalse(practice.choose(state, NOW + 400, random.Random(1)).get("resaid"))
        practicestore.japanese_said_add({"word": "友達", "line": "友達", "reading": "ともだち", "at": NOW + 500, "right": 1, "problem": ""})
        self.assertEqual(accent.returning(NOW + 10_000), [])


class Queue(Lesson):
    def test_a_clip_keeps_its_age_while_it_waits_in_the_queue(self):
        with mock.patch.object(accent, "_run"), mock.patch.object(time, "monotonic") as clock:
            clock.return_value = 100.0
            accent.clip("友達", WAV)
            clock.return_value = 140.0
            accent.said("友達", self.job())
            self.assertEqual([job["at"] for job in accent._queue], [100.0])
            clock.return_value = 146.0
            accent.sweep()
            self.assertFalse(accent._queue)

    def test_the_lesson_does_not_wait_for_a_service_that_hangs(self):
        hangs = threading.Event()
        self.addCleanup(hangs.set)
        self.open("友達", answers.SAY_AFTER)
        with mock.patch.object(accent, "judge", side_effect=lambda *_: hangs.wait(10) and None) as judge:
            accent.clip("友達", WAV)
            begun = time.monotonic()
            out = self.take("友達")
            self.assertLess(time.monotonic() - begun, 2)
            self.assertEqual(out["verdict"], answers.RIGHT)
            for _ in range(200):
                if judge.called:
                    break
                time.sleep(0.01)
            self.assertTrue(judge.called)
            self.assertEqual(self.take("no idea", at=NOW + 20) is not None, True)
            hangs.set()

    def settled(self):
        thread = accent._work["thread"]
        if thread:
            thread.join(5)
            self.assertFalse(thread.is_alive())

    def test_a_service_that_is_away_costs_nothing_and_is_left_alone_for_a_while(self):
        with mock.patch.object(httpx, "post", side_effect=httpx.ConnectError("gone")) as post:
            for _ in range(3):
                accent.clip("友達", WAV)
                accent.said("友達", self.job(session=1))
                self.settled()
        self.assertEqual(post.call_count, 1)
        self.assertFalse(accent._clips or accent._queue)

    def test_a_busy_or_broken_answer_is_no_verdict(self):
        for response in (httpx.Response(503), httpx.Response(200, json=["nonsense"]), httpx.Response(400)):
            with mock.patch.object(httpx, "post", return_value=response):
                response.request = httpx.Request("POST", "http://example.com")
                self.assertIsNone(accent.judge(WAV, "友達", FLAT))

    def test_the_clip_and_its_line_meet_in_either_order_and_the_clip_is_gone_after(self):
        seen = []
        with mock.patch.object(accent, "judge", side_effect=lambda audio, line, contour: seen.append((audio, line))):
            accent.clip("友達", WAV)
            accent.said("友達", self.job(session=1))
            self.settled()
            accent.said("友達。", self.job(session=1))
            accent.clip(" 友達", WAV)
            self.settled()
        self.assertEqual(seen, [(WAV, "友達")] * 2)
        self.assertFalse(accent._clips or accent._lines or accent._queue)

    def test_clips_nobody_asks_for_are_few_and_forgotten(self):
        for number in range(20):
            accent.clip(f"line {number}", WAV)
        self.assertLessEqual(len(accent._clips), accent.CLIPS)
        with mock.patch.object(accent.time, "monotonic", return_value=time.monotonic() + accent.CLIP_S + 1):
            accent.sweep()
        self.assertFalse(accent._clips)

    def test_only_so_many_may_wait_and_the_oldest_go_first(self):
        accent._work["thread"] = threading.current_thread()
        for number in range(10):
            accent.clip(str(number), WAV)
            accent.said(str(number), self.job(session=1, word=str(number)))
        self.assertEqual([job["word"] for job in accent._queue], ["6", "7", "8", "9"])

    def test_nothing_of_the_sound_is_kept(self):
        self.asked()
        self.hears(found("fall"))
        kept = practicestore.japanese_said("友達", detail=True)
        self.assertEqual(len(kept), 1)
        self.assertNotIn("audio", json.dumps(kept))
        self.assertEqual(accent.history("友達")["said"][0]["problem"], "fall")

    def test_it_can_be_turned_off(self):
        settings.set_setting("japanese.accent", "off")
        accent.clip("友達", WAV)
        self.assertFalse(accent._clips)

    def test_only_japanese_that_was_expected_is_looked_at(self):
        item = self.open("友達", answers.MEAN)
        self.assertIsNone(practice._job(1, item, ["friend"], answers.RIGHT))
        self.assertEqual(practice._job(1, item, ["ともだち"], answers.ECHO)["line"], "友達")
        item = self.open("友達", answers.SAY)
        self.assertIsNone(practice._job(1, item, ["天気"], "wrong"))
        own = practice._job(1, item, ["友達が好き"], answers.RIGHT)
        self.assertEqual((own["line"], own["own"]), ("友達が好き", "ともだち"))


class Drawing(Lesson):
    def test_his_voice_is_laid_on_the_steps_without_being_stretched(self):
        his = [[[0.5, -1.0]], [[0.5, 4.0]], [[0.5, 4.0]], [[0.5, 4.0]]]
        drawn = accent_lesson.drawing(FLAT, {"phrases": [{"his": his, "held": []}]})
        self.assertEqual([points[0][1] for points in drawn["phrases"][0]["his"]], [0.0, 1.0, 1.0, 1.0])
        self.assertEqual(drawn["phrases"][0]["off"], [])

    def test_the_morae_that_went_wrong_are_marked(self):
        three = [{"moras": [["た", 0], ["べ", 1], ["も", 1], ["の", 0]], "drop": False}]
        marked = {kind: accent_lesson.drawing(contour, found(), {"kind": kind, "phrase": 0, "mora": 1, "said": fell})["phrases"][0]["off"]
                  for kind, contour, fell in (("fall", FLAT, 2), ("no fall", three, 0), ("early", three, 1), ("short", three, 0))}
        self.assertEqual(marked, {"fall": [2, 3], "no fall": [3], "early": [1, 2], "short": [1]})

    def test_every_line_can_be_filled_in(self):
        three = [{"moras": [["た", 0], ["べ", 1], ["も", 1], ["の", 0]], "drop": False}]
        for kind in practice_tones.OFF:
            base, _, of = kind.partition(" ") if kind.startswith("short") else (kind, "", "")
            wrong = {"kind": base, "of": of, "phrase": 0, "mora": 2, "said": {"early": 2, "late": 4}.get(base, 0) or (2 if base == "fall" else 0)}
            contour = FLAT if base == "fall" else three
            for _ in range(6):
                said = accent_lesson.says(wrong, contour, [], self.rng, source=True)[0]
                self.assertNotRegex(said, r"[{}!]|  | ,| \.|after \.")


class Routes(Lesson):
    def setUp(self):
        super().setUp()
        for target in (server, devices, duty):
            patch = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            patch.start()
            self.addCleanup(patch.stop)
        self.client = TestClient(server.app)

    def test_the_ears_hand_in_a_clip(self):
        out = self.client.post("/v1/coach/voice", content=WAV, headers={**HEADERS, "X-Text": "%E5%8F%8B%E9%81%94"})
        self.assertEqual(out.json(), {"ok": True})
        self.assertEqual(list(accent._clips), ["友達"])
        self.assertEqual(self.client.post("/v1/coach/voice", content=b"nonsense", headers=HEADERS).status_code, 400)
        self.assertEqual(self.client.post("/v1/coach/voice", content=WAV).status_code, 403)

    def test_the_line_said_right_is_set_into_what_the_phone_hears(self):
        out = self.toned()
        accent._models["m1"] = server.tts._wav_of(b"\1\0" * 100)
        key = out["coach"]["tone"]["model"]
        self.assertEqual(self.client.get(f"/v1/coach/model/{key}", headers=HEADERS).content[:4], b"RIFF")
        self.assertEqual(self.client.get("/v1/coach/model/none", headers=HEADERS).status_code, 404)
        spoken = []

        def speak(text, *_):
            spoken.append(str(text))
            return server.tts._wav_of(b"\2\0" * 50)

        with mock.patch.object(server.tts, "available", return_value=True), mock.patch.object(server.tts, "speak", side_effect=speak):
            sound = self.client.post("/v1/speech", json={"text": out["reply"]}, headers=HEADERS).content
        self.assertEqual(len(spoken), 2)
        self.assertNotIn("友達。", " ".join(spoken))
        self.assertIn(b"\1\0" * 100, sound)

    def test_the_words_carry_how_they_are_said(self):
        self.asked()
        self.hears(found("fall"))
        self.assertEqual(self.client.get("/v1/coach/words", headers=HEADERS).json()["said"]["友達"]["last"], "off")
        self.assertEqual(self.client.get("/v1/coach/said", params={"word": "友達"}, headers=HEADERS).json()["standing"]["off"], 1)


del Base
