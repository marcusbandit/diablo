"""No voice is ever sent an exclamation mark that is punctuation, on the desk or the hub, whatever
wrote the line, while the screens and the word times keep the line as written."""

import ast
import hashlib
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import fakevoice
import httpx
from test_fish_tts import KEY, DeskCase, FakeClient, FakeStream, HubCase, fish_events
from test_tts_kokoro import FakeEngine

from hub import charter, cues, fishaudio, personas, pronunciation, saying, sentences, settings, speechjoin
from hub.parts.practice import practice
from hub import tts as hub_tts
from voice import burst, ears, spoken, tts

LOUD = re.compile("[!！‼⁉⁈❗❕﹗¡]")

TABLE = (
    ("Lights on!", "Lights on."),
    ("Stop!!! Now!", "Stop. Now."),
    ("Really?! You did it!?", "Really? You did it?"),
    ("What?!?! No!", "What? No."),
    ("Wow ! Nice.", "Wow . Nice."),
    ("\"Great!\" she said.", "\"Great,\" she said."),
    ("He said \"Great!\"", "He said \"Great.\""),
    ("Great! she said.", "Great, she said."),
    ("Done!) Next.", "Done.) Next."),
    ("Wait...! Fine.", "Wait... Fine."),
    ("Yes!. No.", "Yes. No."),
    ("Wow !nice", "Wow nice"),
    ("!nice one", "nice one"),
    ("Great!(laughs)", "Great.(laughs)"),
    ("All done![1]", "All done.[1]"),
    ("¡Hola! Bien.", "Hola. Bien."),
    ("Yes‼ No⁉ Go❗️", "Yes. No? Go."),
    ("**Done!**", "**Done.**"),
    ("Done! 🎉", "Done. 🎉"),
    ("すごい！", "すごい。"),
    ("すごい!", "すごい。"),
    ("すごい！！！次です。", "すごい。次です。"),
    ("本当！？", "本当？"),
    ("本当?!", "本当？"),
    ("「行くぞ！」と言った。", "「行くぞ。」と言った。"),
    ("ラーメン！ラーメン！", "ラーメン。ラーメン。"),
    ("Nice! すごい！ Again!", "Nice. すごい。 Again."),
    ("", ""),
)

CODE = ("if a != b: stop", "a!=b", "#!/bin/sh", "color: red !important", "if (!ready) return", "x && !done", "!DEBUG",
        "if (!Ready)", "x = !!ready", "println!(1)", "assert_eq!(a, b)", "vec![1, 2]", "if !found", "`!ready`", "!a && b")

MIXED = "Great! You did it!! Really?! すごい！ 本当！？ Yes!"


def loud(text):
    return LOUD.findall(str(text))


class TestCalm(unittest.TestCase):
    def test_each_mark_becomes_the_calm_one(self):
        for text, calm in TABLE:
            with self.subTest(text):
                self.assertEqual(saying.calm(text), calm)
                self.assertEqual(saying.calm(calm), calm)

    def test_code_keeps_its_marks(self):
        for text in CODE:
            with self.subTest(text):
                self.assertEqual(saying.calm(text), text)

    def test_code_beside_a_shout_stays_and_the_shout_goes(self):
        self.assertEqual(saying.calm("It was a != b! Fixed!"), "It was a != b. Fixed.")

    def test_nothing_said_is_still_nothing(self):
        self.assertEqual(saying.calm(None), "")
        self.assertEqual(saying.calm("!!!"), "")

    def test_no_word_comes_or_goes(self):
        for text, _ in TABLE:
            with self.subTest(text):
                words = [re.sub(r"\W", "", word) for word in text.split()]
                after = [re.sub(r"\W", "", word) for word in saying.calm(text).split()]
                self.assertEqual(after, words)


class TestEveryTranscript(unittest.TestCase):
    def test_the_runs_for_cartesia_and_kokoro(self):
        for language in ("en", "ja", "da"):
            runs = pronunciation.spoken(MIXED, language, Path("/nonexistent.toml"))
            self.assertEqual(loud("".join(run for _, run in runs)), [])

    def test_the_whole_line_for_fish_with_and_without_cues(self):
        line = cues.read("[happy] Great! <emphasis>You</emphasis> did it! すごい！")
        for said in (pronunciation.whole(MIXED, "en"), pronunciation.acted(line, "en", personas.MILIM)):
            self.assertEqual(loud(said), [])
        self.assertIn("[happy]", said)
        self.assertEqual(str(line), "Great! You did it! すごい！")

    def test_for_speech(self):
        self.assertEqual(saying.for_speech("Done!"), "Done.")


class TestStreaming(unittest.TestCase):
    def said(self, text, size):
        splitter, parts = sentences.Splitter(), []
        for at in range(0, len(text), size):
            parts += splitter.feed(text[at:at + size])
        left = splitter.flush()
        return parts + ([left] if isinstance(left, str) else list(left or []))

    def test_a_mark_cut_across_chunks_is_calm_in_every_part(self):
        text = "Great!! You did it?! Wait, what!? すごい！！ 本当！？ Yes!!!"
        for size in range(1, 12):
            with self.subTest(size=size):
                parts = [part for part in self.said(text, size) if part]
                calm = [saying.calm(part) for part in parts]
                self.assertEqual(loud("".join(calm)), [])
                self.assertEqual(" ".join(calm), saying.calm(text))
                self.assertFalse([part for part in calm if not re.search(r"\w", part)])

    def test_a_japanese_run_of_marks_is_not_cut_in_two(self):
        self.assertEqual([m.group(0) for m in burst.STOPS.finditer("本当！？すごい！！")], ["！？", "！！"])


class TestDesk(DeskCase):
    def setUp(self):
        super().setUp()
        for patch in (mock.patch("voice.hubclient.report_usage"),
                      mock.patch.object(speechjoin, "clips", return_value=None),
                      mock.patch.object(pronunciation, "PATH", Path("/nonexistent.toml"))):
            patch.start()
            self.addCleanup(patch.stop)

    def fish(self, line, persona=personas.DIABLO, **cfg):
        client = FakeClient(FakeStream(lines=fish_events("Hi there.")))
        self.speaker.persona = persona
        with mock.patch.object(fishaudio, "_client", return_value=client):
            wav = self.speaker._fetch(line, {"tts.order": "fish", "fish.api_key": KEY, "fish.voice_id": "f", **cfg})
        return client.calls[0]["json"]["text"], wav

    def test_fish_for_both_voices(self):
        for persona in (personas.DIABLO, personas.MILIM):
            said, wav = self.fish(MIXED, persona)
            self.assertEqual(loud(said), [])
            self.assertEqual(loud(wav.sent), [])

    def test_fish_with_cues(self):
        said, _ = self.fish(cues.read("[excited] Great! [happy] You did it!"), personas.MILIM)
        self.assertEqual(said, "Great. [happy] You did it.")

    def test_cartesia(self):
        voice = fakevoice.Voice()
        with mock.patch("httpx.stream", side_effect=voice.stream):
            wav = self.speaker._fetch(MIXED, {"tts_provider": "cartesia", "tts_voice_id": "c", "tts_api_key": "k"})
        self.assertTrue(voice.sent)
        self.assertEqual(loud(voice.asked()), [])
        self.assertEqual(loud(wav.sent), [])

    def test_openai(self):
        answer = httpx.Response(200, content=b"RIFF", request=httpx.Request("POST", "https://api.example.com"))
        with mock.patch("httpx.post", return_value=answer) as post:
            self.speaker._fetch(MIXED, {"tts_provider": "openai", "tts_api_key": "k", "tts.order": "openai"})
        self.assertEqual(loud(post.call_args.kwargs["json"]["input"]), [])

    def test_kokoro(self):
        engine = FakeEngine()
        local = tts.Speaker({}, SimpleNamespace(), spawn=lambda path: None, local=engine)
        local._cloud_wav = mock.Mock(return_value=None)
        local._fetch(MIXED, personas.voiced({"tts.order": "kokoro"}, personas.DIABLO))
        self.assertTrue(engine.said)
        self.assertEqual(loud(engine.said), [])

    def test_piper(self):
        with tempfile.TemporaryDirectory() as folder:
            sent = []

            def run(args, input=None, **kwargs):
                sent.append(input)
                Path(args[args.index("--output_file") + 1]).write_bytes(b"RIFF")
                return subprocess.CompletedProcess(args, 0)

            with mock.patch.object(Path, "exists", return_value=True), mock.patch("subprocess.run", side_effect=run):
                wav = self.speaker._piper_wav(MIXED, {"piper_dir": folder})
        self.assertEqual(len(sent), 1)
        self.assertEqual(loud(sent[0].decode() if isinstance(sent[0], bytes) else sent[0]), [])
        self.assertEqual(loud(wav.sent), [])

    def test_a_line_of_only_marks_is_not_said(self):
        self.speaker._cloud_wav = mock.Mock()
        for line in ("!!!", "! !", "！ !"):
            self.assertIsNone(self.speaker._fetch(line, {}))
        self.speaker._cloud_wav.assert_not_called()

    def test_a_line_made_ready_ahead_goes_the_same_way(self):
        client = FakeClient(FakeStream(lines=fish_events("Say it again.")))
        cfg = {"tts.order": "fish", "fish.api_key": KEY, "fish.voice_id": "f"}
        with mock.patch.object(fishaudio, "_client", return_value=client), \
                mock.patch.object(spoken, "root", return_value=None):
            made = self.speaker._make_ready("Say it again! もう一回！", cfg)
            self.assertTrue(made["done"].wait(10))
        self.assertEqual(client.calls[0]["json"]["text"], "Say it again. もう一回。")


    def test_what_coach_mode_says_at_the_desk(self):
        client = FakeClient(FakeStream(lines=fish_events("Hi there.")))
        cfg = {"tts.order": "fish", "fish.api_key": KEY, "fish.voice_id": "f", "milim.fish_voice_id": "m"}
        item = {"persona": personas.MILIM, "ahead": ["Yes, weather!"], "filler": "すごい！"}
        desk = ears.PracticeDesk(None, SimpleNamespace(get=lambda: cfg), self.speaker, None)
        with mock.patch.object(fishaudio, "_client", return_value=client), \
                mock.patch.object(spoken, "root", return_value=None), \
                mock.patch("voice.state.is_deaf", return_value=False), \
                mock.patch.object(self.speaker, "_speak", side_effect=lambda wavs, *rest, **more: list(wavs)):
            desk.prepare(item)
            for made in list(self.speaker._ready.values()):
                self.assertTrue(made["done"].wait(10))
            desk.say(["Almost! It's 天気！", "What does 駅 mean?!"], item)
        self.assertEqual(sorted(call["json"]["text"] for call in client.calls),
                         sorted(["[calm] Yes, weather.", "[calm] すごい。", "[calm] Almost. It's 天気。", "[calm] What does 駅 mean?"]))


class TestHub(HubCase):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(pronunciation, "PATH", Path("/nonexistent.toml"))
        patch.start()
        self.addCleanup(patch.stop)

    def test_fish(self):
        settings.set_setting("fish.api_key", KEY)
        settings.set_setting("tts.order", "fish")
        for persona in (personas.DIABLO, personas.MILIM):
            client, sent = FakeClient(FakeStream(lines=fish_events("Hi there."))), []
            with mock.patch.object(fishaudio, "_client", return_value=client):
                hub_tts.speak(MIXED, origin="phone", persona=persona, sent=sent)
            self.assertEqual(loud(client.calls[0]["json"]["text"]), [])
            self.assertEqual(loud(sent), [])

    def test_cartesia(self):
        settings.set_setting("tts_provider", "cartesia")
        settings.set_setting("tts_api_key", "c")
        voice, sent = fakevoice.Voice(), []
        with mock.patch("httpx.stream", side_effect=voice.stream), \
                mock.patch.object(speechjoin, "clips", return_value=None):
            hub_tts.speak(MIXED, origin="phone", sent=sent)
        self.assertTrue(voice.sent)
        self.assertEqual(loud(voice.asked()), [])
        self.assertEqual(loud(sent), [])

    def test_openai(self):
        answer = httpx.Response(200, content=b"RIFF", request=httpx.Request("POST", "https://api.example.com"))
        with mock.patch("httpx.post", return_value=answer) as post:
            hub_tts._openai(MIXED)
        self.assertEqual(loud(post.call_args.kwargs["json"]["input"]), [])


    def test_a_line_of_only_marks_is_not_said(self):
        settings.set_setting("tts_provider", "cartesia")
        settings.set_setting("tts_api_key", "c")
        with mock.patch("httpx.stream") as stream, self.assertRaises(RuntimeError):
            hub_tts.speak("! !", origin="phone")
        stream.assert_not_called()


class TestKeptAudio(unittest.TestCase):
    def test_a_line_is_kept_under_the_words_the_voice_was_sent(self):
        self.assertEqual(spoken.name("Yes!", personas.MILIM), spoken.name("Yes.", personas.MILIM))

    def test_audio_made_from_the_shouted_line_is_not_found(self):
        old = hashlib.sha256("well done, sir!".encode()).hexdigest()[:32]
        self.assertNotIn(old, spoken.name("Well done, sir!", personas.DIABLO))


class TestNobodyWritesOne(unittest.TestCase):
    def test_both_charters_and_the_coach_prompts_say_so(self):
        for prompt in (charter.CHARTER, charter.MILIM_CHARTER, practice.JUDGE, practice.WRITER):
            self.assertIn("exclamation mark", prompt)

    def test_the_cues_that_yell_are_not_offered(self):
        for persona in (personas.DIABLO, personas.MILIM):
            offered = " ".join(cues.listed(persona, kind) for kind in (cues.EMOTION, cues.TONE, cues.SCOPED))
            for cue in ("[excited]", "[shouting]", "[screaming]", "<forceful>"):
                self.assertNotIn(cue, offered)
            self.assertIn("[calm]", offered)
            self.assertNotIn("[excited]", cues.section(persona))

    def test_excited_never_reaches_the_voice_and_a_shout_he_asks_for_does(self):
        for persona in (personas.DIABLO, personas.MILIM):
            self.assertNotIn("excited", cues.voiced(cues.read("[excited] We won."), persona))
            self.assertIn("[shouting]", cues.voiced(cues.read("[shouting] We won."), persona))

    def test_a_cue_no_voice_has_does_not_read_as_a_backup_voice(self):
        wav = tts.TimedWav(b"x").by("fish", "s3-pro", "We won.")
        self.assertFalse(tts.Speaker._acted(cues.read("[excited] We won."), wav)["voice"]["dropped"])
        self.assertTrue(tts.Speaker._acted(cues.read("[happy] We won."), wav)["voice"]["dropped"])

    def test_no_fixed_line_has_one(self):
        shout = re.compile("\\w[\"')]*[!！]+(?=[\\s\"')]|$)")
        for folder in ("hub", "voice", "pool", "reminders"):
            for path in sorted((ROOT / folder).rglob("*.py")):
                tree = ast.parse(path.read_text(encoding="utf-8"))
                notes = {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr)}
                found = [(node.lineno, node.value[:120]) for node in ast.walk(tree)
                         if isinstance(node, ast.Constant) and isinstance(node.value, str)
                         and id(node) not in notes and shout.search(node.value)]
                with self.subTest(str(path.relative_to(ROOT))):
                    self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
