"""Diablo and Milim: names as Whisper spells them, who answers a turn, and whose voice speaks it."""

import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from hub import personas
from voice import ears, ears_api, wake

GEMMA = "voice-milim"
ARCHIE = "voice-diablo"


class TestNames(unittest.TestCase):
    def test_milim_and_her_misheard_spellings_are_her(self):
        for said in ("Milim, lights off", "Melim lights off", "Mellim?", "milym", "Meelim, hi", "hey Milim"):
            self.assertEqual(personas.named(said), personas.MILIM, said)

    def test_diablo_is_diablo(self):
        for said in ("Diablo, open T3", "hey diablo", "Diabolo."):
            self.assertEqual(personas.named(said), personas.DIABLO, said)

    def test_danish_mellem_and_other_words_are_not_her(self):
        for said in ("mellem os", "Emily called", "milk please", "the lights"):
            self.assertIsNone(personas.named(said), said)

    def test_a_name_inside_the_line_is_said_but_does_not_open_it(self):
        self.assertIsNone(personas.named("tell Milim hello"))
        self.assertEqual(personas.said("tell Milim hello"), [personas.MILIM])

    def test_strip_name(self):
        self.assertEqual(personas.strip_name("Melim, turn the lights off"), "turn the lights off")
        self.assertEqual(personas.strip_name("turn the lights off"), "turn the lights off")


class TestRoute(unittest.TestCase):
    def setUp(self):
        personas.spoke(personas.DIABLO, at=0)

    def test_milim_called_answers(self):
        self.assertEqual(personas.route("open the diablo repo", addressed="milim"), personas.MILIM)

    def test_a_typed_everyday_line_goes_to_milim_even_from_a_client_that_says_diablo(self):
        self.assertEqual(personas.route("remind me to buy milk", addressed="diablo"), personas.MILIM)
        self.assertEqual(personas.route("have I eaten today", addressed="diablo"), personas.MILIM)

    def test_a_typed_everyday_line_goes_to_milim(self):
        self.assertEqual(personas.route("when would I wake up if I cook now and go to bed later"), personas.MILIM)

    def test_the_diablo_wake_word_keeps_an_everyday_spoken_question(self):
        line = "when would I wake up if I cook now and go to bed later"
        self.assertEqual(personas.route(line, addressed="diablo", spoken=True), personas.DIABLO)
        self.assertEqual(personas.route("remind me to buy milk", addressed="diablo", spoken=True), personas.DIABLO)
        personas.spoke(personas.MILIM, at=1000)
        self.assertEqual(personas.route("turn the lights off", addressed="diablo", spoken=True, now=1010),
                         personas.DIABLO)

    def test_the_milim_wake_word_keeps_a_spoken_code_question(self):
        self.assertEqual(personas.route("open a PR for the hub fix", addressed="milim", spoken=True), personas.MILIM)
        self.assertEqual(personas.route("check the CI on the hub", addressed="milim", spoken=True), personas.MILIM)

    def test_a_spoken_line_that_opens_with_a_name_goes_to_that_name(self):
        self.assertEqual(personas.route("Milim, open a PR", addressed="diablo", spoken=True), personas.MILIM)
        self.assertEqual(personas.route("Melim, what is on the fleet", addressed="diablo", spoken=True), personas.MILIM)
        self.assertEqual(personas.route("Diablo, turn the lights off", addressed="milim", spoken=True), personas.DIABLO)

    def test_a_spoken_follow_up_stays_with_whoever_just_answered(self):
        personas.spoke(personas.DIABLO, at=1000)
        self.assertEqual(personas.route("and if I cook later?", spoken=True, now=1010), personas.DIABLO)
        self.assertEqual(personas.route("Milim, and if I cook later?", spoken=True, now=1010), personas.MILIM)
        personas.spoke(personas.MILIM, at=2000)
        self.assertEqual(personas.route("check the CI on the hub", spoken=True, now=2010), personas.MILIM)

    def test_a_spoken_follow_up_long_after_the_last_answer_goes_by_kind(self):
        self.assertEqual(personas.route("turn the lights off", spoken=True), personas.MILIM)
        personas.spoke(personas.DIABLO, at=1000)
        self.assertEqual(personas.route("turn the lights off", spoken=True, now=1000 + personas.FOLLOW_S + 1),
                         personas.MILIM)

    def test_diablo_called_keeps_serious_and_plain_lines(self):
        self.assertEqual(personas.route("check the CI on the hub", addressed="diablo"), personas.DIABLO)
        personas.spoke(personas.MILIM, at=1000)
        self.assertEqual(personas.route("what do you think", addressed="diablo", now=1010), personas.DIABLO)

    def test_a_name_in_the_words_beats_the_wake_word(self):
        self.assertEqual(personas.route("Diablo, turn the lights off", addressed="milim"), personas.DIABLO)
        self.assertEqual(personas.route("Diablo, turn the lights off"), personas.DIABLO)

    def test_diablo_said_in_the_words_wins(self):
        self.assertEqual(personas.route("Diablo, turn the lights off", addressed="diablo"), personas.DIABLO)

    def test_a_follow_up_without_a_name_goes_by_kind_then_whoever_answered(self):
        personas.spoke(personas.MILIM, at=1000)
        self.assertEqual(personas.route("and check the CI on the hub", now=1010), personas.DIABLO)
        self.assertEqual(personas.route("and tomorrow?", now=1010), personas.MILIM)

    def test_a_name_that_opens_the_line_answers(self):
        self.assertEqual(personas.route("Milim, what is on the fleet"), personas.MILIM)

    def test_everyday_goes_to_milim(self):
        for line in ("remind me to call mum at five", "what should I have for dinner", "turn the lights off",
                     "good morning", "sluk lyset", "I'm so tired today"):
            self.assertEqual(personas.route(line), personas.MILIM, line)

    def test_serious_work_stays_with_diablo(self):
        for line in ("open a PR for the hub fix", "what is running on the build server", "start a T3 thread on the repo",
                     "remind me to review the pull request"):
            self.assertEqual(personas.route(line), personas.DIABLO, line)

    def test_a_line_with_nothing_to_go_by_stays_with_whoever_just_answered(self):
        personas.spoke(personas.MILIM, at=1000)
        self.assertEqual(personas.route("and tomorrow?", now=1060), personas.MILIM)
        self.assertEqual(personas.route("and tomorrow?", now=1000 + personas.FOLLOW_S + 1), personas.DIABLO)

    def test_current_voice_follows_the_last_reply_for_a_while(self):
        personas.spoke(personas.MILIM, at=1000)
        self.assertEqual(personas.current(now=1100), personas.MILIM)
        self.assertEqual(personas.current(now=1000 + personas.CURRENT_S + 1), personas.DIABLO)


class TestVoice(unittest.TestCase):
    def tearDown(self):
        personas.spoke(personas.DIABLO, at=0)

    def test_each_persona_has_its_voice_from_one_settings_source(self):
        settings = {"tts_voice_id": ARCHIE, "milim.voice_id": GEMMA}
        self.assertEqual(personas.voice(settings, "diablo"), ARCHIE)
        self.assertEqual(personas.voice(settings, "milim"), GEMMA)
        self.assertEqual(personas.voiced(settings, "milim")["tts_voice_id"], GEMMA)
        self.assertEqual(personas.voiced(settings, "diablo")["tts_voice_id"], ARCHIE)

    def test_milim_without_a_voice_speaks_in_his(self):
        self.assertEqual(personas.voice({"tts_voice_id": ARCHIE, "milim.voice_id": ""}, "milim"), ARCHIE)

    def test_the_hub_speaks_each_persona_in_its_voice(self):
        from hub import tts

        from tests import fakevoice

        voice = fakevoice.Voice()
        values = {"tts_provider": "cartesia", "tts_voice_id": ARCHIE, "milim.voice_id": GEMMA, "tts_api_key": "k"}
        with mock.patch.object(tts.settings, "get", side_effect=lambda key: values.get(key, "")), \
                mock.patch.object(tts.httpx, "stream", voice.stream), \
                mock.patch.object(tts.usage, "record_speech"), \
                mock.patch.object(tts.pronunciation, "spoken", side_effect=lambda text, lang: [(lang, text)]):
            tts.speak("Good evening.", persona="milim")
            tts.speak("Good evening.", persona="diablo")
            personas.spoke("milim")
            tts.speak("Good evening.")
        sent = [body["voice"] for body in voice.sent]
        self.assertEqual(sent, [GEMMA, ARCHIE, GEMMA])

    def test_the_desk_speaker_fetches_in_the_persona_voice(self):
        from voice import tts

        speaker = tts.Speaker({}, None, spawn=lambda path: None)
        asked = []
        speaker._fetch = lambda text, cfg: asked.append(cfg["tts_voice_id"]) or None
        cfg = {"tts_voice_id": ARCHIE, "milim.voice_id": GEMMA}
        speaker.fetch_face("Hello.", cfg)
        speaker.persona = "milim"
        speaker.fetch_face("Hello.", cfg)
        self.assertEqual(asked, [ARCHIE, GEMMA])


class TestEars(unittest.TestCase):
    def test_either_name_alone_is_a_bare_name(self):
        for said in ("Milim.", "Hey Mellim?", "Diablo.", "Milim, Milim."):
            self.assertTrue(ears.bare_name(said), said)
        self.assertFalse(ears.bare_name("Milim, lights off"))

    def test_the_name_alone_only_opens_the_ears(self):
        from voice import timeline

        heard = ears.Heard(np.full(1600, 0.5, dtype=np.float32), True, "Milim.")
        tl = timeline.Timeline("wake")
        tl.mark("fired")
        with mock.patch.object(ears, "record", return_value=heard), \
                mock.patch.object(ears, "talk_ok", return_value=(True, 1.0)), \
                mock.patch.object(ears, "sound_slack", return_value=0.0), \
                mock.patch.object(ears, "set_state"), mock.patch.object(ears, "chime"), \
                mock.patch.object(ears, "recordings"), mock.patch.object(ears, "surroundings") as around, \
                mock.patch.object(ears.speakers, "Hold"), \
                mock.patch.object(ears, "answer_or_background") as answer:
            around.Snapshot.return_value.get.return_value = ([], None)
            got = ears.turn(None, mock.Mock(get=lambda: {}), None, None, woke_at=10.0, tl=tl)
        self.assertIs(got, True)
        answer.assert_not_called()
        self.assertEqual(tl.info["outcome"], "name alone, listening")
        self.assertEqual(tl.info["persona"], "milim")
        ears.address("diablo")

    def test_thanks_milim_dismisses_like_thanks_diablo(self):
        self.assertTrue(ears.DISMISS.match("thanks, Milim"))
        self.assertTrue(ears.CANCEL.match("Melim, never mind"))

    def test_the_hub_is_told_who_he_addressed(self):
        bodies = []

        class Stream:
            headers = {"content-type": "application/json"}

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def raise_for_status(self):
                pass

            def read(self):
                pass

            def json(self):
                return {"reply": "ok", "persona": bodies[-1].get("persona")}

        def stream(method, url, headers, json, timeout, **more):
            bodies.append(json)
            return Stream()

        cfg = {"hub_url": "http://100.64.0.1:8765", "hub_token": "t"}
        with mock.patch.object(ears.httpx, "stream", side_effect=stream), \
                mock.patch.object(ears.commands, "recent_lines", return_value=[]):
            ears.address("milim")
            ears.CALLED["persona"] = "milim"
            ears.ask(cfg, "what is for dinner")
            ears.ask(cfg, "Diablo, open T3")
            ears.CALLED["persona"] = None
            ears.ask(cfg, "and the fleet")
        self.assertEqual([b.get("persona") for b in bodies], ["milim", "diablo", None])
        ears.address("diablo")


class TestVoiceAfterBackground(unittest.TestCase):
    def tearDown(self):
        ears.address("diablo")
        ears.SPEAKER["speaker"] = None

    def test_a_background_answer_leaves_the_voice_with_whoever_he_talks_to(self):
        from voice import timeline

        speaker = mock.Mock(persona="diablo")
        ears.SPEAKER["speaker"] = speaker
        ears.address("milim")
        old = timeline.Timeline("wake")
        old.note(persona="diablo")
        heard = []

        def say(mic, spk, words, cfg, detector, tap, tl=None, first=False):
            heard.append(spk.persona)
            return False

        group = mock.Mock()
        group.take_early.return_value = []
        group.take.return_value = ([{"tl": old, "early": [], "words": "Done.", "said": "x"}], None)
        group.take_covered.return_value = []
        group.jobs = []
        group.size.return_value = 0
        with mock.patch.object(ears, "PENDING", group), mock.patch.object(ears, "say_answer", side_effect=say), \
                mock.patch.object(ears, "thinking_changed"), mock.patch.object(ears.burst, "quiet_s", return_value=1):
            ears.say_ready(None, speaker, {}, None, None)
        self.assertEqual(heard, ["diablo"])
        self.assertEqual(speaker.persona, "milim")

    def test_a_name_opening_the_words_moves_the_turn(self):
        from voice import timeline

        tl = timeline.Timeline("follow-up")
        tl.note(persona="diablo")
        ears.PENDING.floor.turn(tl)
        with mock.patch.object(ears, "ask", side_effect=ValueError("down")):
            ears.answer_words({}, "Milim, what should I cook tonight", None, None, None, tl)
        self.assertEqual(tl.info["persona"], "milim")
        self.assertEqual(ears.ADDRESSED["persona"], "milim")

    def test_his_dictations_that_say_her_name_never_train_her(self):
        from voice import dictation

        index = {"clips": {"a.wav": {"text": "tell Melim to remind me"}, "b.wav": {"text": "plain words"}}}
        with mock.patch.object(dictation, "usable", return_value=True), \
                mock.patch.object(dictation, "held", return_value=False), \
                mock.patch.object(Path, "exists", return_value=True), \
                mock.patch.object(dictation.np, "load", return_value=np.zeros((20, 96), dtype=np.float16)):
            mine, _ = dictation.wake_streams(index, said=personas.SAID["milim"])
            his, _ = dictation.wake_streams(index)
        self.assertEqual((len(mine), len(his)), (1, 2))


class TestWords(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        for name, value in (("DATA", root), ("SAMPLES", root / "samples"), ("MODEL", root / "diablo.onnx"),
                            ("META", root / "diablo.json"), ("TALK_PRINT", root / "talk.npy")):
            patch = mock.patch.object(wake, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.root = root

    def test_milim_keeps_her_own_takes_and_model(self):
        milim = wake.WORDS["milim"]
        self.assertEqual(milim.samples, self.root / "milim" / "samples")
        self.assertEqual(milim.model, self.root / "milim" / "milim.onnx")
        self.assertEqual(wake.WORDS["diablo"].samples, self.root / "samples")
        self.assertEqual(wake.WORDS["diablo"].speaker_print, self.root / "speaker.npy")
        self.assertEqual(milim.speaker_print, self.root / "milim" / "speaker.npy")

    def test_trained_words_and_live_wakes_per_name(self):
        self.assertEqual(wake.trained_words(), [])
        for path in (wake.WORDS["milim"].model, wake.WORDS["milim"].meta_path):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("{}")
        self.assertEqual([w.name for w in wake.trained_words()], ["milim"])
        wake.keep_live(np.zeros(1600, dtype=np.float32), "pos", at=1000, word="milim")
        self.assertEqual(wake.live_counts(word="milim"), {"pos": 1, "neg": 0})
        self.assertEqual(wake.live_counts(), {"pos": 0, "neg": 0})

    def test_the_talk_print_is_only_written_by_diablo(self):
        prints = {"speaker": np.ones(4, dtype=np.float32), "talk": np.ones(4, dtype=np.float32)}
        wake._save_prints(prints, "milim")
        self.assertTrue((self.root / "milim" / "speaker.npy").exists())
        self.assertFalse(wake.TALK_PRINT.exists())
        wake._save_prints(prints, "diablo")
        self.assertTrue(wake.TALK_PRINT.exists())

    def test_the_setup_takes_a_name(self):
        started = []

        def start(fresh, retrain, quiet=False, word="diablo"):
            started.append(word)
            return mock.Mock(active=True, holds_mic=True)

        controller = ears_api.Controller(ears_api.Live(), start, lambda: True, lambda v: None, lambda: 0.0, lambda: 0.0)
        self.assertEqual(controller.train({"word": "milim"})[0], 200)
        controller.session.active = False
        self.assertEqual(controller.train({"word": "nobody"})[0], 400)
        self.assertEqual(started, ["milim"])
        status = controller.status()
        self.assertEqual(set(status["words"]), {"diablo", "milim"})


class FakeModel:
    """openWakeWord's Model, scoring each name from a script."""

    script = []

    def __init__(self, wakeword_models, inference_framework):
        self.names = [Path(p).stem for p in wakeword_models]

    def predict(self, chunk):
        return FakeModel.script.pop(0)

    def reset(self):
        pass


class TestDetector(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        for name, value in (("DATA", root), ("SAMPLES", root / "samples"), ("MODEL", root / "diablo.onnx"),
                            ("META", root / "diablo.json")):
            patch = mock.patch.object(wake, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        for word, threshold in (("diablo", 0.8), ("milim", 0.6)):
            w = wake.WORDS[word]
            w.model.parent.mkdir(parents=True, exist_ok=True)
            w.model.write_bytes(b"onnx")
            w.meta_path.write_text(f'{{"threshold": {threshold}, "patience": 2}}')
        model = types.ModuleType("openwakeword.model")
        model.Model = FakeModel
        utils = types.ModuleType("openwakeword.utils")
        utils.download_models = lambda model_names: None
        patch = mock.patch.dict(sys.modules, {"openwakeword": types.ModuleType("openwakeword"),
                                              "openwakeword.model": model, "openwakeword.utils": utils})
        patch.start()
        self.addCleanup(patch.stop)

    def test_says_which_name_fired(self):
        detector = wake.Detector()
        FakeModel.script = [{"diablo": 0.1, "milim": 0.7}, {"diablo": 0.2, "milim": 0.65},
                            {"diablo": 0.9, "milim": 0.1}, {"diablo": 0.85, "milim": 0.0}]
        self.assertFalse(detector.feed(None))
        self.assertTrue(detector.feed(None))
        self.assertEqual(detector.word, "milim")
        self.assertEqual(detector.threshold, 0.6)
        self.assertFalse(detector.feed(None))
        self.assertTrue(detector.feed(None))
        self.assertEqual(detector.word, "diablo")
        self.assertAlmostEqual(detector.level, 0.85 / 0.8)


if __name__ == "__main__":
    unittest.main()
