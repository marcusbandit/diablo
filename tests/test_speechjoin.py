"""A language switch inside a line: the foreign word set into the line said whole, trimmed clips,
crossfades, and the cache of foreign clips."""

import array
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hub import romaji, speechjoin
from tests import fakevoice

RATE = speechjoin.RATE


def samples(pcm):
    out = array.array("h")
    out.frombytes(pcm)
    return out


def tone(seconds, level=4000):
    return level.to_bytes(2, "little", signed=True) * int(seconds * RATE)


def quiet(seconds):
    return bytes(2 * int(seconds * RATE))


def longest_hush(pcm, between):
    """Seconds of the longest run of silence between the first sample of one level and the next
    sample of another: (from_level, to_level)."""
    data = samples(pcm)
    a, b = between
    start = next(i for i, v in enumerate(data) if v == a)
    end = next(i for i in range(start, len(data)) if data[i] == b)
    best = run = 0
    for v in data[start:end]:
        run = run + 1 if abs(v) < 60 else 0
        best = max(best, run)
    return best / RATE


def fetcher(voice):
    def fetch(transcript, language):
        voice.sent.append({"language": language, "transcript": transcript})
        if language in voice.error:
            raise speechjoin.Refused(language)
        pcm, words = fakevoice.said(transcript, language)
        return pcm, (words if voice.timed else [])
    return fetch


class TestEdges(unittest.TestCase):
    def test_the_silence_at_each_end_is_measured(self):
        lead, tail = speechjoin.edges(quiet(0.11) + tone(0.3) + quiet(0.2))
        self.assertAlmostEqual(lead, 0.11, delta=0.006)
        self.assertAlmostEqual(tail, 0.2, delta=0.006)

    def test_a_trimmed_clip_keeps_a_short_margin(self):
        pcm, cut = speechjoin.trimmed(quiet(0.11) + tone(0.3) + quiet(0.2))
        lead, tail = speechjoin.edges(pcm)
        self.assertAlmostEqual(lead, speechjoin.KEEP_S, delta=0.006)
        self.assertAlmostEqual(tail, speechjoin.KEEP_S, delta=0.006)
        self.assertAlmostEqual(cut, 0.11 - speechjoin.KEEP_S, delta=0.006)

    def test_one_end_can_stay(self):
        pcm, cut = speechjoin.trimmed(quiet(0.1) + tone(0.3) + quiet(0.2), head=False)
        self.assertEqual(cut, 0.0)
        self.assertAlmostEqual(speechjoin.edges(pcm)[0], 0.1, delta=0.006)

    def test_a_silent_clip_is_left_whole(self):
        pcm = quiet(0.2)
        self.assertEqual(speechjoin.trimmed(pcm), (pcm, 0.0))


class TestJoined(unittest.TestCase):
    def test_parts_overlap_by_the_crossfade(self):
        pcm, starts = speechjoin.joined([tone(0.1, 4000), tone(0.1, 8000)])
        fade = int(speechjoin.FADE_S * RATE)
        self.assertEqual(len(pcm) // 2, 2 * int(0.1 * RATE) - fade)
        self.assertEqual(starts, [0.0, (int(0.1 * RATE) - fade) / RATE])
        middle = samples(pcm)[int(0.1 * RATE) - fade:int(0.1 * RATE)]
        self.assertTrue(all(4000 < v < 8000 for v in middle))
        self.assertEqual(list(middle), sorted(middle))

    def test_a_gap_is_silence_between_faded_edges(self):
        pcm, _ = speechjoin.joined([tone(0.1), tone(0.1)], gap=0.02)
        self.assertAlmostEqual(longest_hush(pcm, (4000, 4000)), 0.0, delta=0.001)
        data = samples(pcm)
        hush = max(len(run) for run in bytes(1 if v == 0 else 0 for v in data).split(b"\x00"))
        self.assertAlmostEqual(hush / RATE, 0.02, delta=0.002)


class TestStandIn(unittest.TestCase):
    def test_kana_is_spelled_in_romaji(self):
        self.assertEqual(romaji.from_kana("サクラ"), "sakura")
        self.assertEqual(romaji.from_kana("ヤマボックス"), "yamabokkusu")
        self.assertEqual(romaji.from_kana("マッチャ"), "matcha")
        self.assertEqual(romaji.from_kana("ラーメン"), "raamen")
        self.assertEqual(romaji.from_kana("すごい です ね。"), "sugoi desu ne.")

    def test_kanji_has_no_stand_in(self):
        self.assertIsNone(romaji.from_kana("東京"))
        self.assertIsNone(speechjoin.stand_in("東京"))

    def test_a_listed_latin_word_stands_for_itself(self):
        self.assertEqual(speechjoin.stand_in("Example Town"), "Example Town")

    def test_the_plan_puts_each_stand_in_on_its_words(self):
        runs = [("en", "The "), ("ja", "サクラ"), ("en", " thread will clear.")]
        self.assertEqual(speechjoin.plan(runs, "en"), ("The sakura thread will clear.", [(1, 2, 1)]))
        runs = [("en", "to "), ("da", "Example Town"), ("en", " now")]
        self.assertEqual(speechjoin.plan(runs, "en"), ("to Example Town now", [(1, 3, 1)]))

    def test_punctuation_beside_a_stand_in_goes_with_it(self):
        self.assertEqual(speechjoin.plan([("en", "On "), ("ja", "ヤマボックス"), ("en", ", now.")], "en"),
                         ("On yamabokkusu, now.", [(1, 2, 1)]))
        self.assertEqual(speechjoin.plan([("en", 'Ask "'), ("ja", "さくら"), ("en", '" now')], "en"),
                         ('Ask "sakura" now', [(1, 2, 1)]))
        self.assertEqual(speechjoin.plan([("ja", "すごい です ね"), ("en", ", sir")], "en"),
                         ("sugoi desu ne, sir", [(0, 3, 0)]))

    def test_a_word_glued_to_english_is_not_planned(self):
        self.assertIsNone(speechjoin.plan([("en", "It asks: "), ("ja", "サクラ"), ("en", "'s disk")], "en"))
        self.assertIsNone(speechjoin.plan([("en", "Off to "), ("ja", "東京"), ("en", " now")], "en"))


class TestSpeak(unittest.TestCase):
    RUNS = [("en", "The "), ("ja", "サクラ"), ("en", " thread will clear.")]

    def test_the_line_is_said_whole_with_the_word_set_in(self):
        voice = fakevoice.Voice()
        pcm, words = speechjoin.speak(self.RUNS, "en", fetcher(voice))
        self.assertEqual(sorted(voice.asked()), [("en", "The sakura thread will clear."), ("ja", "サクラ")])
        self.assertLess(longest_hush(pcm, (4000, 8000)), 0.035)
        self.assertLess(longest_hush(pcm, (8000, 4000)), 0.035)
        self.assertEqual([w for w, _, _ in words], ["The", "sakura", "thread", "will", "clear."])
        self.assertEqual([round(a, 3) for _, a, _ in words], sorted(round(a, 3) for _, a, _ in words))
        data = samples(pcm)
        first = next(i for i, v in enumerate(data) if v == 8000) / RATE
        self.assertAlmostEqual(words[1][1], first, delta=speechjoin.KEEP_S + 0.002)

    def test_the_english_never_takes_the_stand_in_along(self):
        voice = fakevoice.Voice()
        pcm, _ = speechjoin.speak(self.RUNS, "en", fetcher(voice))
        data = list(samples(pcm))
        levels = [v for i, v in enumerate(data) if v in (4000, 8000) and (i == 0 or data[i - 1] != v)]
        self.assertEqual(levels, [4000, 8000, 4000, 4000, 4000])

    def test_a_run_with_no_stand_in_is_joined_tightly(self):
        voice = fakevoice.Voice()
        runs = [("en", "Off to "), ("ja", "東京"), ("en", " now.")]
        pcm, words = speechjoin.speak(runs, "en", fetcher(voice))
        self.assertEqual(sorted(voice.asked()), [("en", "Off to"), ("en", "now."), ("ja", "東京")])
        limit = 2 * speechjoin.KEEP_S + speechjoin.GAP_S + 0.006
        self.assertLess(longest_hush(pcm, (4000, 8000)), limit)
        self.assertLess(longest_hush(pcm, (8000, 4000)), limit)
        self.assertEqual([w for w, _, _ in words], ["Off", "to", "東京", "now."])
        self.assertAlmostEqual(speechjoin.edges(pcm)[0], fakevoice.EDGE_S, delta=0.006)

    def test_without_word_times_the_runs_are_joined(self):
        voice = fakevoice.Voice(timed=False)
        speechjoin.speak(self.RUNS, "en", fetcher(voice))
        self.assertIn(("en", "The sakura thread will clear."), voice.asked())
        self.assertIn(("en", "The"), voice.asked())
        self.assertIn(("en", "thread will clear."), voice.asked())

    def test_a_refused_word_keeps_the_stand_in_said_in_english(self):
        voice = fakevoice.Voice(error={"ja"})
        pcm, words = speechjoin.speak(self.RUNS, "en", fetcher(voice))
        self.assertEqual(pcm, fakevoice.said("The sakura thread will clear.", "en")[0])
        self.assertEqual([w for w, _, _ in words], ["The", "sakura", "thread", "will", "clear."])

    def test_a_foreign_clip_that_fails_keeps_the_stand_in(self):
        voice = fakevoice.Voice()
        fetch = fetcher(voice)

        def failing(transcript, language):
            if language == "ja":
                raise RuntimeError("the voice is down")
            return fetch(transcript, language)

        pcm, _ = speechjoin.speak(self.RUNS, "en", failing)
        self.assertEqual(pcm, fakevoice.said("The sakura thread will clear.", "en")[0])

    def test_a_name_before_a_comma_is_set_into_the_line(self):
        voice = fakevoice.Voice()
        pcm, words = speechjoin.speak([("en", "On "), ("ja", "サクラ"), ("en", ", now.")], "en", fetcher(voice))
        self.assertEqual(sorted(voice.asked()), [("en", "On sakura, now."), ("ja", "サクラ")])
        self.assertEqual([w for w, _, _ in words], ["On", "sakura,", "now."])

    def test_a_refused_lone_word_is_said_in_the_reply_language(self):
        voice = fakevoice.Voice(error={"ja"})
        speechjoin.speak([("ja", "サクラ")], "en", fetcher(voice))
        self.assertEqual(voice.asked(), [("ja", "サクラ"), ("en", "サクラ")])


class TestClips(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "clips"

    def test_a_word_said_before_is_not_asked_for_again(self):
        cache = speechjoin.Clips(self.root)
        voice = fakevoice.Voice()
        first = speechjoin.speak(TestSpeak.RUNS, "en", fetcher(voice), voice=["v1"], cache=cache)
        second = speechjoin.speak(TestSpeak.RUNS, "en", fetcher(voice), voice=["v1"], cache=cache)
        self.assertEqual([t for _, t in voice.asked()].count("サクラ"), 1)
        self.assertEqual(first, second)
        speechjoin.speak(TestSpeak.RUNS, "en", fetcher(voice), voice=["v2"], cache=cache)
        self.assertEqual([t for _, t in voice.asked()].count("サクラ"), 2)

    def test_the_cached_clip_is_trimmed(self):
        cache = speechjoin.Clips(self.root)
        speechjoin.speak(TestSpeak.RUNS, "en", fetcher(fakevoice.Voice()), voice=["v1"], cache=cache)
        pcm, words = cache.get(speechjoin.Clips.key("サクラ", "ja", ["v1"]))
        self.assertAlmostEqual(speechjoin.edges(pcm)[0], speechjoin.KEEP_S, delta=0.006)
        self.assertEqual(words[0][0], "サクラ")

    def test_long_runs_are_not_kept(self):
        cache = speechjoin.Clips(self.root)
        long_run = "す" * (speechjoin.CACHE_CHARS + 1)
        speechjoin.speak([("en", "say "), ("ja", long_run)], "en", fetcher(fakevoice.Voice()), voice=["v"],
                         cache=cache)
        self.assertFalse(list(self.root.glob("*.pcm")) if self.root.exists() else [])

    def test_the_oldest_used_go_past_the_cap(self):
        cache = speechjoin.Clips(self.root, cap=4500)
        for index, name in enumerate("abcd"):
            cache.put(name, b"\x01\x00" * 500, [])
            os.utime(self.root / f"{name}.pcm", (1000 + index, 1000 + index))
        cache.get("a")
        cache.put("e", b"\x01\x00" * 500, [])
        self.assertEqual(sorted(p.stem for p in self.root.glob("*.pcm")), ["a", "d", "e"])
        self.assertEqual(sorted(p.stem for p in self.root.glob("*.json")), ["a", "d", "e"])

    def test_a_broken_entry_is_a_miss(self):
        cache = speechjoin.Clips(self.root)
        self.root.mkdir(parents=True)
        (self.root / "x.pcm").write_bytes(b"\x00\x00")
        (self.root / "x.json").write_text("{not json", encoding="utf-8")
        self.assertIsNone(cache.get("x"))

    def test_the_setting_turns_it_off_or_moves_it(self):
        with mock.patch.dict(os.environ, {"DIABLO_SPEECH_CACHE": "off"}):
            self.assertIsNone(speechjoin.clips())
        with mock.patch.dict(os.environ, {"DIABLO_SPEECH_CACHE": str(self.root)}):
            self.assertEqual(speechjoin.clips().root, self.root)
        with mock.patch.dict(os.environ, {"DIABLO_SPEECH_CACHE": "~/speech-clips-test"}):
            self.assertEqual(speechjoin.clips().root, Path.home() / "speech-clips-test")


if __name__ == "__main__":
    unittest.main()
