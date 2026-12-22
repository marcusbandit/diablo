"""The small decisions Jev makes where a model call used to be (#790): sure counts, unsure goes to Opus or does nothing."""

import asyncio
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import answers, db, jev, learn, models, settings, think
from hub.parts.practice import practice
from hub.parts.mail import mailbox
from hub.parts.workout import plainwords
from hub.jev import choose as real_choose

WORD = {"id": "x", "kind": answers.MEAN, "line": "みず", "reading": "みず", "meaning": "water", "accept": ["water"]}


def says(**picks):
    """A Jev answer: name=(choice, how sure)."""
    found = {"ms": 120}
    for name, (choice, sure) in picks.items():
        found.update({name: choice, f"{name}_confidence": sure})
    return found


class Hub(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))

    def jev(self, answer):
        calls = []

        def choose(state, questions, timeout=None, origin="jev"):
            calls.append({"state": state, "questions": questions, "timeout": timeout})
            return answer

        patch = mock.patch.object(jev, "choose", choose)
        patch.start()
        self.addCleanup(patch.stop)
        return calls


class TestChoose(Hub):
    def test_off_or_without_a_key_asks_nobody(self):
        with mock.patch.object(jev, "ask") as ask, mock.patch.object(jev, "_key", lambda: ""):
            self.assertIsNone(real_choose("x", {}))
            ask.assert_not_called()
        settings.set_setting("jev.enabled", "off")
        with mock.patch.object(jev, "ask") as ask, mock.patch.object(jev, "_key", lambda: "k"):
            self.assertIsNone(real_choose("x", {}))
            ask.assert_not_called()

    def test_a_choice_counts_only_when_sure(self):
        answer = says(kind=("yes", 0.7))
        self.assertEqual(jev.sure(answer, "kind", 0.7), "yes")
        self.assertEqual(jev.sure(answer, "kind", 0.71), "")
        self.assertEqual(jev.sure(answer, "other", 0.1), "")
        self.assertEqual(jev.sure(None, "kind", 0.1), "")


class TestPractice(Hub):
    def read(self, text, answer, opus=None, **more):
        calls = self.jev(answer)
        asked = []

        async def ask(prompt):
            asked.append(prompt)
            return json.dumps(opus or {"kind": "answer", "right": False, "say": ""})

        with mock.patch.object(practice, "_model", lambda *args: mock.Mock(ask=ask)):
            return asyncio.run(practice.decide(WORD, text, 0, **more)), calls, asked

    def test_a_sure_reading_needs_no_opus(self):
        found, calls, asked = self.read("the stuff you drink", says(kind=("answer", 0.9), right=("yes", 0.9)))
        self.assertEqual(found, {"kind": "answer", "right": True, "say": ""})
        self.assertEqual((len(calls), calls[0]["timeout"], asked), (1, practice.JEV_S, []))

    def test_unsure_of_either_goes_to_opus(self):
        for answer in (None, says(kind=("answer", 0.5), right=("yes", 0.9)), says(kind=("answer", 0.9), right=("yes", 0.5))):
            with self.subTest(answer=answer):
                found, _, asked = self.read("the stuff you drink", answer)
                self.assertFalse(found["right"])
                self.assertEqual(len(asked), 1)

    def test_what_needs_words_is_never_left_to_jev(self):
        opus = {"kind": "explain", "right": False, "say": "It is the everyday word for water."}
        found, _, asked = self.read("tell me more about this one", says(kind=("explain", 0.99), right=("no", 0.99)), opus)
        self.assertEqual((found["kind"], len(asked)), ("explain", 1))
        _, calls, asked = self.read("is that for tea too?", says(kind=("answer", 0.99), right=("yes", 0.99)), opus)
        self.assertEqual((calls, len(asked)), ([], 1))


class TestWords(Hub):
    def setUp(self):
        super().setUp()
        plainwords._cache.clear()

    def resolve(self, answer):
        calls, asked = self.jev(answer), []

        async def ask(text):
            asked.append(text)
            return json.dumps({"id": "calf raises", "name": "", "also": [], "sure": 0.8})

        with mock.patch.object(plainwords, "quick", lambda: mock.Mock(ask=ask)):
            return asyncio.run(plainwords.resolve("exercise", "that one where I bounce on my toes")), calls, asked

    def test_jev_picks_from_the_library(self):
        out, calls, asked = self.resolve(says(exercise=("calf raises", 0.9)))
        self.assertEqual((out["match"]["name"], out["by"], out["sure"], asked), ("Calf raises", "diablo", 0.9, []))
        self.assertIn(plainwords.NONE, calls[0]["questions"]["exercise"]["criteria"])

    def test_unsure_or_none_of_them_goes_to_opus(self):
        for answer in (None, says(exercise=("calf raises", 0.4)), says(exercise=(plainwords.NONE, 0.95))):
            with self.subTest(answer=answer):
                plainwords._cache.clear()
                out, _, asked = self.resolve(answer)
                self.assertEqual((out["match"]["id"], len(asked)), ("calf raises", 1))


class TestSkills(Hub):
    STEPS = ["Bash: open /srv/example/notes.txt", "Read: /srv/example/notes.txt", "Bash: ls"]

    def test_only_a_sure_no_ends_it(self):
        for answer, ends in ((says(worth=("once", 0.9)), True), (says(worth=("once", 0.6)), False), (says(worth=("yes", 0.9)), False), (None, False)):
            with self.subTest(answer=answer):
                self.jev(answer)
                self.assertEqual(learn.just_once("tidy the notes", self.STEPS), ends)

    def test_jev_never_sees_what_the_tools_were_given(self):
        calls = self.jev(None)
        learn.just_once("tidy the notes", self.STEPS)
        self.assertNotIn("/srv/example", calls[0]["state"])
        self.assertIn("Bash", calls[0]["state"])


class TestMail(Hub):
    def test_a_mail_goes_to_the_claude_cli_alone(self):
        ran = []

        def fake(argv, **kwargs):
            ran.append(argv)
            return subprocess.CompletedProcess(argv, 0, stdout=json.dumps({"structured_output": {"category": "other", "important": False, "summary": "x"}}), stderr="")

        calls = self.jev(says())
        with mock.patch.object(think.subprocess, "run", fake), mock.patch.object(think, "claude_bin", lambda: "claude"):
            verdict = mailbox.sort_mail("news@example.com", {"List-Id": "x"}, "An invented newsletter.", "plain")
        self.assertFalse(verdict["important"])
        self.assertEqual(calls, [])
        self.assertEqual([argv[argv.index("--model") + 1] for argv in ran], [models.current("opus")])

    def test_the_same_model_under_two_names_sorts_once(self):
        asked = []

        def answer(system, prompt, schema, model, effort, timeout=180):
            asked.append(model)
            return {"category": "money", "important": True, "summary": "x"}

        settings.set_setting("mail.model.default", "haiku")
        with mock.patch.object(think, "ask", answer):
            mailbox.sort_mail("news@example.com", {"list-id": "x"}, "An invented bill.", "plain")
            self.assertEqual(asked, [models.OPUS])
            settings.set_setting("mail.model.default", "claude-sonnet-5-5")
            mailbox.sort_mail("news@example.com", {"list-id": "x"}, "An invented bill.", "plain")
        self.assertEqual(asked[1:], ["claude-sonnet-5-5", "opus"])


if __name__ == "__main__":
    unittest.main()
