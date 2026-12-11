"""The hub's spoken sum-up of a reply too long to read aloud (hub/sumup.py)."""

import asyncio
import unittest
from unittest import mock

from hub import personas, sumup


class TestSumUp(unittest.TestCase):
    def test_haiku_gets_the_answer_and_what_was_said(self):
        seen = []

        async def ask(text):
            seen.append(text)
            return "**That ran long**, sir. Two things. Shall I read it all, or open the chat?"

        with mock.patch.object(sumup.quick(personas.DIABLO), "ask", side_effect=ask):
            found = asyncio.run(sumup.sum_up("The long answer.", "The first line."))
        self.assertEqual(found["say"], "That ran long, sir. Two things. Shall I read it all, or open the chat?")
        self.assertEqual(found["via"], "haiku")
        self.assertIn("The long answer.", seen[0])
        self.assertIn("Already said aloud:\nThe first line.", seen[0])

    def test_nothing_said_leaves_out_the_said_part(self):
        self.assertNotIn("Already said", sumup.prompt("The long answer."))

    def test_each_persona_has_her_own_voice(self):
        self.assertIn("Diablo", sumup.quick(personas.DIABLO).system)
        self.assertIn("Milim", sumup.quick(personas.MILIM).system)
        self.assertIs(sumup.quick(""), sumup.quick(personas.DIABLO))

    def test_a_failed_call_says_nothing_so_the_ears_cut_it(self):
        with mock.patch.object(sumup.quick(personas.DIABLO), "ask", side_effect=RuntimeError("claude is not installed")):
            self.assertEqual(asyncio.run(sumup.sum_up("The long answer."))["say"], "")

    def test_the_endpoint(self):
        import tempfile
        from pathlib import Path

        from fastapi.testclient import TestClient

        from hub import db, server

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db.init(str(Path(tmp.name) / "diablo.db"))
        server.app.dependency_overrides[server.require_token] = lambda: {"master": True}
        self.addCleanup(server.app.dependency_overrides.clear)

        async def ask(text):
            return "It ran long. Shall I read it all?"

        with mock.patch.object(sumup.quick(personas.MILIM), "ask", side_effect=ask):
            got = TestClient(server.app).post("/v1/voice/sum-up", json={"text": "Long.", "persona": personas.MILIM})
        self.assertEqual(got.json()["say"], "It ran long. Shall I read it all?")


if __name__ == "__main__":
    unittest.main()
