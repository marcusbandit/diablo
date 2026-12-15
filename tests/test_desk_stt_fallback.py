import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from voice import stt


def answer(code, url, body=None):
    return httpx.Response(code, json=body or {}, request=httpx.Request("GET", url))


class DeskFallbackTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.wav = root / "clip.wav"
        self.wav.write_bytes(b"RIFF0000WAVE")
        token = root / "token"
        token.write_text("g")
        self.cfg = {"hub_url": "http://hub.example.com:8755", "hub_token": "t", "stt_via": "gvoice",
                    "gvoice_token_path": str(token), "gvoice_base": "http://127.0.0.1:8756"}
        stt._local_served()
        self.addCleanup(stt._local_served)
        self.gets, self.posts = [], []
        self.local = lambda url: answer(200, url, {"text": " from the gpu "})
        self.hub = lambda url: answer(200, url, {"text": " from groq ", "backend": "cloud"})

    def get(self, url, params=None, headers=None, timeout=None, **more):
        self.gets.append({"url": url, "params": params, "timeout": timeout})
        return self.local(url)

    def post(self, url, headers=None, content=None, timeout=None, **more):
        self.posts.append({"url": url, "headers": headers, "content": content})
        return self.hub(url)

    def run_it(self, fallback=True):
        with mock.patch.object(httpx, "get", self.get), mock.patch.object(httpx, "post", self.post), \
                mock.patch.object(stt.time, "sleep"):
            return stt.transcribe(str(self.wav), self.cfg, fallback)

    def down(self, url):
        raise httpx.ConnectError("refused")

    def test_local_serves_and_the_hub_is_never_asked(self):
        with self.assertLogs("diablo.stt", "INFO") as logs:
            self.assertEqual(self.run_it(), ("from the gpu", "local"))
        self.assertEqual(self.posts, [])
        self.assertIn("stt served by local", logs.output[0])

    def test_the_ears_ask_for_english_whatever_the_dictation_is_set_to(self):
        self.run_it()
        self.assertEqual(self.gets[0]["params"], {"lang": "en", "words": "1"})

    def test_the_second_look_can_be_turned_off(self):
        self.cfg["stt_japanese"] = "off"
        self.run_it()
        self.assertEqual(self.gets[0]["params"], {"lang": "en"})

    def test_a_japanese_word_is_heard_again_and_the_line_rewritten(self):
        replies = [
            {"text": "You say oishii desu.", "heard": "You say oishii desu.", "logprob": -0.3, "words": [
                [" You", 0.1, 0.3, 0.99], [" say", 0.3, 0.6, 0.99], [" oishii", 0.8, 1.4, 0.6],
                [" desu.", 1.4, 1.8, 0.7]]},
            {"pieces": [[0.1, 1.9]]},
            {"languages": {"en": 0.9, "ja": 0.05}},
            {"text": "x", "heard": "おいしいです", "logprob": -0.3, "words": []},
            {"text": "You say おいしいです!"},
        ]
        self.local = lambda url: answer(200, url, replies.pop(0))
        self.assertEqual(self.run_it(), ("You say おいしいです!", "local"))
        self.assertEqual([get["params"].get("lang") for get in self.gets], ["en", None, None, "ja", None])
        self.assertEqual(self.gets[-1]["params"], {"text": "You say おいしいです"})
        self.assertTrue(self.gets[-1]["url"].endswith("/rewrite"))

    def test_a_failing_second_look_keeps_the_english_pass(self):
        replies = [{"text": "Arigato.", "logprob": -0.3, "words": [[" Arigato.", 0.1, 0.8, 0.6]]}]
        self.local = lambda url: answer(200, url, replies.pop()) if replies else answer(500, url)
        self.assertEqual(self.run_it(), ("Arigato.", "local"))
        self.assertEqual(self.posts, [])

    def test_a_busy_daemon_is_not_waited_on_for_the_second_look(self):
        replies = [{"text": "Arigato.", "logprob": -0.3, "words": [[" Arigato.", 0.1, 0.8, 0.6]]}]
        self.local = lambda url: answer(200, url, replies.pop()) if replies else answer(409, url)
        self.assertEqual(self.run_it(), ("Arigato.", "local"))
        self.assertEqual(len(self.gets), 2)

    def test_the_second_look_shares_one_deadline(self):
        now = [100.0]

        def slow(url):
            now[0] += 2.0
            return answer(200, url, {"pieces": [[0.1, 0.9]], "languages": {"en": 0.1, "ja": 0.8}, "text": "Arigato.",
                                     "heard": "ありがとう", "logprob": -0.3, "words": [[" Arigato.", 0.1, 0.8, 0.6]]})
        self.local = slow
        with mock.patch.object(stt.time, "monotonic", lambda: now[0]):
            self.assertEqual(self.run_it()[0], "Arigato.")
        self.assertEqual(len(self.gets), 3)

    def test_auto_names_the_languages_it_may_pick(self):
        self.cfg.update(stt_language="auto", stt_languages="en, ja")
        self.run_it()
        self.assertEqual(self.gets[0]["params"], {"lang": "auto", "langs": "en,ja"})

    def test_a_pinned_language_is_passed_through(self):
        self.cfg["stt_language"] = "ja"
        self.run_it()
        self.assertEqual(self.gets[0]["params"], {"lang": "ja"})

    def test_a_list_and_capitals_are_read_as_codes(self):
        self.cfg.update(stt_language="AUTO", stt_languages=["EN", " ja", "english"])
        self.run_it()
        self.assertEqual(self.gets[0]["params"], {"lang": "auto", "langs": "en,ja"})

    def test_an_unknown_language_falls_back_to_english(self):
        self.cfg["stt_language"] = "english"
        self.run_it()
        self.assertEqual(self.gets[0]["params"], {"lang": "en", "words": "1"})

    def test_the_settings_survive_load_config(self):
        from voice import config
        path = Path(self.tmp.name) / ".config" / "diablo" / "config.toml"
        path.parent.mkdir(parents=True)
        path.write_text('stt_language = "auto"\nstt_languages = "en,ja"\nstt_japanese = "off"\n')
        with mock.patch.dict("os.environ", {"HOME": self.tmp.name}):
            cfg = config.load_config()
        self.assertEqual(stt.language_params(cfg), {"lang": "auto", "langs": "en,ja"})
        self.assertFalse(stt.second_look(cfg))

    def test_local_has_a_short_read_timeout(self):
        self.run_it()
        self.assertEqual(self.gets[0]["timeout"].read, stt.LOCAL_TIMEOUT_S)
        self.assertLessEqual(stt.LOCAL_TIMEOUT_S, 10)

    def test_a_stopped_gvoice_hands_the_clip_to_the_hub_without_local(self):
        self.local = self.down
        with self.assertLogs("diablo.stt", "WARNING") as logs:
            self.assertEqual(self.run_it(), ("from groq", "hub cloud"))
        self.assertEqual(self.posts[0]["url"], "http://hub.example.com:8755/v1/stt")
        self.assertEqual(self.posts[0]["headers"]["X-Stt-Skip"], "local")
        self.assertEqual(self.posts[0]["content"], b"RIFF0000WAVE")
        self.assertIn("stt served by hub cloud", logs.output[-1])
        self.assertIn("ConnectError", logs.output[0])

    def test_a_hung_gvoice_falls_back(self):
        def hung(url):
            raise httpx.ReadTimeout("hung")

        self.local = hung
        self.assertEqual(self.run_it()[1], "hub cloud")
        self.assertEqual(len(self.gets), 1)

    def test_a_gvoice_error_falls_back(self):
        self.local = lambda url: answer(500, url)
        self.assertEqual(self.run_it()[1], "hub cloud")

    def test_one_error_answer_does_not_back_off_but_two_do(self):
        self.local = lambda url: answer(500, url)
        self.run_it()
        self.assertFalse(stt._local_down())
        self.run_it()
        self.assertTrue(stt._local_down())

    def test_the_timeout_grows_with_the_clip(self):
        import wave
        with wave.open(str(self.wav), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(16000)
            handle.writeframes(b"\0\0" * 16000 * 60)
        self.run_it()
        self.assertAlmostEqual(self.gets[0]["timeout"].read, stt.LOCAL_TIMEOUT_S + 6.0)

    def test_the_local_failure_is_logged_even_when_the_hub_fails(self):
        self.local = self.down
        self.hub = lambda url: answer(503, url)
        with self.assertLogs("diablo.stt", "WARNING") as logs, self.assertRaises(httpx.HTTPStatusError):
            self.run_it()
        self.assertIn("ConnectError", logs.output[0])

    def test_a_missing_token_falls_back(self):
        self.cfg["gvoice_token_path"] = str(Path(self.tmp.name) / "none")
        self.assertEqual(self.run_it()[1], "hub cloud")

    def test_after_a_failure_local_is_skipped_for_a_while(self):
        self.local = self.down
        self.run_it()
        self.run_it()
        self.assertEqual(len(self.gets), 1)
        self.assertEqual(len(self.posts), 2)

    def test_local_is_tried_again_after_the_backoff(self):
        self.local = self.down
        self.run_it()
        stt._down["until"] = time.monotonic() - 1
        self.local = lambda url: answer(200, url, {"text": "back"})
        self.assertEqual(self.run_it(), ("back", "local"))
        self.assertEqual(stt._down["fails"], 0)

    def test_busy_is_retried_on_local_and_does_not_back_off(self):
        codes = iter([409, 200])
        self.local = lambda url: answer(next(codes), url, {"text": "after dictation"})
        self.assertEqual(self.run_it(), ("after dictation", "local"))
        self.assertEqual(len(self.gets), 2)
        self.assertFalse(stt._local_down())

    def test_still_busy_falls_back_without_backing_off(self):
        self.local = lambda url: answer(409, url)
        self.assertEqual(self.run_it()[1], "hub cloud")
        self.assertEqual(len(self.gets), 3)
        self.assertFalse(stt._local_down())

    def test_without_fallback_a_failure_raises_and_the_hub_is_not_asked(self):
        self.local = self.down
        with self.assertRaises(httpx.ConnectError):
            self.run_it(fallback=False)
        with self.assertRaises(httpx.HTTPError):
            self.run_it(fallback=False)
        self.assertEqual(self.posts, [])
        self.assertEqual(len(self.gets), 1)

    def test_the_hub_failing_too_raises(self):
        self.local = self.down
        self.hub = lambda url: answer(503, url)
        with self.assertRaises(httpx.HTTPStatusError):
            self.run_it()

    def test_transcribe_file_keeps_returning_words(self):
        with mock.patch.object(httpx, "get", self.get):
            self.assertEqual(stt.transcribe_file(str(self.wav), self.cfg), "from the gpu")


if __name__ == "__main__":
    unittest.main()
