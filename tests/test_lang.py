import dataclasses
import random
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import answers, db, furigana, lang, parts, pronunciation, replycheck, romaji, saying, settings, stt
from hub.parts.practice import coach, japanese, language, practice, practice_words
from hub.lang import ja
from hub.parts.practice import grammar, store as practicestore

NOW = 1_800_000_000


class Store:
    def __init__(self, **values):
        self.values = dict(values)

    def get(self, key):
        return self.values.get(key, "")


class RegistryCase(unittest.TestCase):
    def test_japanese_is_registered_and_the_default(self):
        self.assertIn("ja", lang.codes())
        profile = lang.get("ja")
        self.assertIs(profile, ja.PROFILE)
        self.assertEqual((profile.name, profile.stt_code, profile.reading_aid), ("Japanese", "ja", "furigana"))
        self.assertFalse(profile.spaced)
        self.assertFalse(profile.romanized_ok)
        self.assertTrue(profile.scores_pronunciation)
        self.assertEqual(settings.DEFAULTS[language.SETTING], "ja")

    def test_unknown_codes_are_none(self):
        self.assertIsNone(lang.get("xx"))
        self.assertIsNone(lang.get(None))
        self.assertIs(lang.get(" JA "), ja.PROFILE)

    def test_active_reads_the_setting_and_falls_back_to_japanese(self):
        self.assertIs(language.active(Store(**{"practice.language": "ja"}).get), ja.PROFILE)
        self.assertIs(language.active(Store(**{"practice.language": "xx"}).get), ja.PROFILE)
        self.assertIs(language.active(Store().get), ja.PROFILE)

        def broken(key):
            raise RuntimeError("no database")

        self.assertIs(language.active(broken), ja.PROFILE)
        self.assertTrue(language.is_active("ja", Store().get))

    def test_the_core_asks_the_practice_part_and_falls_back_to_japanese(self):
        other = dataclasses.replace(ja.PROFILE, code="xx")
        with mock.patch.dict(lang.PROFILES, {"xx": other}):
            with mock.patch.object(settings, "get", lambda key: "xx" if key == "practice.language" else ""):
                self.assertIs(lang.active(), other)
            with mock.patch.object(parts, "PARTS", ()):
                self.assertIs(lang.active(), ja.PROFILE)
            with mock.patch.object(parts, "ask", side_effect=RuntimeError("no database")):
                self.assertIs(lang.active(), ja.PROFILE)

    def test_hooks_reach_the_japanese_modules(self):
        self.assertEqual(ja.PROFILE.levels(), japanese.LEVELS)
        self.assertEqual(ja.PROFILE.grammar(), grammar.POINTS)
        self.assertEqual(ja.PROFILE.romanize("すし"), romaji.from_kana("すし"))
        self.assertEqual(ja.PROFILE.romanized("sushi"), romaji.is_japanese("sushi"))
        self.assertEqual(ja.PROFILE.readings("hello"), [])
        self.assertEqual(ja.PROFILE.tokenize("hello"), [])


class ScriptCase(unittest.TestCase):
    SAMPLES = "あゟアヿㇰㇿ㐀䶿一鿿豈﫿ｦﾟ々"

    def test_one_regex_covers_every_japanese_character(self):
        for char in self.SAMPLES:
            self.assertTrue(ja.PROFILE.written(char), hex(ord(char)))
        for char in "aZ1 ,.!?가ЖΩ":
            self.assertFalse(ja.PROFILE.written(char), char)

    def test_the_run_takes_a_whole_stretch(self):
        self.assertEqual(ja.PROFILE.run.findall("say ありがとう now, 日本ㇰ"), ["ありがとう", "日本ㇰ"])

    def test_the_modules_share_it(self):
        for found in (furigana._JAPANESE, saying._JAPANESE, answers.SCRIPT):
            self.assertEqual(found, ja.PROFILE.script)
        self.assertIs(japanese._SCRIPT, ja.PROFILE.run)
        self.assertEqual(romaji._KANA, ja.CHARS)
        self.assertEqual(pronunciation._KANA, ja.CHARS)
        for char in self.SAMPLES:
            self.assertTrue(answers.SCRIPT_RUN.fullmatch(char), hex(ord(char)))
            self.assertTrue(japanese.has_japanese(char), hex(ord(char)))


class Database(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = str(Path(self.tmp.name) / "diablo.db")
        db.init(self.path)


class StorageCase(Database):
    def test_every_practice_table_has_a_lang_column_defaulting_to_japanese(self):
        for table in practicestore.PRACTICE_TABLES:
            columns = {row["name"]: row for row in db._conn.execute(f"PRAGMA table_info({table})")}
            self.assertIn("lang", columns, table)
            self.assertEqual(columns["lang"]["dflt_value"], "'ja'", table)

    def test_an_old_database_gets_the_column_and_keeps_its_rows(self):
        old = str(Path(self.tmp.name) / "old.db")
        conn = sqlite3.connect(old)
        conn.execute("CREATE TABLE japanese_words (word TEXT PRIMARY KEY, reading TEXT NOT NULL DEFAULT '', meaning TEXT NOT NULL DEFAULT '',"
                     " box INTEGER NOT NULL DEFAULT 0, due REAL NOT NULL, right_count INTEGER NOT NULL DEFAULT 0,"
                     " wrong_count INTEGER NOT NULL DEFAULT 0, last_right REAL, last_wrong REAL, added REAL NOT NULL)")
        conn.execute("INSERT INTO japanese_words (word, due, added) VALUES ('水', 1, 1)")
        conn.commit()
        conn.close()
        db.init(old)
        self.assertEqual([(row["word"], row["lang"]) for row in practicestore.japanese_words()], [("水", "ja")])
        keys = sorted((row["pk"], row["name"]) for row in db._conn.execute("PRAGMA table_info(japanese_words)") if row["pk"])
        self.assertEqual([name for _, name in keys], ["lang", "word"])
        db.init(old)
        self.assertEqual(len(practicestore.japanese_words()), 1)

    def test_one_spelling_in_two_languages_is_two_words(self):
        practicestore.japanese_try("水", "みず", "water", True, "heard", "heard", 3, NOW, NOW)
        practicestore.japanese_try("水", "shuǐ", "water", False, "heard", "heard", 0, NOW, NOW, lang="zh")
        ja_word, zh_word = practicestore.japanese_word("水"), practicestore.japanese_word("水", "zh")
        self.assertEqual((ja_word["right_count"], ja_word["wrong_count"]), (1, 0))
        self.assertEqual((zh_word["right_count"], zh_word["wrong_count"]), (0, 1))
        self.assertEqual(practicestore.japanese_card("水", "heard")["box"], 3)
        self.assertEqual(practicestore.japanese_card("水", "heard", "zh")["box"], 0)
        practicestore.japanese_settle(practicestore.japanese_words("zh"), practicestore.japanese_cards("zh"), {}, "practice.settled.test", "1", lang="zh")
        self.assertEqual(practicestore.japanese_card("水", "heard")["box"], 3)

    def test_a_try_is_kept_under_its_language(self):
        practicestore.japanese_try("水", "みず", "water", True, "heard", "heard", 1, NOW, NOW)
        practicestore.japanese_try("agua", "", "water", True, "heard", "heard", 1, NOW, NOW, lang="es")
        self.assertEqual([row["word"] for row in practicestore.japanese_words()], ["水"])
        self.assertEqual([row["word"] for row in practicestore.japanese_words("es")], ["agua"])
        self.assertEqual([row["word"] for row in practicestore.japanese_cards("es")], ["agua"])
        self.assertEqual([row["word"] for row in practicestore.japanese_recent(5)], ["水"])
        self.assertIsNone(practicestore.japanese_card("agua", "heard"))
        self.assertIsNone(practicestore.japanese_word("水", "es"))

    def test_grammar_and_said_are_kept_under_their_language(self):
        practicestore.japanese_grammar_add("は", "told", NOW)
        practicestore.japanese_grammar_add("el", "told", NOW, lang="es")
        self.assertEqual([row["point"] for row in practicestore.japanese_grammar()], ["は"])
        practicestore.japanese_said_add({"word": "水", "line": "水", "reading": "みず", "problem": "", "at": NOW, "right": 1})
        practicestore.japanese_said_add({"word": "agua", "line": "agua", "reading": "", "problem": "", "at": NOW, "right": 1}, lang="es")
        self.assertEqual([row["word"] for row in practicestore.japanese_said()], ["水"])
        self.assertEqual([row["word"] for row in practicestore.japanese_said("agua", lang="es")], ["agua"])

    def test_settle_never_touches_another_language(self):
        practicestore.japanese_try("agua", "", "water", True, "heard", "heard", 1, NOW, NOW, lang="es")
        coach.mark("水", True, "みず", "water", now=NOW)
        coach.mark("みず", True, now=NOW + 60)
        practicestore.japanese_settle([], [], {}, "practice.settled.test", "1", lang="ja")
        self.assertEqual(practicestore.japanese_words(), [])
        self.assertEqual([row["word"] for row in practicestore.japanese_words("es")], ["agua"])
        self.assertEqual([row["word"] for row in practicestore.japanese_cards("es")], ["agua"])
        self.assertEqual(len(practicestore.japanese_history("es")["tries"]), 1)

    def test_coach_settles_only_the_active_language(self):
        practicestore.japanese_try("agua", "", "water", True, "heard", "heard", 1, NOW, NOW, lang="es")
        coach.mark("水", True, "みず", "water", now=NOW)
        self.assertEqual(coach.language(), "ja")
        self.assertEqual([row["word"] for row in coach.words()], ["水"])
        self.assertEqual([row["word"] for row in practicestore.japanese_words("es")], ["agua"])


class GateCase(Database):
    def test_a_reply_in_the_practised_language_is_not_foreign(self):
        spanish = "Hola señor, ya está todo listo y la luz de la cocina está apagada ahora."
        self.assertEqual(replycheck.foreign(spanish, practised="ja"), "es")
        self.assertIsNone(replycheck.foreign(spanish, practised="es"))
        self.assertEqual(replycheck.foreign(spanish), "es")

    def test_romaji_is_spoken_as_kana_whatever_is_practised(self):
        none = str(Path(self.tmp.name) / "none.toml")
        on = pronunciation.spoken("arigatou gozaimasu, sir", path=none)
        with mock.patch.object(lang, "active", return_value=lang.Profile(code="es", name="Spanish", stt_code="es", chars="a-z")):
            other = pronunciation.spoken("arigatou gozaimasu, sir", path=none)
        self.assertEqual(on, other)


class SttCase(unittest.TestCase):
    def test_three_letter_codes_of_east_asian_languages(self):
        for code, short in (("jpn", "ja"), ("kor", "ko"), ("zho", "zh"), ("cmn", "zh"), ("eng", "en"), ("JPN", "ja")):
            self.assertEqual(stt._language(code), short, code)
        self.assertEqual(stt._language("klingon"), "en")
        self.assertEqual(stt._language(None), "en")


class PracticeBugCase(Database):
    def test_an_exhausted_first_level_still_gives_a_line(self):
        easiest = [item["line"] for item in practice_words.BANK if item["level"] == 0]
        self.assertTrue(easiest)
        found = practice._easiest(easiest, random.Random(1))
        self.assertIn(found["line"], easiest)
        fresh = practice._easiest(easiest[1:], random.Random(1))
        self.assertEqual(fresh["line"], easiest[0])

    def test_a_clip_weighed_after_the_session_ended_is_dropped(self):
        job = {"session": 4, "word": "水", "again": None}
        with mock.patch.object(practice, "_open", return_value=(5, {"status": "asking"})), \
                mock.patch.object(practicestore, "coach_session", return_value=None), \
                mock.patch.object(practice.accent_lesson, "due") as due:
            practice._weighed(job, [], {}, "", None, {}, NOW, random.Random(1))
            practice._weighed(job, [], {}, "wrong", None, {}, NOW, random.Random(1))
        due.assert_not_called()
