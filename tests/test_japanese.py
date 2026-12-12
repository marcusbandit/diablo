import asyncio
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import agent, charter, cues, db, intro, japanese, lockguard, mcp_server, personas

DAY = 86400
NOW = 1_800_000_000


class Store:
    def __init__(self, **values):
        self.values = dict(values)

    def get(self, key):
        return self.values.get(key, "")

    def put(self, key, value):
        self.values[key] = value


class Dice:
    def __init__(self, roll):
        self.roll = roll

    def random(self):
        return self.roll

    def choice(self, items):
        return items[0]

    def sample(self, items, count):
        return list(items[:count])


class TestLevel(unittest.TestCase):
    def test_it_starts_at_zero(self):
        self.assertEqual(japanese.level(Store().get, NOW), 0)

    def test_it_rises_slowly_with_time_and_stops_at_the_time_cap(self):
        store = Store(**{"japanese.level": "0@" + str(NOW)})
        self.assertEqual(japanese.level(store.get, NOW + 20 * DAY), 0)
        self.assertEqual(japanese.level(store.get, NOW + 22 * DAY), 1)
        self.assertEqual(japanese.level(store.get, NOW + 400 * DAY), japanese.TIME_CAP)

    def test_time_never_lowers_a_level_he_set_above_the_cap(self):
        store = Store(**{"japanese.level": "4@" + str(NOW)})
        self.assertEqual(japanese.level(store.get, NOW + 400 * DAY), 4)

    def test_his_own_japanese_raises_it_a_little_each_time(self):
        store = Store()
        for _ in range(7):
            japanese.note("arigatou Diablo", store.get, store.put, Dice(0.99), NOW)
        self.assertEqual(japanese.level(store.get, NOW), 1)
        self.assertAlmostEqual(japanese.raw_level(store.get, NOW), 7 * japanese.STEP, places=2)

    def test_a_plain_number_written_in_settings_sticks_and_restarts_the_clock(self):
        store = Store(**{"japanese.level": "1.9@" + str(NOW)})
        self.assertEqual(japanese.level(store.get, NOW + 60 * DAY), 2)
        store.put("japanese.level", "0")
        self.assertEqual(japanese.level(store.get, NOW + 60 * DAY), 0)
        japanese.note("hello", store.get, store.put, Dice(0.99), NOW + 60 * DAY)
        self.assertEqual(store.values["japanese.level"], f"0.00@{NOW + 60 * DAY}")
        self.assertEqual(japanese.level(store.get, NOW + 70 * DAY), 0)

    def test_the_standby_reads_and_never_writes(self):
        store = Store(**{"japanese.level": "1@" + str(NOW)})
        line = japanese.note("arigatou", store.get, None, Dice(0.99), NOW)
        self.assertIn("he used some Japanese himself", line)
        self.assertEqual(store.values, {"japanese.level": "1@" + str(NOW)})

    def test_it_never_passes_the_top(self):
        store = Store(**{"japanese.level": "4.95@" + str(NOW)})
        japanese.note("すごい", store.get, store.put, Dice(0.99), NOW)
        self.assertEqual(japanese.raw_level(store.get, NOW), 5.0)


class TestWords(unittest.TestCase):
    def test_script_and_romaji_count_as_japanese(self):
        self.assertEqual(japanese.words_in("ありがとう Diablo"), ["ありがとう"])
        self.assertEqual(japanese.words_in("Hai, turn on the lights"), ["はい"])
        self.assertIn("だいじょうぶ", japanese.words_in("daijoubu"))

    def test_a_lone_romaji_noun_inside_english_is_not_his_japanese(self):
        with mock.patch.object(japanese.settings, "get", lambda key: "hoshizora,wasureru" if key == "t3.environments" else ""):
            for line in ("build it on hoshizora", "is wasureru online", "set the lights to sakura",
                         "Kaguya-sama is a good show", "ask Milim about dinner"):
                self.assertEqual(japanese.words_in(line), [], line)

    def test_a_box_of_the_fleet_or_one_he_paired_is_not_his_japanese(self):
        line = "move the thread from hoshizora to wasureru"
        with mock.patch.object(japanese.settings, "get", lambda key: ""):
            with mock.patch.object(japanese.t3link, "load", lambda: {"hoshizora": {}, "wasureru": {}}), \
                    mock.patch.object(japanese.fleet, "boxes", lambda: []):
                self.assertEqual(japanese.words_in(line), [])
            with mock.patch.object(japanese.t3link, "load", dict), \
                    mock.patch.object(japanese.fleet, "hosts", lambda: ["hoshizora", "wasureru"]):
                self.assertEqual(japanese.words_in(line), [])

    def test_a_romaji_phrase_counts(self):
        self.assertEqual(japanese.words_in("sugoi desu ne"), ["すごい です ね"])
        self.assertEqual(japanese.words_in("ok, arigatou"), ["ありがとう"])

    def test_mail_and_scheduled_turns_are_not_his(self):
        self.assertFalse(japanese.his_turn("approved mail task"))
        self.assertFalse(japanese.his_turn("scheduled task"))
        self.assertTrue(japanese.his_turn("telegram"))
        self.assertTrue(japanese.his_turn("voice"))

    def test_english_is_not_japanese(self):
        for line in ("Can you set a timer for ten minutes", "I want to go to Kobe", "ok thanks"):
            self.assertEqual(japanese.words_in(line), [], line)


GREEN = [{"word": "はい", "reading": "はい", "meaning": "yes"}, {"word": "水", "reading": "みず", "meaning": "water"}]


class TestNote(unittest.TestCase):
    def test_most_turns_carry_no_japanese_at_level_zero(self):
        store = Store()
        self.assertEqual(japanese.note("turn on the lights", store.get, store.put, Dice(0.5), NOW), "")
        self.assertLess(japanese.CHANCES[0], 0.5)

    def test_a_lucky_turn_gets_a_place_and_single_words(self):
        store = Store()
        line = japanese.note("turn on the lights", store.get, store.put, Dice(0.0), NOW, green=GREEN)
        self.assertTrue(line.startswith("[japanese, level 0 of 5"))
        self.assertIn("at the start", line)
        self.assertIn("one word in the whole reply", line)
        self.assertIn("never a phrase or a sentence", line)

    def test_the_note_lists_the_green_words_and_english_when_none_fits(self):
        line = japanese.note("turn on the lights", Store().get, Store().put, Dice(0.0), NOW, green=GREEN)
        self.assertIn("The only Japanese words you may use are: はい (yes), 水 (water).", line)
        self.assertIn("when none of these fits, the whole reply is English", line)

    def test_without_a_green_word_the_reply_is_english_at_any_level(self):
        for level in range(japanese.MAX + 1):
            store = Store(**{"japanese.level": f"{level}@{NOW}"})
            self.assertEqual(japanese.note("turn on the lights", store.get, store.put, Dice(0.0), NOW), "")
            self.assertEqual(japanese.intro_line("turn on the lights", store.get, Dice(0.0), NOW), japanese.NO_JAPANESE)

    def test_places_vary(self):
        self.assertEqual(set(japanese.PLACES), {"at the start", "in the middle", "at the end"})

    def test_his_japanese_always_gets_an_answer_in_kind(self):
        store = Store()
        line = japanese.note("ohayou Diablo", store.get, store.put, Dice(0.99), NOW)
        self.assertIn("he used some Japanese himself", line)
        self.assertIn("Answer in kind", line)
        self.assertIn("The only Japanese words you may use are: おはよう.", line)
        line = japanese.note("ohayou Diablo", store.get, store.put, Dice(0.99), NOW, green=GREEN)
        self.assertIn("you may use are: おはよう, はい (yes), 水 (water).", line)

    def test_the_first_turn_starts_the_clock(self):
        store = Store()
        japanese.note("hello", store.get, store.put, Dice(0.99), NOW)
        self.assertEqual(store.values["japanese.level"], f"0.00@{NOW}")
        self.assertEqual(japanese.level(store.get, NOW + 30 * DAY), 1)

    def test_a_higher_level_asks_for_more(self):
        store = Store(**{"japanese.level": "3@" + str(NOW)})
        line = japanese.note("hello", store.get, store.put, Dice(0.0), NOW, green=GREEN)
        self.assertIn("level 3 of 5", line)
        self.assertIn("one short, simple sentence", line)
        self.assertGreater(japanese.CHANCES[3], japanese.CHANCES[0])

    def test_mix_off_stops_it(self):
        store = Store(**{"japanese.mix": "off"})
        self.assertEqual(japanese.note("arigatou", store.get, store.put, Dice(0.0), NOW), "")
        self.assertEqual(japanese.intro_line("arigatou", store.get, Dice(0.0), NOW), "")
        self.assertEqual(store.values, {"japanese.mix": "off"})

    def test_every_level_has_words_and_no_dashes(self):
        self.assertEqual(len(japanese.LEVELS), japanese.MAX + 1)
        self.assertEqual(len(japanese.CHANCES), japanese.MAX + 1)
        self.assertEqual(len(japanese.INTRO_CHANCES), japanese.MAX + 1)
        for text in japanese.LEVELS:
            self.assertNotIn("—", text)
            self.assertNotIn("–", text)
            self.assertFalse(japanese.has_japanese(text), "a level never names a word")


class TestIntro(unittest.TestCase):
    def test_now_and_then_the_intro_may_open_with_a_green_word_that_can_open_a_line(self):
        line = japanese.intro_line("add it", Store().get, Dice(0.0), NOW, green=GREEN)
        self.assertIn("one of these words and no other Japanese: はい,", line)
        self.assertNotIn("水", line)
        self.assertIn("kana or kanji", line)

    def test_most_intros_stay_english(self):
        self.assertEqual(japanese.intro_line("add it", Store().get, Dice(0.99), NOW, green=GREEN), "(No Japanese in this line.)")

    def test_his_japanese_lets_the_intro_answer_in_kind(self):
        line = japanese.intro_line("arigatou", Store().get, Dice(0.99), NOW)
        self.assertIn("He used some Japanese", line)
        self.assertIn("no other Japanese: ありがとう,", line)

    def test_japanese_he_has_not_learned_is_taken_out_of_the_intro(self):
        for line, text, left in (
            ("すぐに、 adding it now.", "add it", "Adding it now."),
            ("はい, adding it now.", "add it", "はい, adding it now."),
            ("はいすぐに, adding it now.", "add it", "Adding it now."),
            ("Adding it 了解.", "add it", ""),
            ("Adding it now.", "add it", "Adding it now."),
            ("みず, coming up.", "add it", "みず, coming up."),
            ("おはよう, checking the weather.", "ohayou, weather?", "おはよう, checking the weather."),
            ("Playing 星空 now.", "play 星空", "Playing 星空 now."),
            ("Cat is 猫.", "how do you say cat in Japanese", "Cat is 猫."),
            ("大丈夫, on it.", "daijoubu", "大丈夫, on it."),
            ("かしこまりました, finding a table.", "book a table at the Japanese restaurant", "Finding a table."),
            ("すぐに… playing it now.", "play it", "Playing it now."),
            ("時々, it happens.", "does it fail", "It happens."),
            ("Playing さくら now.", "play sakura", "Playing さくら now."),
        ):
            self.assertEqual(japanese.kept(line, text, GREEN), left, line)

    def test_a_question_about_japanese_may_be_answered_with_the_word(self):
        line = japanese.intro_line("how do you say cat in Japanese", Store().get, Dice(0.0), NOW, green=GREEN)
        self.assertEqual(line, japanese.ASKED)
        self.assertFalse(japanese.has_japanese(line))
        for text in ("how do you say cat in Japanese", "what does neko mean", "teach me a Japanese word"):
            line = japanese.note(text, Store().get, Store().put, Dice(0.99), NOW, green=GREEN)
            self.assertIn("say the words he asks for, with their meaning", line, text)
        for text in ("what does this error mean", "what do you mean", "what does that word mean for the build", "Japanese food tonight"):
            self.assertFalse(japanese.asks(text), text)
        self.assertEqual(japanese.note("order Japanese food", Store().get, Store().put, Dice(0.99), NOW, green=GREEN), "")

    def test_short_green_words_do_not_add_up_to_another(self):
        short = [{"word": "木", "reading": "き", "meaning": "tree"}, {"word": "手", "reading": "て", "meaning": "hand"}]
        self.assertEqual(japanese.kept("きて, I have it.", "show it", short), "I have it.")
        often = [{"word": "時々", "reading": "ときどき", "meaning": "sometimes"}]
        self.assertEqual(japanese.kept("時々, it happens.", "does it fail", often), "時々, it happens.")

    def test_his_own_title_may_be_japanese(self):
        line = "Of course, adding that now, ご主人様."
        self.assertEqual(japanese.kept(line, "add it", GREEN), "")
        with mock.patch.object(japanese.owner, "title", lambda: "ご主人様"):
            self.assertEqual(japanese.kept(line, "add it", GREEN), line)
            self.assertEqual(japanese.kept("Adding it, もちろん.", "add it", GREEN), "")

    def test_the_cue_a_line_opens_with_stays(self):
        line = japanese.kept(cues.read("[calm] すぐに, adding it now."), "add it", GREEN)
        self.assertEqual((line, cues.expressive(line)), ("Adding it now.", "[calm] Adding it now."))
        line = japanese.kept(cues.read("[calm] はい, adding it now."), "add it", GREEN)
        self.assertEqual((line, cues.expressive(line)), ("はい, adding it now.", "[calm] はい, adding it now."))

    def test_the_writer_is_held_to_it(self):
        async def ask(_):
            return "もちろん, adding it now."

        with mock.patch.object(intro, "quick", return_value=mock.Mock(ask=ask)), \
                mock.patch.object(intro.coach, "green_words", return_value=GREEN):
            self.assertEqual(asyncio.run(intro.write("add it", personas.DIABLO)), "Adding it now.")

    def test_the_intro_prompt_carries_the_note(self):
        prompt = intro.prompt("add it", personas.MILIM, sir=False, nihongo="(No Japanese in this line.)")
        self.assertIn("(No Japanese in this line.)", prompt)
        prompt = intro.prompt("add it", personas.DIABLO, sir=False, nihongo="")
        self.assertNotIn("Japanese", prompt)

    def test_the_intro_rules_keep_japanese_to_one_word(self):
        system = intro.quick(personas.DIABLO).system
        self.assertIn("one of the words it lists and no other", system)
        self.assertIn("never a Japanese sentence", system)

    def test_a_broken_level_never_breaks_the_intro(self):
        with mock.patch.object(japanese, "intro_line", side_effect=RuntimeError("x")):
            self.assertIn("His words: add it", intro.prompt("add it", personas.MILIM, sir=False))


class TestTool(unittest.TestCase):
    def test_it_reports_steps_and_sets(self):
        store = Store()
        self.assertTrue(japanese.tool({}, store.get, store.put, NOW).startswith("Japanese level 0 of 5"))
        self.assertTrue(japanese.tool({"step": "up"}, store.get, store.put, NOW).startswith("Japanese level 1 of 5"))
        self.assertTrue(japanese.tool({"step": "down"}, store.get, store.put, NOW).startswith("Japanese level 0 of 5"))
        self.assertTrue(japanese.tool({"step": "down"}, store.get, store.put, NOW).startswith("Japanese level 0 of 5"))
        self.assertTrue(japanese.tool({"level": 3}, store.get, store.put, NOW).startswith("Japanese level 3 of 5"))
        self.assertTrue(japanese.tool({"level": 9}, store.get, store.put, NOW).startswith("Japanese level 5 of 5"))
        self.assertEqual(japanese.tool({"level": "lots"}, store.get, store.put, NOW), "level must be a number from 0 to 5")
        self.assertEqual(japanese.tool({"step": "sideways"}, store.get, store.put, NOW), "step is up or down")
        for bad in ("nan", "inf", float("nan")):
            self.assertEqual(japanese.tool({"level": bad}, store.get, store.put, NOW), "level must be a number from 0 to 5")

    def test_step_up_drops_the_fraction(self):
        store = Store(**{"japanese.level": "1.6@" + str(NOW)})
        self.assertTrue(japanese.tool({"step": "up"}, store.get, store.put, NOW).startswith("Japanese level 2 of 5"))
        self.assertEqual(store.values["japanese.level"], f"2.00@{NOW}")

    def test_both_brains_reach_it_even_on_a_locked_desk(self):
        self.assertIn("japanese_level", [tool["function"]["name"] for tool in agent.TOOLS])
        self.assertIn("japanese_level", mcp_server.SHARED)
        self.assertIn("japanese_level", lockguard.SAFE_HOUSE)


class TestStored(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))

    def test_the_tool_writes_the_hub_settings(self):
        self.assertEqual(agent._call_tool("japanese_level", {"level": 2})[:22], "Japanese level 2 of 5:")
        self.assertEqual(japanese.level(), 2)
        self.assertEqual(agent._call_tool("japanese_level", {})[:22], "Japanese level 2 of 5:")


class TestCharter(unittest.TestCase):
    def test_both_charters_keep_japanese_simple_and_rare(self):
        for persona in personas.PERSONAS:
            text = charter.charter(persona) if hasattr(charter, "charter") else ""
            self.assertIn("learning Japanese from close to nothing", text)
            self.assertIn("[japanese] note", text)
            self.assertIn("japanese_level", text)
            self.assertIn("never a full sentence he cannot read", text)
            self.assertIn("at the start, in the middle or at the end", text)
            self.assertIn("only his green words", text)
            self.assertIn("how to say something, or what a word means", text)
            self.assertFalse(japanese.has_japanese(text[text.index("Robin is learning Japanese"):text.index("Once an order is done")]))
            self.assertNotIn("playful Japanese phrase", text)


if __name__ == "__main__":
    random.seed(0)
    unittest.main()
