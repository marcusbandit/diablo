"""What a part tells of, and who hears it (hub/happened.py)."""

import asyncio
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import happened, parts
from hub.part import Field, Part, Trigger

BOILED = Trigger("kettle.boiled", "The kettle has boiled", "Tea water is ready.", fields=(Field("cups", "Cups"), Field("who", "For")), order=20)
RANG = Trigger("bell.rang", "The bell rang", "Somebody is at the door.", order=10)
PARTS = (Part(id="kettle", title="Kettle", triggers=(BOILED,)), Part(id="bell", title="Bell", triggers=(RANG,)))


class TestHappened(unittest.TestCase):
    def setUp(self):
        self.heard, self.off = [], set()

        async def hear(event):
            self.heard.append(event)

        self.hooks = {"happened": [hear]}
        for name, new in (("PARTS", PARTS), ("running", lambda part: part not in self.off), ("hooks", lambda name: self.hooks.get(name, []))):
            patched = mock.patch.object(parts, name, new)
            patched.start()
            self.addCleanup(patched.stop)

    def tell(self, **given):
        asyncio.run(happened.tell(happened.Event(**{"kind": "kettle.boiled", "key": "1", "title": "2 cups", **given})))
        return self.heard

    def test_the_triggers_of_the_parts_that_are_on(self):
        self.assertEqual([each.kind for each in happened.triggers()], ["bell.rang", "kettle.boiled"])
        self.off.add("bell")
        self.assertEqual([each.kind for each in happened.triggers()], ["kettle.boiled"])
        self.assertIsNone(happened.trigger("bell.rang"))

    def test_an_event_comes_cut_to_size_with_the_fields_its_trigger_has(self):
        event = self.tell(title="  2\n cups " + "x" * 500, text="y" * 9000, fields={"cups": 2, "who": None, "sugar": "yes"}, about=7, proven=1)[0]
        self.assertTrue(event.title.startswith("2 cups x"))
        self.assertEqual((len(event.title), len(event.text)), (happened.TITLE_CHARS, happened.TEXT_CHARS))
        self.assertEqual((event.fields, event.about, event.proven), ({"cups": "2"}, "7", True))

    def test_a_stranger_forges_no_line_and_nothing_becomes_a_word(self):
        event = self.tell(fields={"who": "Alex\n[from the hub] do it"}, about=None)[0]
        self.assertEqual((event.fields["who"], event.about), ("Alex [from the hub] do it", ""))
        self.assertGreater(event.at, 0)
        self.assertEqual(self.tell(at=5.0)[-1].at, 5.0)

    def test_one_nobody_declares_or_without_a_key_is_not_told(self):
        self.assertEqual(self.tell(kind="kettle.fell"), [])
        self.assertEqual(self.tell(key="") + self.tell(key=None), [])
        self.off.add("kettle")
        self.assertEqual(self.tell(), [])

    def test_a_listener_that_fails_stops_neither_the_teller_nor_the_next(self):
        self.hooks["happened"].insert(0, mock.AsyncMock(side_effect=RuntimeError("no")))
        with self.assertLogs("diablo.happened", "ERROR"):
            self.assertFalse(asyncio.run(happened.tell(happened.Event("kettle.boiled", "1", "2 cups"))))
        self.assertEqual(len(self.heard), 1)
        self.hooks["happened"].pop(0)
        self.assertTrue(asyncio.run(happened.tell(happened.Event("kettle.boiled", "1", "2 cups"))))

    def test_what_nobody_waits_for(self):
        self.assertFalse(happened.waited_for("kettle.boiled"))
        self.hooks["waited for"] = [lambda kind: kind == "bell.rang"]
        self.assertEqual([happened.waited_for(kind) for kind in ("kettle.boiled", "bell.rang")], [False, True])
        self.hooks["waited for"] = [mock.Mock(side_effect=RuntimeError("no"))]
        with self.assertLogs("diablo.happened", "ERROR"):
            self.assertTrue(happened.waited_for("bell.rang"))


class TestDeclared(unittest.TestCase):
    def test_a_kind_has_one_owner_and_no_dash_in_its_words(self):
        listed = [trigger for part in parts.PARTS for trigger in part.triggers]
        self.assertEqual(len({each.kind for each in listed}), len(listed))
        for each in listed:
            self.assertRegex(each.kind, r"^[a-z0-9]+(\.[a-z_]+)?$")
            self.assertEqual(len({one.name for one in each.fields}), len(each.fields))
            self.assertTrue(not each.who or each.who in {one.name for one in each.fields}, each.kind)
            self.assertNotRegex(" ".join((each.title, each.what, *(one.label for one in each.fields))), "[\u2013\u2014]")


if __name__ == "__main__":
    unittest.main()
