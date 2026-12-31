import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import db, devices, duty, furigana, server
from hub.parts.practice import coach, wordtap
from hub.parts.practice import pitch
from hub.parts.practice import store as practicestore

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
SUDACHI = importlib.util.find_spec("sudachipy") is not None and importlib.util.find_spec("sudachidict_core") is not None
RISE = [{"moras": [["て", 0], ["ん", 1], ["き", 1]], "drop": False}]


class Morpheme:
    def __init__(self, surface, kind, lemma=None, reading=None, normal=None, oov=False):
        self._surface, self._kind = surface, (tuple(kind) + ("*",) * 6)[:6]
        self._lemma = surface if lemma is None else lemma
        self._normal = self._lemma if normal is None else normal
        self._reading = surface if reading is None else reading
        self._oov, self._begin = oov, 0

    def surface(self):
        return self._surface

    def part_of_speech(self):
        return self._kind

    def dictionary_form(self):
        return self._lemma

    def normalized_form(self):
        return self._normal

    def reading_form(self):
        return self._reading

    def is_oov(self):
        return self._oov

    def begin(self):
        return self._begin

    def end(self):
        return self._begin + len(self._surface)


class Tokenizer:
    def __init__(self, morphemes):
        self.morphemes = morphemes

    def tokenize(self, text, mode):
        at = 0
        for morpheme in self.morphemes:
            morpheme._begin = at
            at += len(morpheme.surface())
        return list(self.morphemes)


def cut(text, morphemes):
    furigana._cut.cache_clear()
    with mock.patch.object(furigana, "_tokenizer", return_value=(Tokenizer(morphemes), None)):
        try:
            return furigana.words(text)
        finally:
            furigana._cut.cache_clear()


def plain(found):
    return [(word["at"], word["end"], word["surface"], word["lemma"], word["reading"], word["kind"]) for word in found]


class CutCase(unittest.TestCase):
    def test_a_verb_with_its_endings_is_one_word(self):
        found = cut("食べました", [Morpheme("食べ", ("動詞", "一般"), "食べる", "タベ"),
                                 Morpheme("まし", ("助動詞",), "ます", "マシ"), Morpheme("た", ("助動詞",), "た", "タ")])
        self.assertEqual(plain(found), [(0, 5, "食べました", "食べる", "たべました", "word")])

    def test_particles_and_marks_stand_alone(self):
        found = cut("天気はいい、", [Morpheme("天気", ("名詞", "普通名詞", "一般"), reading="テンキ"),
                                  Morpheme("は", ("助詞", "係助詞"), reading="ハ"),
                                  Morpheme("いい", ("形容詞", "非自立可能"), reading="イイ"),
                                  Morpheme("、", ("補助記号", "読点"))])
        self.assertEqual(plain(found), [(0, 2, "天気", "天気", "てんき", "word"), (2, 3, "は", "は", "は", "particle"),
                                        (3, 5, "いい", "いい", "いい", "word"), (5, 6, "、", "、", "", "mark")])

    def test_te_and_the_iru_after_it_join_the_verb(self):
        found = cut("勉強しています", [Morpheme("勉強", ("名詞", "普通名詞", "サ変可能"), reading="ベンキョウ"),
                                    Morpheme("し", ("動詞", "非自立可能"), "する", "シ", "為る"),
                                    Morpheme("て", ("助詞", "接続助詞"), reading="テ"),
                                    Morpheme("い", ("動詞", "非自立可能"), "いる", "イ", "居る"),
                                    Morpheme("ます", ("助動詞",), reading="マス")])
        self.assertEqual(plain(found), [(0, 7, "勉強しています", "勉強する", "べんきょうしています", "word")])

    def test_suffixes_and_counters_join_their_noun(self):
        found = cut("田中さんが3人", [Morpheme("田中", ("名詞", "固有名詞", "人名"), reading="タナカ"),
                                   Morpheme("さん", ("接尾辞", "名詞的"), reading="サン"),
                                   Morpheme("が", ("助詞", "格助詞"), reading="ガ"),
                                   Morpheme("3", ("名詞", "数詞"), reading="サン"),
                                   Morpheme("人", ("接尾辞", "名詞的"), reading="ニン")])
        self.assertEqual([word["surface"] for word in found], ["田中さん", "が", "3人"])

    def test_latin_and_digits_alone_get_no_entry(self):
        found = cut("Hello 世界 123", [Morpheme("Hello", ("名詞", "普通名詞"), reading="ハロー"),
                                      Morpheme(" ", ("空白",)), Morpheme("世界", ("名詞", "普通名詞"), reading="セカイ"),
                                      Morpheme(" ", ("空白",)), Morpheme("123", ("名詞", "数詞"), reading="イチニサン")])
        self.assertEqual(plain(found), [(6, 8, "世界", "世界", "せかい", "word")])

    def test_text_without_japanese_is_never_read(self):
        with mock.patch.object(furigana, "_tokenizer") as reader:
            self.assertEqual(furigana.words("Lights off, 123"), [])
        reader.assert_not_called()

    def test_no_reader_gives_nothing(self):
        with mock.patch.object(furigana, "available", return_value=False):
            self.assertEqual(furigana.words("天気"), [])

    def test_kana_unknowns_keep_their_surface_as_lemma(self):
        found = cut("ぴょこ", [Morpheme("ぴょこ", ("名詞", "普通名詞"), "x", "ピョコ", oov=True)])
        self.assertEqual(found[0]["lemma"], "ぴょこ")

    def test_readings_follow_the_overrides(self):
        found = cut("明日", [Morpheme("明日", ("名詞", "普通名詞"), reading="アス")])
        self.assertEqual(found[0]["reading"], "あした")


class OffsetCase(unittest.TestCase):
    def test_astral_characters_count_two(self):
        self.assertEqual(wordtap.units("😀天気"), [0, 2, 3, 4])

    def test_words_move_past_an_emoji(self):
        found = [{"at": 0, "end": 1, "surface": "😀", "lemma": "😀", "reading": "", "kind": "mark"},
                 {"at": 1, "end": 3, "surface": "天気", "lemma": "天気", "reading": "てんき", "kind": "word"}]
        with mock.patch.object(furigana, "words", return_value=found):
            out = wordtap.words("😀天気")
        self.assertEqual([(word["at"], word["end"]) for word in out], [(0, 2), (2, 4)])
        self.assertEqual(found[1]["at"], 1)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        for target in (server, devices, duty):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        self.client = TestClient(server.app)


class MeaningCase(Base):
    def test_his_own_word_comes_first(self):
        practicestore.japanese_try("天気", "てんき", "the weather today", True, coach.HEARD, coach.HEARD, 1, 0.0, 1.0)
        self.assertEqual(wordtap.meaning("天気", "天気"), "the weather today")

    def test_the_shipped_words_without_repeats(self):
        self.assertEqual(wordtap.meaning("天気", "天気"), "weather, the sky")

    def test_the_lemma_when_the_surface_is_unknown(self):
        self.assertEqual(wordtap.meaning("食べました", "食べる"), "to eat, eat, eating")

    def test_the_surface_before_the_lemma(self):
        bank = [{"word": "食べました", "reading": "たべました", "meaning": "ate"}, {"word": "食べる", "reading": "たべる", "meaning": "to eat"}]
        with mock.patch.object(coach, "BANK_WORDS", bank):
            self.assertEqual(wordtap.meaning("食べました", "食べる"), "ate")

    def test_only_the_written_word_matches(self):
        bank = [{"word": "雨", "reading": "あめ", "meaning": "rain"}]
        with mock.patch.object(coach, "BANK_WORDS", bank):
            self.assertIsNone(wordtap.meaning("飴", "飴"))
            self.assertIsNone(wordtap.meaning("あめ", "あめ"))

    def test_an_unknown_word_has_none(self):
        self.assertIsNone(wordtap.meaning("鬱陶しい", "鬱陶しい"))


class PitchCase(Base):
    def test_a_kept_contour_needs_no_work(self):
        with mock.patch.object(pitch, "of", return_value=RISE), mock.patch.object(pitch, "work") as work:
            self.assertEqual(wordtap.contour("天気", "てんき"), RISE)
        work.assert_not_called()

    def test_a_missing_one_is_worked_out_once(self):
        with mock.patch.object(pitch, "of", side_effect=[None, RISE]), mock.patch.object(pitch, "work") as work:
            self.assertEqual(wordtap.contour("天気", "てんき"), RISE)
        work.assert_called_once_with([["天気", "てんき"]])

    def test_a_word_without_a_pitch_has_none(self):
        with mock.patch.object(pitch, "of", return_value=None), mock.patch.object(pitch, "work") as work:
            self.assertIsNone(wordtap.contour("ぴょこ", "ぴょこ"))
        work.assert_called_once()

    def test_a_failure_has_none(self):
        with mock.patch.object(pitch, "of", return_value=None), \
                mock.patch.object(pitch, "work", side_effect=RuntimeError("no pyopenjtalk")):
            self.assertIsNone(wordtap.contour("天気", "てんき"))

    def test_a_standby_only_reads(self):
        with mock.patch.object(duty, "is_standby", return_value=True), \
                mock.patch.object(pitch, "of", return_value=None), mock.patch.object(pitch, "work") as work:
            self.assertIsNone(wordtap.contour("天気", "てんき"))
        work.assert_not_called()

    def test_no_reading_no_work(self):
        with mock.patch.object(pitch, "work") as work:
            self.assertIsNone(wordtap.contour("天気", ""))
        work.assert_not_called()


class WordsEndpointCase(Base):
    def test_each_text_gets_its_words(self):
        found = {"天気": [{"at": 0, "end": 2, "surface": "天気", "lemma": "天気", "reading": "てんき", "kind": "word"}]}
        with mock.patch.object(furigana, "available", return_value=True), \
                mock.patch.object(furigana, "words", side_effect=lambda text: found.get(text, [])):
            out = self.client.post("/v1/japanese/words", json={"texts": ["天気", "Lights off"]}, headers=HEADERS)
        self.assertEqual(out.status_code, 200)
        self.assertEqual(out.json(), {"ok": True, "words": [found["天気"], []]})

    def test_without_a_reader_ok_is_false(self):
        with mock.patch.object(furigana, "available", return_value=False):
            out = self.client.post("/v1/japanese/words", json={"texts": ["天気", "雨"]}, headers=HEADERS)
        self.assertEqual(out.json(), {"ok": False, "words": [[], []]})

    def test_it_never_looks_up_a_pitch_or_a_meaning(self):
        with mock.patch.object(furigana, "available", return_value=True), \
                mock.patch.object(furigana, "words", return_value=[]), \
                mock.patch.object(pitch, "work") as work, mock.patch.object(pitch, "of") as kept, \
                mock.patch.object(wordtap, "meaning") as meaning:
            self.client.post("/v1/japanese/words", json={"texts": ["天気"]}, headers=HEADERS)
        work.assert_not_called()
        kept.assert_not_called()
        meaning.assert_not_called()

    def test_too_many_texts_are_refused(self):
        out = self.client.post("/v1/japanese/words", json={"texts": ["x"] * (furigana.MAX_TEXTS + 1)}, headers=HEADERS)
        self.assertEqual(out.status_code, 400)

    def test_it_needs_the_token(self):
        self.assertEqual(self.client.post("/v1/japanese/words", json={"texts": []}).status_code, 403)
        self.assertEqual(self.client.post("/v1/japanese/word", json={"surface": "天気"}).status_code, 403)

    def test_an_active_standby_answers_both(self):
        with mock.patch.object(duty, "is_standby", return_value=True), \
                mock.patch.dict(duty.now, {"state": "active"}):
            self.assertTrue(duty.allowed("POST", "/v1/japanese/words"))
            self.assertTrue(duty.allowed("POST", "/v1/japanese/word"))


class WordEndpointCase(Base):
    def test_a_known_word(self):
        with mock.patch.object(pitch, "of", return_value=RISE), mock.patch.object(pitch, "work") as work:
            out = self.client.post("/v1/japanese/word", json={"surface": "天気", "reading": "テンキ", "lemma": "天気"},
                                   headers=HEADERS)
        self.assertEqual(out.status_code, 200)
        self.assertEqual(out.json(), {"surface": "天気", "reading": "てんき", "lemma": "天気", "meaning": "weather, the sky",
                                      "pitch": RISE, "practice": {"colour": "new", "days": 0, "need": 3}} | {key: out.json()[key] for key in ("examples", "audio", "slow")})
        self.assertGreaterEqual(len(out.json()["examples"]), 4)
        self.assertEqual(out.json()["examples"][0]["sentence"], "いい天気ですね")
        work.assert_not_called()

    def test_an_unknown_word_has_no_meaning_and_no_pitch(self):
        with mock.patch.object(pitch, "of", return_value=None), mock.patch.object(pitch, "work", return_value=1):
            out = self.client.post("/v1/japanese/word", json={"surface": "ぴょこ", "reading": "ぴょこ", "lemma": "ぴょこ"},
                                   headers=HEADERS)
        self.assertEqual(out.json(), {"surface": "ぴょこ", "reading": "ぴょこ", "lemma": "ぴょこ", "meaning": None, "pitch": None,
                                      "practice": None, "examples": [], "audio": "", "slow": ""})

    def test_each_part_is_cut(self):
        with mock.patch.object(pitch, "of", return_value=None), mock.patch.object(pitch, "work") as work:
            out = self.client.post("/v1/japanese/word", json={"surface": "あ" * 90, "reading": "い" * 90, "lemma": "う" * 90},
                                   headers=HEADERS).json()
        self.assertEqual([len(out[key]) for key in ("surface", "reading", "lemma")], [wordtap.LONGEST] * 3)
        work.assert_called_once_with([["あ" * wordtap.LONGEST, "い" * wordtap.LONGEST]])

    def test_it_writes_nothing(self):
        practicestore.japanese_try("天気", "てんき", "weather", True, coach.HEARD, coach.HEARD, 1, 0.0, 1.0)
        before = practicestore.japanese_history()
        with mock.patch.object(pitch, "of", return_value=None), mock.patch.object(pitch, "work", return_value=0), \
                mock.patch.object(coach, "mark") as marked, mock.patch.object(db, "set_setting") as setting:
            self.client.post("/v1/japanese/word", json={"surface": "天気", "reading": "てんき", "lemma": "天気"}, headers=HEADERS)
        self.assertEqual(practicestore.japanese_history(), before)
        marked.assert_not_called()
        setting.assert_not_called()


@unittest.skipUnless(SUDACHI, "sudachipy is not installed")
class SudachiCase(Base):
    def test_a_conjugated_verb_is_one_word(self):
        for text, lemma in (("食べました", "食べる"), ("食べて", "食べる"), ("行きたくない", "行く"), ("高かった", "高い")):
            found = furigana.words(text)
            self.assertEqual([(word["surface"], word["lemma"], word["kind"]) for word in found], [(text, lemma, "word")], text)

    def test_particles_and_marks(self):
        found = furigana.words("天気はいい、")
        self.assertEqual([(word["surface"], word["kind"]) for word in found][:2], [("天気", "word"), ("は", "particle")])
        self.assertEqual(found[-1], {"at": 5, "end": 6, "surface": "、", "lemma": "、", "reading": "", "kind": "mark"})
        self.assertEqual(found[0]["reading"], "てんき")

    def test_suffix_and_counter(self):
        self.assertEqual([word["surface"] for word in furigana.words("田中さん達が3人来た")], ["田中さん達", "が", "3人", "来た"])

    def test_an_emoji_moves_the_places_by_two(self):
        found = wordtap.words("😀天気")
        self.assertEqual([(word["at"], word["end"], word["surface"]) for word in found if word["kind"] == "word"], [(2, 4, "天気")])

    def test_words_cover_the_text_in_order(self):
        text = "😀私たちは東京に行きます！Hello 世界"
        found = wordtap.words(text)
        self.assertEqual([word["surface"] for word in found], ["😀", "私たち", "は", "東京", "に", "行きます", "！", "世界"])
        for before, after in zip(found, found[1:]):
            self.assertLessEqual(before["end"], after["at"])
        units = text.encode("utf-16-le")
        for word in found:
            self.assertEqual(units[word["at"] * 2:word["end"] * 2].decode("utf-16-le"), word["surface"])

    def test_the_endpoint(self):
        out = self.client.post("/v1/japanese/words", json={"texts": ["食べました", "Lights off"]}, headers=HEADERS).json()
        self.assertEqual(out, {"ok": True, "words": [[{"at": 0, "end": 5, "surface": "食べました", "lemma": "食べる",
                                                         "reading": "たべました", "kind": "word"}], []]})


if __name__ == "__main__":
    unittest.main()
