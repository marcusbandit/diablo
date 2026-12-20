"""His words as he says them, on the ears' side: voice/livewords.py and what record() hands it."""

import json
import queue
import socket
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from voice import livewords, timeline

BLOCK = np.full(1280, 0.1, dtype=np.float32)


class TestGrown(unittest.TestCase):
    def test_words_are_only_added(self):
        self.assertEqual(livewords.grown("", "turn"), "turn")
        self.assertEqual(livewords.grown("turn on", "turn on the lamp"), "turn on the lamp")

    def test_a_changed_mind_never_rewrites_what_is_shown(self):
        self.assertEqual(livewords.grown("turn on the", "turn off the lamp"), "turn on the lamp")
        self.assertEqual(livewords.grown("turn on the lamp", "turn on"), "turn on the lamp")

    def test_japanese_grows_by_the_letter(self):
        self.assertEqual(livewords.grown("水を", "水をください"), "水をください")
        self.assertEqual(livewords.grown("水を", "見ずください"), "水をください")


class Hub:
    """Takes the posts the way hubclient.live_words does."""

    def __init__(self, taken=True, fails=0):
        self.posts, self.taken, self.fails = [], taken, fails
        self.changed = threading.Condition()

    def __call__(self, cfg, client_id, text="", seq=0, persona="diablo", section="diablo", over=False, noise=False):
        with self.changed:
            if self.fails:
                self.fails -= 1
                raise OSError("away")
            self.posts.append({"id": client_id, "text": text, "seq": seq, "persona": persona, "section": section, "over": over, "noise": noise})
            self.changed.notify_all()
        return self.taken

    def until(self, test, seconds=5):
        with self.changed:
            return self.changed.wait_for(lambda: test(self.posts), seconds)


class LiveCase(unittest.TestCase):
    def live(self, hub, **more):
        ours, self.far = socket.socketpair()
        self.addCleanup(self.far.close)
        self.dialled = []

        def connect():
            self.dialled.append(True)
            return ours

        live = livewords.LiveWords({}, connect=connect, send=hub, **more)
        self.addCleanup(live.drop)
        return live

    def says(self, text, **more):
        try:
            self.far.sendall(json.dumps({"text": text, **more}).encode() + b"\n")
        except OSError:
            pass


class TestLiveWords(LiveCase):
    def test_the_words_go_out_as_they_grow_under_one_id(self):
        hub = Hub()
        live = self.live(hub, persona="milim")
        live.feed(BLOCK)
        self.says("turn")
        self.assertTrue(hub.until(lambda posts: posts))
        self.says("turn on")
        self.assertTrue(hub.until(lambda posts: posts[-1]["text"] == "turn on"))
        self.assertEqual({p["id"] for p in hub.posts}, {live.id})
        self.assertEqual({p["persona"] for p in hub.posts}, {"milim"})
        self.assertEqual([p["seq"] for p in hub.posts], sorted({p["seq"] for p in hub.posts}))

    def test_calling_the_other_one_by_name_moves_the_words_there(self):
        hub = Hub()
        live = self.live(hub)
        live.feed(BLOCK)
        self.says("Milim, turn on the lamp")
        self.assertTrue(hub.until(lambda posts: posts))
        self.assertEqual(hub.posts[-1]["persona"], "milim")

    def test_nothing_is_written_down_before_he_speaks(self):
        live = self.live(Hub())
        for _ in range(50):
            live.feed(BLOCK, speech=False, spoke=False)
        self.assertEqual(self.dialled, [])
        self.assertLessEqual(live._lead_n, (livewords.LEAD_S * livewords.RATE) + len(BLOCK))

    def test_nothing_is_sent_before_it_counts_as_talk(self):
        hub = Hub()
        live = self.live(hub)
        live.feed(BLOCK, spoke=False)
        self.says("uh")
        self.assertFalse(hub.until(lambda posts: posts, 0.3))
        live.feed(BLOCK, spoke=True)
        self.assertTrue(hub.until(lambda posts: posts))

    def test_a_turn_nothing_came_of_gives_the_hub_his_words_to_keep(self):
        hub = Hub()
        live = self.live(hub)
        live.feed(BLOCK)
        self.says("never")
        self.assertTrue(hub.until(lambda posts: posts))
        live.drop("Never mind.")
        self.assertTrue(hub.until(lambda posts: posts[-1]["over"]))
        self.assertEqual((hub.posts[-1]["text"], hub.posts[-1]["noise"]), ("Never mind.", False))

    def test_without_a_transcription_the_words_he_saw_are_kept(self):
        hub = Hub()
        live = self.live(hub)
        live.feed(BLOCK)
        self.says("never")
        self.assertTrue(hub.until(lambda posts: posts))
        live.drop()
        self.assertTrue(hub.until(lambda posts: posts[-1]["over"]))
        self.assertEqual(hub.posts[-1]["text"], "never")

    def test_words_the_reader_cannot_keep_up_with_stay_where_they_are(self):
        hub = Hub()
        live = self.live(hub)
        live.feed(BLOCK)
        self.says("so far")
        self.assertTrue(hub.until(lambda posts: posts))
        with mock.patch.object(live._blocks, "put_nowait", side_effect=queue.Full):
            live.feed(BLOCK)
        self.assertFalse(hub.until(lambda posts: posts[-1]["over"], 0.3))
        self.assertEqual(live.hand_over(), live.id)

    def test_words_handed_to_the_chat_are_left_alone(self):
        hub = Hub()
        live = self.live(hub)
        live.feed(BLOCK)
        self.says("turn on")
        self.assertTrue(hub.until(lambda posts: posts))
        self.assertEqual(live.hand_over(), live.id)
        live.drop()
        live.feed(BLOCK)
        self.says("turn on the lamp")
        self.assertFalse(hub.until(lambda posts: len(posts) > 1, 0.4))
        self.assertEqual(live.hand_over(), live.id)

    def test_they_say_they_still_stand_while_he_pauses(self):
        hub = Hub()
        with mock.patch.object(livewords, "BEAT_S", 0.05):
            live = self.live(hub)
            live.feed(BLOCK)
            self.says("turn on")
            self.assertTrue(hub.until(lambda posts: len(posts) >= 3))
        self.assertEqual({p["text"] for p in hub.posts}, {"turn on"})

    def test_a_hub_that_was_away_gets_the_newest_words(self):
        hub = Hub(fails=2)
        with mock.patch.object(livewords, "RETRY_S", 0.01):
            live = self.live(hub)
            live.feed(BLOCK)
            self.says("turn on")
            self.assertTrue(hub.until(lambda posts: posts))
        self.assertEqual(hub.posts[0]["text"], "turn on")

    def test_it_stops_when_the_hub_takes_no_more(self):
        hub = Hub(taken=False)
        live = self.live(hub)
        live.feed(BLOCK)
        self.says("turn")
        self.assertTrue(hub.until(lambda posts: posts))
        self.says("turn on")
        self.assertFalse(hub.until(lambda posts: len(posts) > 1, 0.4))

    def test_speech_control_shows_only_lines_for_him(self):
        hub = Hub()
        live = self.live(hub, shows=lambda text: text.startswith("Diablo"))
        live.feed(BLOCK)
        self.says("so then she said")
        self.assertFalse(hub.until(lambda posts: posts, 0.3))

    def test_a_revised_reading_replaces_the_words(self):
        hub = Hub()
        live = self.live(hub, coach=True)
        live.feed(BLOCK)
        self.says("I think you see", revise=True)
        self.assertTrue(hub.until(lambda posts: posts))
        self.says("I think よし", revise=True)
        self.assertTrue(hub.until(lambda posts: posts[-1]["text"] == "I think よし"))

    def test_coach_mode_is_asked_of_the_service(self):
        for more, asks in (({"coach": True, "said": "What is a かさ?"}, {"language": "coach", "said": "What is a かさ?"}), ({}, {"language": "auto"}),
                           ({"coach": True, "japanese": True}, {"language": "japanese", "without_coach": "ja", "said": ""})):
            live = self.live(Hub(), **more)
            live.feed(BLOCK)
            self.far.settimeout(5)
            self.assertEqual(json.loads(self.far.makefile("rb").readline()), asks)

    def test_without_the_service_nothing_happens(self):
        hub = Hub()

        def gone():
            raise FileNotFoundError

        live = livewords.LiveWords({}, connect=gone, send=hub)
        for _ in range(5):
            live.feed(BLOCK)
            time.sleep(0.01)
        live.drop()
        self.assertEqual(hub.posts, [])
        self.assertTrue(live.hand_over().startswith("ears-"))

    def test_a_turn_without_live_words_drops_nothing(self):
        timeline.Timeline().drop_live()


class TestServer(unittest.TestCase):
    def test_an_utterance_only_grows(self):
        from voice import livewords_server

        class Fake:
            said = iter(["turn", "turn on", "turn off the", "turn off the"])
            create_stream = mock.Mock
            is_ready = staticmethod(lambda stream: False)

            def get_result(self, stream):
                return next(self.said)

        heard = livewords_server.Utterance(Fake(), "ja")
        self.assertEqual([heard.hear(BLOCK) for _ in range(4)], ["turn", "turn on", "turn on the", None])
        heard.stream.set_option.assert_called_with("language", "ja")


class Loud:
    """A speech detector that takes any sound for speech."""

    def prob(self, chunk):
        return float(np.abs(chunk).max() > 0)


def said(seconds, level=0.1):
    return np.full(int(seconds * livewords.RATE), level, dtype=np.float32)


class TestCoach(unittest.TestCase):
    """Coach mode in the server: a phrase at a time, so Japanese inside English stays Japanese."""

    def phrases(self, *readings):
        from voice import livewords_server

        self.read = []
        left = list(readings)

        def decode(audio):
            self.read.append(len(audio) / livewords.RATE)
            return left.pop(0) if len(left) > 1 else left[0]

        return livewords_server.Phrases(decode, Loud())

    def test_japanese_between_english_phrases_gets_its_own_reading(self):
        heard = self.phrases(("<|en|>", "I think the word is"), ("<|ja|>", "よし。"), ("<|en|>", "which is fine."))
        for _ in range(3):
            heard.hear(said(0.35))
            heard.hear(said(0.5, 0.0))
        self.assertEqual(heard.text, "I think the word is よし。 which is fine.")
        self.assertEqual(len(self.read), 3)

    def test_the_open_phrase_may_change_and_the_closed_one_stays(self):
        heard = self.phrases(("<|ja|>", "ちょっと 待 って。"), ("<|en|>", "can you"), ("<|en|>", "Can we repeat"))
        heard.hear(said(0.35))
        self.assertEqual(heard.hear(said(0.5, 0.0)), "ちょっと待って。")
        self.assertEqual(heard.hear(said(0.45)), "ちょっと待って。 can you")
        self.assertEqual(heard.hear(said(0.45)), "ちょっと待って。 Can we repeat")

    def test_noise_and_other_languages_are_not_shown(self):
        heard = self.phrases(("<|zh|>", "呃，又是。"), ("<|en|>", "."))
        for _ in range(2):
            self.assertIsNone(heard.hear(said(0.35)))
            self.assertIsNone(heard.hear(said(0.5, 0.0)))

    def test_silence_is_never_read(self):
        heard = self.phrases(("<|en|>", "I."))
        self.assertIsNone(heard.hear(said(3.0, 0.0)))
        self.assertEqual(self.read, [])

    def test_talk_with_no_pause_is_cut_so_a_reading_stays_short(self):
        from voice import livewords_server

        heard = self.phrases(("<|en|>", "and on"))
        for _ in range(100):
            heard.hear(said(0.32))
        self.assertLessEqual(max(self.read), livewords_server.MAX_PHRASE_S + 0.1)

    def test_only_coach_mode_reads_with_the_coach_model(self):
        from voice import livewords_server

        recognizer, coached = mock.Mock(), object()
        server = livewords_server.Server(recognizer, lambda: coached)
        self.assertIs(server.utterance({"language": livewords.COACH}), coached)
        self.assertIsInstance(server.utterance({"language": "auto"}), livewords_server.Utterance)

    def test_without_the_coach_model_coach_mode_reads_as_any_other(self):
        from voice import livewords_server

        for asked, language in (({}, "auto"), ({"without_coach": "ja"}, "ja")):
            plain = livewords_server.Server(mock.Mock()).utterance({"language": livewords.COACH, **asked})
            plain.stream.set_option.assert_called_with("language", language)

    def test_lazy_models_load_only_when_used_and_reap_when_idle(self):
        from voice import livewords_server

        loaded = []
        now = [100.0]
        rec = mock.Mock()
        coached = object()
        srv = livewords_server.Server(
            livewords_server.Lazy(lambda: loaded.append("primary") or rec),
            coach=livewords_server.Lazy(lambda: loaded.append("coach") or (lambda: coached)),
            japanese=livewords_server.Lazy(lambda: loaded.append("ja") or None),
            idle=300.0,
            clock=lambda: now[0],
        )
        self.assertEqual(loaded, [])
        self.assertFalse(srv.has_models)
        self.assertFalse(srv.reap())
        srv._warm({})
        self.assertEqual(loaded, ["primary"])
        self.assertTrue(srv.has_models)
        srv.open = 1
        now[0] += 500.0
        self.assertFalse(srv.reap())
        srv.open = 0
        exited = []
        self.assertTrue(srv.reap(then=lambda: exited.append(True)))
        self.assertEqual(exited, [True])
        self.assertEqual(loaded, ["primary"])


if __name__ == "__main__":
    unittest.main()
