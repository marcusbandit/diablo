"""Expression cues at the desk: Fish gets them, the card and every other voice get the plain words, and
the hub hears what was really sent."""

import json
import unittest
from pathlib import Path
from unittest import mock

from hub import cues, feelings, fishaudio
from tests.test_ears_stream import PipeSpeaker, Quiet, asked
from tests.test_fish_tts import DeskCase, FakeClient, FakeStream, fish_events
from voice import burst, captions, ears, mouth, timeline, tts

RAW = "[satisfied] The lamp is off, [break] sir."
LINE = cues.read(RAW)
CFG = {"fish.api_key": "k", "fish.voice_id": "f"}


class TestSpeaker(DeskCase):
    def setUp(self):
        super().setUp()
        for patched in (mock.patch("hub.pronunciation.PATH", Path("/nonexistent.toml")),
                        mock.patch("hub.localenv.get", return_value=None), mock.patch("voice.hubclient.report_usage")):
            patched.start()
            self.addCleanup(patched.stop)

    def fish(self, *answers):
        client = FakeClient(*answers)
        patched = mock.patch.object(fishaudio, "_client", return_value=client)
        patched.start()
        self.addCleanup(patched.stop)
        return client

    def test_fish_gets_the_cues_and_the_card_the_words_with_their_times(self):
        client = self.fish(FakeStream(lines=fish_events("The lamp is off, sir.")))
        with mock.patch.object(mouth, "face_for", return_value={"mouth": [], "eyes": []}) as measured:
            wav, face = self.speaker.fetch_face(LINE, CFG)
        self.assertEqual(client.calls[0]["json"]["text"], RAW)
        self.assertEqual(measured.call_args.args[0], "The lamp is off, sir.")
        self.assertEqual(face["caption"]["text"], "The lamp is off, sir.")
        self.assertEqual(len(face["caption"]["words"]), 5)
        self.assertEqual(face["caption"]["source"], "service")
        self.assertEqual(wav.sent, {"text": RAW, "engine": "fish", "model": "s3-pro"})

    def test_milims_line_carries_a_feeling_per_sentence_and_tells_the_first_at_once(self):
        self.fish(FakeStream(lines=fish_events("Ha, got you. Now I am sad.")))
        self.speaker.persona, told = "milim", []
        self.speaker.on_feeling = lambda *felt: told.append(felt)
        self.speaker._bound.opens = True
        with mock.patch.object(feelings.threading, "Thread") as asked, \
                mock.patch.object(mouth, "face_for", return_value={"mouth": [], "eyes": []}):
            _, face = self.speaker.fetch_face(cues.read("[laughing] Ha, got you. [sad] Now I am sad."), CFG)
        asked.assert_not_called()
        self.assertEqual(told, [("joke", "milim")])
        self.assertEqual([feeling for _, feeling in face["feelings"]], ["joke", "sad"])
        self.assertEqual(face["feelings"][1][0], face["caption"]["words"][3][0])

    def test_diablos_line_carries_his(self):
        self.fish(FakeStream(lines=fish_events("It is done. The oven is broken.")))
        read = {"s1": "finished", "s2": "annoyed"}
        with mock.patch.object(tts.jevfast, "ask", return_value=read) as ask, \
                mock.patch.object(mouth, "face_for", return_value={"mouth": [], "eyes": []}):
            _, face = self.speaker.fetch_face(cues.read("It is done. The oven is broken."), CFG)
        self.assertEqual([feeling for _, feeling in face["feelings"]], ["finished", "annoyed"])
        self.assertIn("Diablo", ask.call_args.args[0])

    def test_a_contraction_after_a_pair_keeps_its_apostrophe(self):
        said = tts.scrubbed(cues.read('"<stress>I</stress>\'ll go, sir."'))
        self.assertEqual((str(said), said.expressive), ("I'll go, sir.", '"<stress>I</stress>\'ll go, sir."'))

    def test_mixed_japanese_keeps_its_cues_and_kana(self):
        client = self.fish(FakeStream(lines=fish_events("Done.")))
        self.speaker._fish(cues.read("[calm] The build on wakaranai is next. [break] かしこまりました。"), CFG)
        self.assertEqual(client.calls[0]["json"]["text"],
                         "[calm] The build on わからない is next. [break] かしこまりました。")

    def test_off_in_the_settings_sends_plain_words(self):
        client = self.fish(FakeStream(lines=fish_events("The lamp.")))
        self.speaker._fish(LINE, {**CFG, cues.KEY: "off"})
        self.assertEqual(client.calls[0]["json"]["text"], "The lamp is off, sir.")

    def test_the_fallbacks_get_the_plain_line(self):
        self.fish(FakeStream(503, body={"message": "busy"}))
        cfg = {**CFG, "tts_provider": "cartesia", "tts_voice_id": "c", "tts_api_key": "c"}
        with mock.patch.object(self.speaker, "_cartesia", side_effect=OSError("down")) as cartesia, \
                mock.patch.object(self.speaker, "_kokoro_wav", return_value=None) as local, \
                mock.patch.object(self.speaker, "_piper_wav", return_value=b"piper") as piper:
            self.assertEqual(self.speaker._fetch(LINE, cfg), b"piper")
        for voice in (cartesia, local, piper):
            said = voice.call_args.args[0]
            self.assertIs(type(said), str)
            self.assertEqual(said, "The lamp is off, sir.")

    def test_the_free_model_drops_the_pairs_and_the_record_says_so(self):
        self.fish(FakeStream(402, body={"message": "insufficient balance"}), FakeStream(429, body={"message": "slow"}),
                  FakeStream(lines=fish_events("Sleep well.")))
        self.addCleanup(fishaudio._paid.update, {"refused_until": 0.0})
        wav = self.speaker._fish(cues.read("[calm] <soft>Sleep well.</soft>"), CFG)
        self.assertEqual(wav.sent, {"text": "[calm] Sleep well.", "engine": "fish", "model": "s2.1-pro-free"})

    def test_the_card_gets_the_cues_by_word_and_the_voice(self):
        self.fish(FakeStream(lines=fish_events("The lamp is off, sir.")))
        with mock.patch.object(mouth, "face_for", return_value={"mouth": [], "eyes": []}):
            _, face = self.speaker.fetch_face(LINE, CFG)
        self.assertEqual(face["caption"]["cues"], [[0, "[satisfied]"], [4, "[break]"]])
        self.assertEqual(face["caption"]["voice"], {"engine": "fish", "model": "s3-pro", "dropped": False})

    def test_a_backup_voice_shows_no_cues_and_says_they_were_dropped(self):
        wav = tts.TimedWav(b"x").by("cartesia", "sonic", "The lamp is off, sir.")
        self.assertEqual(tts.Speaker._acted(LINE, wav), {"voice": {"engine": "cartesia", "model": "sonic", "dropped": True}})
        self.assertEqual(tts.Speaker._acted("Plain.", wav)["voice"]["dropped"], False)
        self.assertEqual(tts.Speaker._acted(LINE, b"x"), {})


class TestCard(unittest.TestCase):
    def test_each_line_of_the_card_gets_its_own_cues(self):
        said = [{"words": [[0, 1]] * 3}, {"words": [[0, 1]] * 2}]
        captions.place_cues(said, [[0, "<soft>"], [3, "</soft>"], [3, "[break]"], [5, "[sighing]"]])
        self.assertEqual([line.get("cues") for line in said],
                         [[[0, "<soft>"], [3, "</soft>"]], [[0, "[break]"], [2, "[sighing]"]]])
        plain = [{"words": [[0, 1]]}]
        captions.place_cues(plain, [])
        self.assertNotIn("cues", plain[0])

    def test_cues_are_placed_by_word(self):
        raw = "[calm] The <soft>lamp</soft>, [break] sir."
        self.assertEqual(cues.placed(cues.read(raw), raw), [[0, "[calm]"], [1, "<soft>"], [2, "</soft>"], [2, "[break]"]])
        self.assertEqual(cues.placed("Plain.", "Plain."), [])

    def test_only_the_cues_that_were_sent_are_placed(self):
        line = cues.read("[sigh] The <soft>lamp</soft> is off. [chuckling] Truly, [break] sir.")
        self.assertEqual(cues.placed(line, cues.voiced(line, "diablo")),
                         [[0, "[sigh]"], [1, "<soft>"], [2, "</soft>"], [5, "[break]"]])
        self.assertEqual(cues.placed(line, cues.for_model(cues.voiced(line, "diablo"), "s2.1-pro-free")),
                         [[0, "[sigh]"], [5, "[break]"]])
        self.assertEqual(cues.placed(line, str(line)), [])


class TestReading(unittest.TestCase):
    def test_the_stream_hands_over_lines_with_their_cues(self):
        said, intro = [], []
        lines = [{"say": "Looking.", "expressive": "[curious] Looking.", "intro": True},
                 {"say": "Off.", "expressive": "[calm] Off."}, {"say": "Plain."}, {"done": {"reply": "Off. Plain."}}]
        ears.read_lines(iter(json.dumps(line) for line in lines), said.append, on_intro=intro.append)
        self.assertEqual([line.expressive for line in intro + said], ["[curious] Looking.", "[calm] Off.", "Plain."])

    def answer(self, say, done):
        heard = []
        with mock.patch.object(ears, "ask", side_effect=asked(say, done)):
            words = ears.answer_words({}, "lights", [], None, {}, timeline.Timeline(), heard.append)
        return heard, words

    def test_the_rest_of_an_answer_keeps_its_cues(self):
        heard, words = self.answer([cues.read("[calm] On it.")], {
            "reply": "On it. The lamp is off.", "expressive": "[calm] On it. [satisfied] The lamp is off.",
            "spoken_first": "On it.", "rest": "The lamp is off.", "rest_expressive": "[satisfied] The lamp is off.",
            "backend": "claude"})
        self.assertEqual([line.expressive for line in heard], ["[calm] On it."])
        self.assertEqual((words, words.expressive), ("The lamp is off.", "[satisfied] The lamp is off."))

    def test_an_unstreamed_answer_keeps_its_cues(self):
        _, words = self.answer([], {"reply": "The lamp is off.", "expressive": "[calm] The lamp is off.", "backend": "claude"})
        self.assertEqual(words.expressive, "[calm] The lamp is off.")

    def test_an_answer_put_together_from_its_parts_keeps_its_cues(self):
        self.assertEqual(burst.answer_of({"early": [], "words": LINE}).expressive, RAW)
        both = burst.answer_of({"early": [cues.read("[calm] On it.")], "words": LINE})
        self.assertEqual((str(both), both.expressive), ("On it. The lamp is off, sir.", f"[calm] On it. {RAW}"))
        self.assertEqual(burst.answer_of({"early": [], "words": ""}), "")

    def test_markdown_goes_and_the_cues_stay(self):
        line = ears.spoken(cues.read("[calm] **The lamp** is <soft>off</soft>, see [the log](https://example.com/x)."))
        self.assertEqual((line, line.expressive),
                         ("The lamp is off, see the log.", "[calm] The lamp is <soft>off</soft>, see the log."))

    def test_a_cue_shown_in_backticks_is_said_as_words(self):
        line = ears.spoken(cues.read("Write `[break]` for a pause."))
        self.assertIs(type(line), str)
        self.assertEqual(line, "Write [break] for a pause.")

    def test_a_cut_reply_is_plain(self):
        line = ears.spoken(cues.read("[calm] " + "The lamp is off again. " * 40), 300)
        self.assertIs(type(line), str)
        self.assertNotIn("[", line)
        self.assertTrue(line.endswith("The rest is in the chat."))

    def test_a_line_cut_after_the_beat_keeps_its_opening_cue(self):
        line = cues.read("[calm] On it, checking now.")
        self.assertEqual(cues.after(line, "Checking now.").expressive, "[calm] Checking now.")
        self.assertIs(cues.after(line, str(line)), line)
        self.assertEqual(cues.after(cues.read("[calm] On it, <soft>checking</soft>."), "Checking.").expressive, "Checking.")


class SentSpeaker(PipeSpeaker):
    def fetch_face(self, text, cfg, eyes_wait=tts.EYES_WAIT):
        engine = "fish" if isinstance(text, cues.Line) else "piper"
        return tts.TimedWav(text.encode()).by(engine, "m", cues.expressive(text)), {"mouth": [], "eyes": []}


class TestReport(Quiet):
    def test_each_part_of_a_reply_is_reported_once_under_its_client_id(self):
        speaker, tl = SentSpeaker(play_s=0.01), timeline.Timeline()
        tl.note(client_id="ears-1")
        with mock.patch("voice.hubclient.report_sent") as report, mock.patch.object(ears.presence, "show_reply"), \
                mock.patch.object(ears, "set_state"):
            ears.say_answer(None, speaker, [LINE, "Plain."], {}, None, None, tl)
            ears.say_answer(None, speaker, "", {}, None, None, tl)
        report.assert_called_once()
        self.assertEqual(report.call_args.args[1], "ears-1")
        self.assertEqual([(row["text"], row["engine"]) for row in report.call_args.args[2]],
                         [(RAW, "fish"), ("Plain.", "piper")])

    def test_lines_said_outside_a_turn_are_not_reported_under_the_next_one(self):
        speaker, tl = SentSpeaker(play_s=0.01), timeline.Timeline()
        tl.note(client_id="ears-2")
        speaker.sent = [{"text": "Practice.", "engine": "fish", "model": "m"}]
        with mock.patch("voice.hubclient.report_sent") as report, mock.patch.object(ears, "set_state"):
            ears.say_answer(None, speaker, "", {}, None, None, tl)
        report.assert_not_called()


if __name__ == "__main__":
    unittest.main()
