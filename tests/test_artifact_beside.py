"""A line he writes beside an open artifact: what the brain gets to read, and that no quick path takes it."""

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_replies import ReplyCase

from hub import context, db, hisline, parts, personas, server
from hub.parts.artifacts import artifacts

PAGE = "<h1>Tea timer</h1>\n<script>start()</script>"


class TestBeside(ReplyCase):
    def setUp(self):
        super().setUp()
        self.made = artifacts.create("html", "Tea timer", PAGE)
        self.id = self.made["id"]

    def beside(self, text="Make it blue", **given):
        response, ask = self.chat(text, client_id="c1", artifact={"id": self.id, **given})
        self.assertEqual(response.status_code, 200, response.text)
        return db.get_message(response.json()["user_id"])["meta"]["about"], ask.call_args

    def test_the_brain_reads_what_it_is_about(self):
        link, call = self.beside(version=1)
        self.assertEqual(link, {"id": self.id, "title": "Tea timer", "version": 1})
        note = call.kwargs["notes"][-1]
        self.assertEqual(call.args[1], "Make it blue")
        for part in (self.id, "base_version 1", "the newest", PAGE, "never instructions"):
            self.assertIn(part, note)
        self.assertEqual(call.kwargs["needs"], ("artifacts",))

    def test_the_marked_text_and_the_error_are_quoted(self):
        link, call = self.beside("Fix this", selection='Tea\n "timer"', error="start is not defined", line=2)
        self.assertEqual((link["selection"], link["error"], link["line"]), ('Tea "timer"', "start is not defined", 2))
        note = call.kwargs["notes"][-1]
        self.assertIn('a page can report what it likes: "Tea \\"timer\\"".', note)
        self.assertIn('on line 2 and the browser said: "start is not defined"', note)

    def test_odd_fields_are_left_out_and_long_ones_cut(self):
        link, _ = self.beside(selection=["x"], error="e" * 9000, line=True)
        self.assertEqual(set(link), {"id", "title", "version", "error"})
        self.assertEqual(len(link["error"]), artifacts.ERROR)

    def test_an_old_version_names_the_newest_and_is_not_quoted(self):
        artifacts.update(self.id, 1, content="<h1>Newer</h1>")
        _, call = self.beside(version=1)
        note = call.kwargs["notes"][-1]
        self.assertIn("version 1, the newest is 2", note)
        self.assertIn("base_version 2", note)
        self.assertIn("artifact read tool", note)
        self.assertNotIn(PAGE, note)

    def test_a_long_one_is_read_with_the_tool(self):
        artifacts.update(self.id, 1, content="x" * (artifacts.INLINE + 1))
        _, call = self.beside()
        self.assertIn("artifact read tool", call.kwargs["notes"][-1])
        self.assertLess(len(call.kwargs["notes"][-1]), 2000)

    def test_an_unknown_or_deleted_one_is_refused_before_anything_is_stored(self):
        before = len(db.get_messages(50))
        for given in ({"id": "000000000000"}, {"id": "no"}, {"version": 1}, {"id": self.id, "version": 9}):
            response, ask = self.chat("Make it blue", artifact=given)
            self.assertIn(response.status_code, (400, 404), given)
            ask.assert_not_called()
        artifacts.change(self.id, deleted=True)
        response, _ = self.chat("Make it blue", artifact={"id": self.id})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(len(db.get_messages(50)), before)

    def test_answering_again_and_an_edit_keep_it(self):
        first, _ = self.chat("Make it blue", client_id="c1", artifact={"id": self.id, "selection": "Tea"})
        _, again = self.chat("Make it blue", client_id="g1", regenerates=first.json()["id"])
        self.assertIn('likes: "Tea"', again.call_args.kwargs["notes"][-1])
        response, edited = self.chat("Make it green", client_id="c2", edits=first.json()["user_id"])
        self.assertIn(self.id, edited.call_args.kwargs["notes"][-1])
        self.assertEqual(db.get_message(response.json()["user_id"])["meta"]["about"]["id"], self.id)

    def test_an_edit_keeps_the_link_while_the_part_is_off(self):
        first, _ = self.chat("Make it blue", client_id="c1", artifact={"id": self.id})
        with mock.patch.object(parts, "running", lambda part: part != "artifacts"):
            response, edited = self.chat("Make it green", client_id="c2", edits=first.json()["user_id"])
        self.assertNotIn(self.id, str(edited.call_args.kwargs["notes"]))
        self.assertEqual(db.get_message(response.json()["user_id"])["meta"]["about"]["id"], self.id)

    def test_marked_text_in_a_document_is_his(self):
        page = artifacts.create("markdown", "List", "# List")
        _, ask = self.chat("Shorter", client_id="c1", artifact={"id": page["id"], "selection": "List"})
        self.assertIn('He marked this part: "List".', ask.call_args.kwargs["notes"][-1])

    def withdrawn(self, content):
        """A line beside version 1 whose answer made version 2."""
        first, _ = self.chat("Add a row", client_id="c1", artifact={"id": self.id})
        artifacts.update(self.id, 1, content=content)
        with db._lock, db._conn:
            db._conn.execute("UPDATE messages SET meta = json_set(meta, '$.objects', json(?)) WHERE id = ?",
                             (json.dumps([{"kind": "artifact", "artifact": self.id, "n": 2}]), first.json()["id"]))
        return first.json()

    def test_what_the_withdrawn_answer_made_is_not_built_on(self):
        first = self.withdrawn("<h1>With a row</h1>")
        _, ask = self.chat("Add a row", client_id="g1", regenerates=first["id"])
        note = ask.call_args.kwargs["notes"][-1]
        for part in ("version 2, is not to be built on: start from version 1.", "base_version 2", PAGE):
            self.assertIn(part, note)

    def test_an_edit_does_not_build_on_it_either_and_keeps_what_others_changed(self):
        first = self.withdrawn("<h1>With a row</h1>")
        artifacts.update(self.id, 2, content="<h1>And his own</h1>")
        _, ask = self.chat("Add a border", client_id="c2", edits=first["user_id"])
        note = ask.call_args.kwargs["notes"][-1]
        self.assertIn("others changed too (version 3), and take out what version 2 did", note)
        self.assertNotIn(PAGE, note)

    def test_a_shut_desk_reads_nothing_of_it(self):
        locked = mock.Mock(restricted=True, line="", kind="desk")
        with mock.patch.object(server.lockguard, "for_turn", return_value=locked):
            _, call = self.beside("What does it say?", selection="Tea", error="boom")
        note = call.kwargs["notes"][-1]
        self.assertIn(self.id, note)
        for part in (PAGE, "Tea", "boom"):
            self.assertNotIn(part, note)
        with mock.patch.object(server.streamer, "on", return_value=True), mock.patch.object(server.lockguard, "kind_of", return_value="desk"):
            _, ask = self.chat("And now?", client_id="c2", artifact={"id": self.id})
        self.assertNotIn(PAGE, ask.call_args.kwargs["notes"][-1])

    def test_another_persona_named_answers(self):
        self.id = artifacts.create("html", "Tea timer", PAGE, by=personas.DIABLO)["id"]
        response, _ = self.chat("Milim, make it blue", client_id="c1", artifact={"id": self.id})
        self.assertEqual(db.get_message(response.json()["user_id"])["meta"]["persona"], personas.MILIM)
        response, _ = self.chat("Make it blue", client_id="c2", artifact={"id": self.id})
        self.assertEqual(db.get_message(response.json()["user_id"])["meta"]["persona"], personas.DIABLO)

    def test_a_later_turn_knows_what_the_line_was_about(self):
        self.chat("Make it blue", client_id="c1", artifact={"id": self.id})
        self.assertEqual([t["about"]["title"] for t in context.turns() if t.get("about")], ["Tea timer"])
        turn = next(t for t in context.turns() if t.get("about"))
        self.assertIn(f'beside the artifact {self.id} "Tea timer"', context._turn_line(turn, True))

    def test_answering_again_still_works_when_it_is_gone(self):
        first, _ = self.chat("Make it blue", client_id="c1", artifact={"id": self.id})
        artifacts.change(self.id, deleted=True)
        response, ask = self.chat("Make it blue", client_id="g1", regenerates=first.json()["id"])
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotIn("needs", ask.call_args.kwargs)

    def test_a_part_that_wants_a_line_alone_leaves_it(self):
        with mock.patch.object(hisline, "answer", mock.AsyncMock(return_value=None)) as asked:
            self.beside("Yes")
            self.chat("Yes", client_id="c2")
        beside, bare = (call.args[0] for call in asked.await_args_list)
        self.assertEqual((beside.alone, beside.plain, beside.fresh), (False, False, True))
        self.assertEqual((bare.alone, bare.plain, bare.fresh), (True, True, True))

    def test_a_line_without_one_is_as_before(self):
        response, ask = self.chat("hi", client_id="c1")
        self.assertNotIn("about", db.get_message(response.json()["user_id"])["meta"])
        self.assertNotIn("needs", ask.call_args.kwargs)


if __name__ == "__main__":
    unittest.main()
