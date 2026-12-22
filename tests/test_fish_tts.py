import base64
import io
import json
import sys
import tempfile
import time
import unittest
import wave
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx

from hub import db, fishaudio, personas, settings, usage, voices
from hub.parts.spendwatch import spendwatch
from hub import tts as hub_tts
from voice import phrases
from voice import tts

KEY = "fish-test-key"


def sse(*events):
    return [f"data: {json.dumps(event)}" for event in events]


def pcm(seconds, rate=24000):
    return b"\x01\x00" * int(seconds * rate)


def fish_events(text="Hi there.", seconds=0.1):
    audio = pcm(seconds)
    half = len(audio) // 2 - (len(audio) // 2) % 2
    words = text.split()
    return sse(
        {"audio_base64": base64.b64encode(audio[:half]).decode(), "content": text, "chunk_seq": 0,
         "chunk_audio_offset_sec": 0.0, "alignment": None},
        {"audio_base64": base64.b64encode(audio[half:]).decode(), "content": text, "chunk_seq": 0,
         "chunk_audio_offset_sec": 0.0,
         "alignment": {"audio_duration": seconds,
                       "segments": [{"text": w, "start": i * 0.05, "end": i * 0.05 + 0.05} for i, w in enumerate(words)]}},
    )


class FakeStream:
    def __init__(self, status=200, lines=(), body=None):
        request = httpx.Request("POST", "https://api.fish.audio/v1/tts/stream/with-timestamp")
        self.response = httpx.Response(status, json=body, request=request) if body is not None else None
        self.status_code = status
        self.lines = list(lines)
        self.text = json.dumps(body) if body is not None else ""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self.text.encode()

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("refused", request=self.response.request, response=self.response)

    def iter_lines(self):
        return iter(self.lines)


class FakeClient:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def stream(self, method, url, **kwargs):
        self.calls.append(kwargs)
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]


class TestFishStream(unittest.TestCase):
    def test_audio_joins_in_order_and_the_newest_alignment_wins(self):
        lines = sse(
            {"audio_base64": base64.b64encode(b"\x01\x00\x02\x00").decode(), "chunk_seq": 0,
             "chunk_audio_offset_sec": 0.0, "alignment": {"segments": [{"text": "Hel", "start": 0, "end": 0.1}]}},
            {"audio_base64": base64.b64encode(b"\x03\x00").decode(), "chunk_seq": 0, "chunk_audio_offset_sec": 0.0,
             "alignment": {"segments": [{"text": "Hello", "start": 0, "end": 0.2}]}},
            {"audio_base64": base64.b64encode(b"\x04\x00").decode(), "chunk_seq": 1, "chunk_audio_offset_sec": 1.5,
             "alignment": {"segments": [{"text": "world", "start": 0.1, "end": 0.4}]}},
        )
        audio, words, first = fishaudio.events(["", ": keepalive"] + lines, clock=lambda: 2.0, started=1.75)
        self.assertEqual(audio, b"\x01\x00\x02\x00\x03\x00\x04\x00")
        self.assertEqual(words, [("Hello", 0.0, 0.2), ("world", 1.6, 1.9)])
        self.assertEqual(first, 0.25)

    def test_a_stream_with_no_audio_is_an_error(self):
        with self.assertRaises(fishaudio.Error):
            fishaudio.events(sse({"audio_base64": "", "chunk_seq": 0, "alignment": None}))

    def test_the_request_asks_for_raw_pcm_at_the_splicing_rate_in_the_voice(self):
        client = FakeClient(FakeStream(lines=fish_events()))
        stats = {}
        audio, words = fishaudio.say("Hi there.", KEY, "voice-1", "en", 1.2, "balanced", client=client, stats=stats)
        sent = client.calls[0]
        self.assertEqual(sent["headers"]["model"], "s3-pro")
        self.assertEqual(sent["headers"]["Authorization"], f"Bearer {KEY}")
        body = sent["json"]
        self.assertEqual((body["format"], body["sample_rate"], body["reference_id"]), ("pcm", 24000, "voice-1"))
        self.assertEqual(body["prosody"], {"speed": 1.2})
        self.assertEqual(body["language"], "en")
        self.assertEqual([w for w, _, _ in words], ["Hi", "there."])
        self.assertIn("first_audio_s", stats)
        self.assertNotIn("prosody", fishaudio.body("Hi.", "v", speed=1.0))

    def test_pace_and_loudness_are_their_own_settings(self):
        self.assertEqual(fishaudio.speed({}.get), 1.22)
        self.assertEqual(fishaudio.speed({"fish.speed": "0.9", "speech_rate": "1.2"}.get), 0.9)
        self.assertEqual(fishaudio.speed({"fish.speed": "9"}.get), 2.0)
        self.assertEqual(fishaudio.speed({"fish.speed": "slow"}.get), 1.22)
        self.assertEqual(fishaudio.volume({}.get), 0.0)
        self.assertEqual(fishaudio.volume({"fish.volume": "-3"}.get), -3.0)
        body = fishaudio.body("Hi.", "v", speed=0.85, volume=-3)
        self.assertEqual(body["prosody"], {"speed": 0.85, "volume": -3.0})
        self.assertEqual(fishaudio.body("Hi.", "v", volume=2)["prosody"], {"volume": 2.0})

    def test_each_persona_has_her_own_pace(self):
        self.assertEqual(personas.voiced({}, personas.MILIM)["fish.speed"], "1.15")
        self.assertEqual(personas.voiced({}, personas.DIABLO)["fish.speed"], "1.22")
        both = {"fish.speed": "0.9", "milim.fish_speed": "1.1"}
        self.assertEqual(personas.voiced(both, personas.MILIM)["fish.speed"], "1.1")
        self.assertEqual(personas.voiced(both, personas.DIABLO)["fish.speed"], "0.9")

    def test_the_speed_tool_sets_the_pace_of_the_voice_in_front(self):
        self.assertEqual(voices.paced({}.get, 1.0), {"speech_rate": "1.00", "fish.speed": "1.22"})
        self.assertEqual(voices.paced({}.get, 1.1, "milim"), {"speech_rate": "1.10", "milim.fish_speed": "1.26"})
        self.assertEqual(voices.paced({"tts.order": "cartesia,piper"}.get, 0.9), {"speech_rate": "0.90"})
        self.assertEqual(voices.pace({}.get, "milim"), 1.0)
        self.assertEqual(voices.pace({"fish.speed": "0.49"}.get), 0.41)
        self.assertEqual(voices.pace({"tts.order": "cartesia", "speech_rate": "1.2"}.get), 1.2)

    def test_a_402_is_a_credits_refusal(self):
        client = FakeClient(FakeStream(402, body={"message": "insufficient balance"}))
        with self.assertRaises(fishaudio.Error) as caught:
            fishaudio.say("Hi.", KEY, "v", client=client)
        self.assertTrue(caught.exception.credits)
        self.assertEqual(caught.exception.status, 402)

    def test_bytes_are_utf8_and_priced_at_fifteen_dollars_a_million(self):
        self.assertEqual(fishaudio.bytes_of("Sakura サクラ"), len("Sakura サクラ".encode()))
        self.assertAlmostEqual(fishaudio.cost(1_000_000), 15.0)


class TestFreeTier(unittest.TestCase):
    def setUp(self):
        fishaudio._paid["refused_until"] = 0.0
        self.addCleanup(fishaudio._paid.update, {"refused_until": 0.0})

    def test_no_credit_falls_to_the_free_model_and_retries_paid_later(self):
        client = FakeClient(FakeStream(402, body={"message": "insufficient balance"}), FakeStream(lines=fish_events()))
        stats = {}
        fishaudio.speak("Hi there.", KEY, "v", client=client, stats=stats)
        self.assertEqual([c["headers"]["model"] for c in client.calls], ["s3-pro", "s3-pro-free"])
        self.assertEqual(stats["model"], "s3-pro-free")
        self.assertEqual(fishaudio.tiers("s3-pro"), ["s3-pro-free", "s2.1-pro-free"])
        later = time.monotonic() + fishaudio.PAID_RETRY_S + 1
        self.assertEqual(fishaudio.tiers("s3-pro", now=later)[0], "s3-pro")

    def test_a_free_tier_at_its_limit_hands_on_to_the_older_free_model(self):
        fishaudio._paid["refused_until"] = time.monotonic() + 60
        client = FakeClient(FakeStream(429, body={"message": "fair use"}), FakeStream(lines=fish_events()))
        stats = {}
        fishaudio.speak("Hi there.", KEY, "v", lag="low", client=client, stats=stats)
        self.assertEqual(stats["model"], "s2.1-pro-free")
        self.assertEqual(client.calls[1]["json"]["latency"], "balanced")

    def test_when_every_model_refuses_the_error_says_credits(self):
        client = FakeClient(FakeStream(402, body={"message": "insufficient balance"}))
        with self.assertRaises(fishaudio.Error) as caught:
            fishaudio.speak("Hi.", KEY, "v", client=client)
        self.assertTrue(caught.exception.credits)
        self.assertEqual(len(client.calls), 3)

    def test_free_lines_cost_nothing(self):
        self.assertEqual(fishaudio.cost(1000, "s3-pro-free"), 0.0)


class TestKey(unittest.TestCase):
    def test_the_hub_setting_wins_then_config_then_the_environment(self):
        self.assertEqual(fishaudio.key({"fish.api_key": "a", "fish_api_key": "b"}.get), "a")
        self.assertEqual(fishaudio.key({"fish_api_key": "b"}.get), "b")
        with mock.patch.dict("os.environ", {"FISH_API_KEY": "c"}):
            self.assertEqual(fishaudio.key({}.get), "c")
        self.assertEqual(fishaudio.key({}.get), "")

    def test_the_keyring_is_asked_last(self):
        found = mock.Mock(returncode=0, stdout="from-keyring\n")
        with mock.patch.dict("os.environ", {"DIABLO_KEYRING": "on"}), \
                mock.patch.object(fishaudio, "_keyring", {"at": 0.0, "value": ""}), \
                mock.patch("shutil.which", return_value="/usr/bin/secret-tool"), \
                mock.patch("subprocess.run", return_value=found) as run:
            self.assertEqual(fishaudio.key({}.get), "from-keyring")
        self.assertEqual(run.call_args.args[0][1:], ["lookup", *fishaudio.KEYRING])


class TestOrder(unittest.TestCase):
    def test_without_a_fish_key_nothing_changes(self):
        get = {"tts_provider": "cartesia", "tts_api_key": "k"}.get
        self.assertEqual(voices.order(get), ["cartesia", "kokoro", "piper"])
        self.assertEqual(voices.cloud(get), "cartesia")

    def test_with_a_key_fish_goes_first(self):
        get = {"tts_provider": "cartesia", "tts_api_key": "k", "fish.api_key": KEY}.get
        self.assertEqual(voices.order(get), ["fish", "cartesia", "kokoro", "piper"])
        self.assertEqual(voices.order(get, local=False), ["fish", "cartesia"])

    def test_the_order_is_a_setting(self):
        get = {"tts_provider": "cartesia", "fish.api_key": KEY, "tts.order": "cartesia, fish, bogus, fish"}.get
        self.assertEqual(voices.order(get), ["cartesia", "fish"])


class DeskCase(unittest.TestCase):
    def setUp(self):
        fishaudio._paid["refused_until"] = 0.0
        self.addCleanup(fishaudio._paid.update, {"refused_until": 0.0})
        tts._out.update(until=0.0)
        tts._fish_out.update(until=0.0)
        self.addCleanup(tts._out.update, {"until": 0.0})
        self.addCleanup(tts._fish_out.update, {"until": 0.0})
        self.speaker = tts.Speaker({}, None, spawn=lambda path: None)


class TestDeskFish(DeskCase):
    def test_with_a_key_the_desk_speaks_in_fish_with_word_times_and_counts_bytes(self):
        client = FakeClient(FakeStream(lines=fish_events("Good evening, sir.")))
        cfg = {"tts_provider": "cartesia", "tts_voice_id": "c", "fish.api_key": KEY, "fish.voice_id": "f",
               "hub_url": "http://hub.example.com"}
        with mock.patch.object(fishaudio, "_client", return_value=client), \
                mock.patch("voice.hubclient.report_usage") as report, \
                mock.patch("httpx.stream") as cartesia:
            wav = self.speaker._cloud_wav("Good evening, sir.", cfg)
        cartesia.assert_not_called()
        self.assertEqual(client.calls[0]["json"]["reference_id"], "f")
        self.assertEqual(client.calls[0]["json"]["prosody"], {"speed": 1.22})
        self.assertEqual([w for w, _, _ in wav.words], ["Good", "evening,", "sir."])
        with wave.open(io.BytesIO(wav)) as handle:
            self.assertEqual(handle.getframerate(), 24000)
        args = report.call_args
        self.assertEqual(args.args[1:5], ("fish", "s3-pro", "bytes", len("Good evening, sir.".encode())))
        self.assertTrue(args.kwargs["ok"])

    def test_out_of_credit_fish_hands_the_line_to_cartesia_and_is_skipped_after(self):
        fish = FakeClient(FakeStream(402, body={"message": "insufficient balance"}))
        cartesia_pcm = pcm(0.1)

        def cartesia(method, url, **kwargs):
            lines = [f"data: {json.dumps(e)}" for e in (
                {"type": "chunk", "data": base64.b64encode(cartesia_pcm).decode()},
                {"type": "timestamps", "word_timestamps": {"words": ["Hi."], "start": [0.0], "end": [0.1]}},
                {"type": "done"})]
            return FakeStream(lines=lines)

        cfg = {"tts_provider": "cartesia", "tts_voice_id": "c", "fish.api_key": KEY, "fish.voice_id": "f"}
        with mock.patch.object(fishaudio, "_client", return_value=fish), \
                mock.patch("voice.hubclient.report_usage") as report, \
                mock.patch("httpx.stream", side_effect=cartesia) as stream:
            first = self.speaker._cloud_wav("Hi.", cfg)
            second = self.speaker._cloud_wav("Hi again.", cfg)
        self.assertIsNotNone(first)
        self.assertIsNotNone(second)
        self.assertEqual([c["headers"]["model"] for c in fish.calls], ["s3-pro", "s3-pro-free", "s2.1-pro-free"])
        self.assertEqual(stream.call_count, 2)
        fish_reports = [c for c in report.call_args_list if c.args[1] == "fish"]
        self.assertEqual(fish_reports[0].kwargs["failure"], "credits")
        self.assertFalse(fish_reports[0].kwargs["ok"])

    def test_when_every_cloud_voice_fails_piper_takes_the_line(self):
        fish = FakeClient(FakeStream(500, body={"message": "down"}))
        cfg = {"tts_provider": "none", "fish.api_key": KEY, "fish.voice_id": "f", "piper_dir": "/nonexistent"}
        with mock.patch.object(fishaudio, "_client", return_value=fish), \
                mock.patch("voice.hubclient.report_usage"), \
                mock.patch.object(self.speaker, "_piper_wav", return_value=b"piper") as piper:
            self.assertEqual(self.speaker._fetch("Hi.", cfg), b"piper")
        piper.assert_called_once()

    def test_each_persona_speaks_in_her_own_fish_voice(self):
        cfg = {"fish.voice_id": "his", "milim.fish_voice_id": "hers"}
        self.assertEqual(personas.voiced(cfg, personas.MILIM)["fish.voice_id"], "hers")
        self.assertEqual(personas.voiced({"fish.voice_id": "his"}, personas.MILIM)["fish.voice_id"], "his")


class TestKokoroStillSpeaks(DeskCase):
    def test_with_no_cloud_voice_the_desk_speaks_in_kokoro(self):
        made = tts.TimedWav(b"kokoro")
        with mock.patch.object(self.speaker, "_kokoro_wav", return_value=made), \
                mock.patch.object(self.speaker, "_piper_wav") as piper:
            self.assertIs(self.speaker._fetch("Hi.", {"tts_provider": "none"}), made)
        piper.assert_not_called()

    def test_a_desk_without_hub_settings_still_has_his_fish_voice(self):
        self.assertEqual(personas.fish_voice({}, personas.DIABLO), fishaudio.VOICE)
        self.assertEqual(personas.fish_voice({}, personas.MILIM), fishaudio.MILIM_VOICE)


class TestFreeTierIsNeverKept(DeskCase):
    def test_free_tier_acks_are_not_written_to_the_bank(self):
        class Speaker:
            def _cloud_one(self, name, text, cfg):
                wav = tts.TimedWav(b"wav")
                wav.model = "s3-pro-free"
                return wav

        with tempfile.TemporaryDirectory() as root, mock.patch.object(phrases, "ROOT", Path(root)):
            self.assertEqual(phrases.ensure({"fish.api_key": KEY, "fish.voice_id": "f"}, Speaker()), 0)

    def test_kokoro_left_out_of_the_order_is_skipped(self):
        with mock.patch.object(self.speaker, "_kokoro_wav") as kokoro, \
                mock.patch.object(self.speaker, "_piper_wav", return_value=b"piper"):
            self.assertEqual(self.speaker._fetch("Hi.", {"tts_provider": "none", "tts.order": "fish,piper"}), b"piper")
        kokoro.assert_not_called()

    def test_a_mixed_reply_goes_to_fish_whole_in_one_request(self):
        client = FakeClient(FakeStream(lines=fish_events("Very good, sir.")))
        line = "Very good, sir, the build on wakaranai is next. かしこまりました。"
        with mock.patch.object(fishaudio, "_client", return_value=client), \
                mock.patch("hub.pronunciation.PATH", Path("/nonexistent.toml")), \
                mock.patch("hub.localenv.get", return_value=None), \
                mock.patch("voice.hubclient.report_usage"):
            wav = self.speaker._fish(line, {"fish.api_key": KEY, "fish.voice_id": "f"})
        self.assertIsNotNone(wav)
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(client.calls[0]["json"]["text"],
                         "Very good, sir, the build on わからない is next. かしこまりました。")
        self.assertEqual(client.calls[0]["json"]["language"], "en")


class TestPhraseBank(unittest.TestCase):
    def test_the_bank_follows_the_first_cloud_voice(self):
        cartesia = {"tts_provider": "cartesia", "tts_voice_id": "c"}
        self.assertEqual(phrases._enabled(cartesia), "c")
        self.assertEqual(phrases._enabled({**cartesia, "fish.api_key": KEY, "fish.voice_id": "f"}), "fish-f-1.22x")
        self.assertEqual(phrases._enabled({"fish.api_key": KEY, "fish.voice_id": "f", "fish.speed": "1",
                                           "fish.volume": "-2"}), "fish-f-1x-2db")
        self.assertEqual(phrases._enabled({"tts_provider": "none"}), "")

    def test_fish_lines_are_fetched_from_fish_only(self):
        made = []

        class Speaker:
            def _cloud_one(self, name, text, cfg):
                made.append(name)
                return b"wav"

        with tempfile.TemporaryDirectory() as root, mock.patch.object(phrases, "ROOT", Path(root)):
            phrases.ensure({"tts_provider": "cartesia", "fish.api_key": KEY, "fish.voice_id": "f"}, Speaker())
            self.assertTrue((Path(root) / "fish-f-1.22x" / "voice.json").exists())
            for old in ("fish-f", "fish-f-0.85x", "fish-fx-1x"):
                (Path(root) / old).mkdir()
            phrases.ensure({"fish.api_key": KEY, "fish.voice_id": "f"}, Speaker())
            self.assertEqual(sorted(p.name for p in Path(root).iterdir()), ["fish-f-1.22x", "fish-fx-1x"])
        self.assertEqual(set(made), {"fish"})


class HubCase(unittest.TestCase):
    def setUp(self):
        fishaudio._paid["refused_until"] = 0.0
        self.addCleanup(fishaudio._paid.update, {"refused_until": 0.0})
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        usage._cache.clear()
        fetchers = mock.patch.dict(usage.FETCHERS, {"openrouter": lambda: None, "fireworks": lambda: None,
                                                    "cartesia": lambda: None})
        fetchers.start()
        self.addCleanup(fetchers.stop)

    def service(self, sid, **kwargs):
        return next(s for s in usage.report(**kwargs)["services"] if s["id"] == sid)


class TestHubSpeech(HubCase):
    def test_fish_failing_hands_the_phone_line_to_cartesia(self):
        settings.set_setting("tts_provider", "cartesia")
        settings.set_setting("tts_api_key", "c")
        settings.set_setting("fish.api_key", KEY)
        settings.set_setting("speech_rate", "1.2")
        fish = FakeClient(FakeStream(503, body={"message": "busy"}))
        with mock.patch.object(fishaudio, "_client", return_value=fish), \
                mock.patch.object(hub_tts, "_cartesia", return_value=(pcm(0.1), [("Hi.", 0.0, 0.1)])) as cartesia:
            audio = hub_tts.speak("Hi.", origin="phone")
        self.assertTrue(audio.startswith(b"RIFF"))
        cartesia.assert_called_once()
        self.assertEqual(fish.calls[0]["json"]["prosody"], {"speed": 1.22})
        rows = db.usage_totals(0)
        self.assertEqual(rows["fish"]["failed"], 1)

    def test_a_mixed_reply_is_one_fish_request_with_kana_in_place(self):
        settings.set_setting("fish.api_key", KEY)
        settings.set_setting("tts.order", "fish")
        client = FakeClient(FakeStream(lines=fish_events("Very good, sir.")))
        line = "Very good, sir, the build on wakaranai is next. かしこまりました。"
        with mock.patch.object(fishaudio, "_client", return_value=client), \
                mock.patch("hub.pronunciation.PATH", Path("/nonexistent.toml")), \
                mock.patch("hub.localenv.get", return_value=None), \
                mock.patch("hub.speechjoin.speak") as joined:
            audio = hub_tts.speak(line, origin="phone")
        self.assertTrue(audio.startswith(b"RIFF"))
        joined.assert_not_called()
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(client.calls[0]["json"]["text"],
                         "Very good, sir, the build on わからない is next. かしこまりました。")

    def test_a_402_marks_fish_out_and_the_next_line_skips_it(self):
        settings.set_setting("tts_provider", "cartesia")
        settings.set_setting("fish.api_key", KEY)
        fish = FakeClient(FakeStream(402, body={"message": "insufficient balance"}))
        with mock.patch.object(fishaudio, "_client", return_value=fish), \
                mock.patch.object(spendwatch, "request_run", create=True), \
                mock.patch.object(hub_tts, "_cartesia", return_value=(pcm(0.1), [("Hi.", 0.0, 0.1)])):
            hub_tts.speak("Hi.", origin="phone")
            self.assertTrue(usage.is_out("fish"))
            hub_tts.speak("Hi again.", origin="phone")
        self.assertEqual(len(fish.calls), 3)

    def test_asking_him_to_slow_down_moves_his_own_fish_pace_and_the_fallbacks(self):
        from hub import agent
        settings.set_setting("speech_rate", "1.2")
        agent._call_tool("set_speech_rate", {"speed": 0.8})
        self.assertEqual((settings.get("fish.speed"), settings.get("speech_rate")), ("0.98", "0.80"))
        agent._call_tool("set_speech_rate", {"speed": 1.1}, {"persona": "milim"})
        self.assertEqual((settings.get("fish.speed"), settings.get("milim.fish_speed")), ("0.98", "1.26"))

    def test_no_voice_set_up_says_so(self):
        self.assertFalse(hub_tts.available())
        settings.set_setting("fish.api_key", KEY)
        self.assertTrue(hub_tts.available())


class TestFishUsage(HubCase):
    def test_lines_count_bytes_and_their_list_price_and_desk_use_counts_as_on(self):
        usage.record_fish("s3-pro", "Good evening, sir.", origin="desk")
        fish = self.service("fish")
        self.assertEqual(fish["today"]["units"], len("Good evening, sir."))
        self.assertEqual(fish["today"]["unit"], "bytes")
        self.assertAlmostEqual(fish["today"]["cost"], fishaudio.cost(len("Good evening, sir.")), places=6)
        self.assertEqual(fish["status"], "ok")

    def test_the_wallet_gives_the_balance_and_the_credit_limit(self):
        settings.set_setting("fish.api_key", KEY)
        with mock.patch.dict(usage.FETCHERS, {"fish": lambda: {"wallet": {"credit": 1.5, "topped_up": 10.0, "status": "low"}}}):
            fish = self.service("fish", wait=True)
        self.assertEqual(fish["balance"]["value"], 1.5)
        limit = fish["limits"][0]
        self.assertEqual((limit["used"], limit["max"], limit["unit"]), (8.5, 10.0, "usd"))
        self.assertEqual(fish["status"], "near")
        self.assertEqual(limit["period"], "credits-10.00")

    def test_an_empty_wallet_is_out_and_the_watch_says_the_next_voice_takes_over(self):
        settings.set_setting("fish.api_key", KEY)
        settings.set_setting("tts_provider", "cartesia")
        with mock.patch.dict(usage.FETCHERS, {"fish": lambda: {"wallet": {"credit": 0.0, "topped_up": 10.0, "status": "empty"}}}):
            fish = self.service("fish", wait=True)
        self.assertEqual(fish["status"], "out")
        usage.mark_out("fish", "desk")
        found = spendwatch.check([self.service("fish")], time.time(), set())
        self.assertIn("next one in his list", found[0]["line"])

    def test_with_no_other_cloud_voice_the_watch_says_replies_come_as_text(self):
        settings.set_setting("fish.api_key", KEY)
        with mock.patch.dict(usage.FETCHERS, {"fish": lambda: {"wallet": {"credit": 0.0, "topped_up": 5.0}}}):
            fish = self.service("fish", wait=True)
        usage.mark_out("fish", "phone")
        found = spendwatch.check([self.service("fish")], time.time(), set())
        self.assertIn("as text", found[0]["line"])

    def test_a_scoped_key_falls_back_to_its_own_spend_limit(self):
        settings.set_setting("fish.api_key", KEY)
        refused = httpx.Response(403, request=httpx.Request("GET", f"{fishaudio.BASE}/wallet/self/api-credit"))
        own = httpx.Response(200, json={"spend_limit_usd": "20", "spend_current_usd": "4.5",
                                        "spend_limit_reset": "monthly"},
                             request=httpx.Request("GET", f"{fishaudio.BASE}/apikey/self"))
        with mock.patch("httpx.get", side_effect=[refused, own]):
            found = fishaudio.account(KEY)
        self.assertIsNone(found["wallet"])
        with mock.patch.dict(usage.FETCHERS, {"fish": lambda: found}):
            fish = self.service("fish", wait=True)
        limit = fish["watch"][0]
        self.assertEqual((limit["used"], limit["max"]), (4.5, 20.0))
        self.assertIn("monthly", limit["label"])
        self.assertEqual((fish["limits"], fish["balance"]), ([], None))

    def test_the_desk_reports_fish_bytes_through_the_api(self):
        from fastapi.testclient import TestClient

        from hub import server

        usage_body = {"service": "fish", "model": "s3-pro", "unit": "bytes", "units": 2000, "origin": "desk"}
        server.app.dependency_overrides[server.require_token] = lambda: {"master": True}
        try:
            answer = TestClient(server.app).post("/v1/usage", json=usage_body)
        finally:
            server.app.dependency_overrides.clear()
        self.assertEqual(answer.status_code, 200)
        row = db.usage_totals(0)["fish"]
        self.assertAlmostEqual(row["cost"], fishaudio.cost(2000), places=6)


if __name__ == "__main__":
    unittest.main()
