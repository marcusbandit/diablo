"""The last look at a reply (hub/replycheck.py): dashes go, a language he did not ask for is rewritten."""

import asyncio
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import cues, db, replycheck, sentences

EN, EM = chr(0x2013), chr(0x2014)
GERMAN = "Ich habe das Licht im Flur ausgemacht und die Tür ist jetzt zu."


class TestDashes(unittest.TestCase):
    def test_dashes_become_what_he_would_write(self):
        for text, want in ((f"It works {EM} mostly.", "It works, mostly."), (f"Done{EM}nearly.", "Done, nearly."), (f"From 9{EN}17 today", "From 9-17 today"),
                           (f"From 9 {EN} 17 today", "From 9-17 today"), (f"The Oslo{EN}Bergen line", "The Oslo-Bergen line"),
                           (f"{EN} one\n{EN} two", "- one\n- two"), (f"Yes, {EM} later", "Yes, later"), (f"That is all {EM}", "That is all"),
                           (f"| a | {EM} |", "| a | - |")):
            self.assertEqual(replycheck.undash(text), want)

    def test_code_quotes_and_links_keep_theirs(self):
        for text in (f"```\na {EM} b\n```", f"Run `a {EN} b` now", f'He wrote "soon {EM} maybe" there', f"> soon {EM} maybe", f"See https://example.com/a{EN}b now",
                     "A plain - hyphen, well-known"):
            self.assertEqual(replycheck.undash(text), text)

    def test_a_dash_beside_code_or_a_quote_leaves_its_space(self):
        for text, want in ((f"Run {EM} `ls` {EM} now", "Run, `ls`, now"), (f'He said {EM} "soon {EM} maybe"', f'He said, "soon {EM} maybe"'),
                           (f"Open https://example.com/a {EM} it is there", "Open https://example.com/a, it is there")):
            self.assertEqual(replycheck.undash(text), want)

    def test_a_draft_he_asked_for_keeps_its_own(self):
        text = f"Here it is {EM} short.\n\nIch bin nicht da {EM} das ist alles."
        self.assertEqual(replycheck.undash(text, keep_foreign=True), f"Here it is, short.\n\nIch bin nicht da {EM} das ist alles.")


class TestLanguage(unittest.TestCase):
    def test_a_reply_in_another_language_is_seen(self):
        for text, language in ((GERMAN, "de"), ("La lumière est dans le salon et je ne sais pas pourquoi elle est là.", "fr"),
                               ("La luz del salón está encendida y no sé por qué, señor.", "es"), ("Lampan är på och jag vet inte vad du vill ha nu.", "sv"),
                               ("Свет в коридоре выключен.", "ru"), ("我已经把走廊的灯关了。", "zh"), ("복도 불을 껐습니다, 주인님.", "ko")):
            self.assertEqual(replycheck.foreign(text), language, text)

    def test_his_languages_names_and_single_words_are_not(self):
        for text in ("The hallway light is off, sir.", "Lyset i gangen er slukket, og døren er lukket nu.", "Det er klaret. Jeg har slukket for det hele.",
                     "廊下の電気を消しました。", "了解", "Das Boot", "La vita è bella", "Der Untergang, then Das Leben der Anderen.", "Done.", "Ja.", "",
                     "I put on Les Amants de la Nuit by Jean de la Fontaine.", "Café de la Paix, Rue de la Paix",
                     f'The sign says "{GERMAN}" and that is German for the light being off.', f"```\n{GERMAN}\n```", "Ja, det kan du godt. Vil du have den i morgen?",
                     "Jeg har sat alarmen til klokken syv."):
            self.assertIsNone(replycheck.foreign(text), text)


class TestCheck(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db.init(str(Path(tmp.name) / "diablo.db"))
        self.asked = []

    def quick(self, answer):
        test = self

        class Quick:
            def __init__(self, system, **more):
                self.system = system

            async def ask(self, text):
                test.asked.append((self.system, text))
                if isinstance(answer, Exception):
                    raise answer
                return answer

        patch = mock.patch.object(replycheck.threads, "Quick", Quick)
        patch.start()
        self.addCleanup(patch.stop)

    def run_check(self, raw, held=None):
        async def go():
            check = replycheck.Check()
            lines = await check.lines(sentences.split(raw) if held is None else held, raw)
            return lines, await check.text(raw)

        return asyncio.run(go())

    def test_a_foreign_reply_is_rewritten_once_and_said_as_it_is_stored(self):
        self.quick("The hallway light is off. The door is shut now.")
        lines, text = self.run_check(GERMAN)
        self.assertEqual(lines, ["The hallway light is off.", "The door is shut now."])
        self.assertEqual(text, "The hallway light is off. The door is shut now.")
        self.assertEqual(len(self.asked), 1)
        self.assertIn("English", self.asked[0][0])
        self.assertEqual(sentences.unsaid(text, lines), "")

    def test_a_danish_line_gets_danish_back(self):
        db.add_message("voice", "user", "Er lyset i gangen slukket nu?", {})
        self.quick("Lyset er slukket.")
        self.run_check(GERMAN)
        self.assertIn("Danish", self.asked[0][0])

    def test_a_draft_he_asked_for_is_left_alone(self):
        db.add_message("voice", "user", "Write to my landlord in German that the light is off", {})
        self.quick("never")
        self.assertEqual(self.run_check(GERMAN)[1], GERMAN)
        self.assertEqual(self.asked, [])

    def test_a_plain_reply_asks_nobody_and_costs_nothing(self):
        self.quick("never")
        text = "The hallway light is off, sir. The door is shut, and the heating goes down at eleven. " * 4
        with mock.patch.object(replycheck.db, "messages_since", side_effect=AssertionError("no need to look")):
            started = time.perf_counter()
            lines, whole = self.run_check(text)
        self.assertLess(time.perf_counter() - started, 0.2)
        self.assertEqual((lines, whole, self.asked), (sentences.split(text), text, []))

    def test_dashes_go_from_what_is_said_and_shown_and_cues_stay(self):
        lines, text = self.run_check(f"[satisfied] It is off {EM} all of it.")
        self.assertEqual((lines, text), (["[satisfied] It is off, all of it."], "[satisfied] It is off, all of it."))
        self.assertEqual(asyncio.run(replycheck.whole(cues.read(f"[satisfied] Off {EM} all."))).expressive, "[satisfied] Off, all.")

    def test_a_rewrite_that_fails_lets_the_reply_through(self):
        self.quick(RuntimeError("no answer"))
        self.assertEqual(self.run_check(GERMAN)[1], GERMAN)

    def test_a_crash_lets_the_reply_through(self):
        with mock.patch.object(replycheck, "foreign", side_effect=RuntimeError("boom")):
            self.assertEqual(self.run_check("All is well."), (["All is well."], "All is well."))


if __name__ == "__main__":
    unittest.main()
