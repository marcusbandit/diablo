import asyncio
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_modules import HEADERS, ModuleCase

from hub import duty, threads
from hub.parts.phone import hooknames


def run(coro):
    return asyncio.run(coro)


def model(answer_for):
    calls = []

    async def ask(text):
        calls.append(text)
        rows = [line.split(" | ") for line in text.splitlines()[2:]]
        return json.dumps({row[0]: answer_for(row[2]) for row in rows})

    return ask, calls


HOOKS = [
    {"id": "activity|com.example.notes.ShareActivity", "kind": "activity", "name": ".ShareActivity",
     "lines": ["android.intent.action.SEND", "text/plain"]},
    {"id": "receiver|com.example.notes.BootReceiver", "kind": "receiver", "name": ".BootReceiver",
     "lines": ["android.intent.action.BOOT_COMPLETED"]},
    {"id": "shortcut|new", "kind": "shortcut", "name": "New note", "lines": []},
]


class NamesCase(ModuleCase):
    def setUp(self):
        super().setUp()
        hooknames._cache.clear()
        hooknames._running.clear()


class TestNaming(NamesCase):
    def test_each_hook_is_named_once_and_kept(self):
        ask, calls = model(lambda raw: f"plain {raw.lower()}")
        out = run(hooknames.name_app("com.example.notes", "Notes", HOOKS, ask=ask))
        self.assertEqual(len(calls), 1)
        self.assertEqual(out["missing"], 0)
        self.assertEqual(out["names"]["shortcut|new"], "Plain new note")
        self.assertEqual(out["names"]["receiver|com.example.notes.BootReceiver"], "Plain .bootreceiver")
        self.assertIn("App: Notes (com.example.notes)", calls[0])
        self.assertIn("android.intent.action.SEND; text/plain", calls[0])
        hooknames._cache.clear()
        again = run(hooknames.name_app("com.example.notes", "Notes", HOOKS, ask=ask))
        self.assertEqual(len(calls), 1)
        self.assertEqual(again["names"], out["names"])
        self.assertTrue(hooknames.path().exists())

    def test_only_new_hooks_go_to_the_model(self):
        ask, calls = model(lambda i: "Some name")
        run(hooknames.name_app("com.example.notes", "Notes", HOOKS[:2], ask=ask))
        out = run(hooknames.name_app("com.example.notes", "Notes", HOOKS, ask=ask))
        self.assertEqual(len(calls), 2)
        self.assertIn("1 | shortcut | New note", calls[1])
        self.assertNotIn("BootReceiver", calls[1])
        self.assertEqual(out["missing"], 0)

    def test_names_are_kept_per_package(self):
        ask, _ = model(lambda i: "Some name")
        run(hooknames.name_app("com.example.notes", "Notes", HOOKS, ask=ask))
        self.assertEqual(hooknames.names("com.example.other"), {})
        self.assertEqual(set(hooknames.names()), {"com.example.notes"})

    def test_a_big_app_is_named_in_chunks(self):
        many = [{"id": f"receiver|R{n}", "kind": "receiver", "name": f"R{n}", "lines": []} for n in range(hooknames.CHUNK + 5)]
        ask, calls = model(lambda i: "Some name")
        out = run(hooknames.name_app("com.example.big", "Big", many, ask=ask))
        self.assertEqual(len(calls), 2)
        self.assertEqual(out["missing"], 0)

    def test_a_failed_call_saves_nothing_and_says_what_is_missing(self):
        async def broken(_text):
            raise RuntimeError("no claude")

        out = run(hooknames.name_app("com.example.notes", "Notes", HOOKS, ask=broken))
        self.assertEqual((out["names"], out["missing"]), ({}, 3))
        self.assertFalse(hooknames.path().exists())

    def test_answers_outside_the_request_and_empty_names_are_dropped(self):
        async def ask(_text):
            return 'Sure: {" 3": "  \\"Write a new note.\\" ", "9": "Other", "1": "  ", "shortcut|new": "Wrong key"}'

        out = run(hooknames.name_app("com.example.notes", "Notes", HOOKS, ask=ask))
        self.assertEqual(out["names"], {"shortcut|new": "Write a new note"})
        self.assertEqual(out["missing"], 2)

    def test_the_standby_only_answers_what_it_has(self):
        ask, calls = model(lambda i: "Some name")
        with mock.patch.object(duty, "is_standby", return_value=True):
            out = run(hooknames.name_app("com.example.notes", "Notes", HOOKS, ask=ask))
        self.assertEqual(calls, [])
        self.assertEqual(out["missing"], 3)

    def test_two_requests_for_one_app_share_the_calls(self):
        calls = []

        async def ask(text):
            calls.append(text)
            await asyncio.sleep(0.05)
            return json.dumps({str(n): "Some name" for n in range(1, len(HOOKS) + 1)})

        async def both():
            return await asyncio.gather(hooknames.name_app("com.example.notes", "Notes", HOOKS, ask=ask),
                                        hooknames.name_app("com.example.notes", "Notes", HOOKS, ask=ask))

        first, second = run(both())
        self.assertEqual(len(calls), 1)
        self.assertEqual(first["names"], second["names"])


    def test_a_request_that_joins_a_run_names_its_own_new_hooks_after(self):
        calls = []

        async def ask(text):
            calls.append(text)
            await asyncio.sleep(0.05)
            rows = [line.split(" | ") for line in text.splitlines()[2:]]
            return json.dumps({row[0]: f"Name {row[2]}" for row in rows})

        async def both():
            first = asyncio.ensure_future(hooknames.name_app("com.example.notes", "Notes", HOOKS[:2], ask=ask))
            await asyncio.sleep(0.01)
            second = await hooknames.name_app("com.example.notes", "Notes", HOOKS, ask=ask)
            return await first, second

        _, second = run(both())
        self.assertEqual(len(calls), 2)
        self.assertIn("New note", calls[1])
        self.assertNotIn("BootReceiver", calls[1])
        self.assertEqual(second["missing"], 0)

    def test_a_huge_app_is_named_over_a_few_visits(self):
        many = [{"id": f"receiver|R{n}", "kind": "receiver", "name": f"R{n}", "lines": []} for n in range(hooknames.HOOKS_MAX + 10)]
        ask, calls = model(lambda raw: "Some name")
        first = run(hooknames.name_app("com.example.big", "Big", many, ask=ask))
        self.assertEqual(first["missing"], 10)
        hooknames._running.clear()
        second = run(hooknames.name_app("com.example.big", "Big", many, ask=ask))
        self.assertEqual(second["missing"], 0)
        self.assertIn("R805", calls[-1])

    def test_ids_are_kept_exactly_as_sent(self):
        odd = [{"id": "shortcut|two  spaces ", "kind": "shortcut", "name": "Odd", "lines": []}]
        ask, _ = model(lambda raw: "Some name")
        out = run(hooknames.name_app("com.example.notes", "Notes", odd, ask=ask))
        self.assertEqual(out["names"], {"shortcut|two  spaces ": "Some name"})

    def test_a_broken_names_file_reads_as_none(self):
        hooknames.path().parent.mkdir(parents=True, exist_ok=True)
        hooknames.path().write_text("[]")
        self.assertEqual(hooknames.names(), {})


class TestTidy(unittest.TestCase):
    def test_names_read_as_one_plain_line(self):
        self.assertEqual(hooknames.tidy("open a note \u2014 from a link."), "Open a note, from a link")
        self.assertEqual(hooknames.tidy("'Plays the next song'"), "Plays the next song")
        long = hooknames.tidy("word " * 40)
        self.assertLessEqual(len(long), hooknames.NAME_MAX)
        self.assertFalse(long.endswith(" "))

    def test_hooks_are_cleaned_and_capped(self):
        dirty = [{"id": "a", "kind": "weird", "lines": ["x" * 500, "", 3]}, {"id": "a"}, "nope", {"id": ""}, {"id": " "}, {"id": 4}]
        out = hooknames.clean_hooks(dirty)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["kind"], "activity")
        self.assertEqual(out[0]["name"], "a")
        self.assertEqual(len(out[0]["lines"][0]), hooknames.LINE_MAX)
        self.assertEqual(out[0]["lines"][1], "3")


class TestQuick(unittest.TestCase):
    def test_opus_at_medium_effort(self):
        argv = hooknames.quick().argv("claude")
        self.assertEqual(argv[argv.index("--model") + 1], "claude-opus-5-6")
        self.assertEqual(argv[argv.index("--effort") + 1], "medium")
        self.assertEqual(threads.Quick("x").argv("claude").count("--effort"), 1)


class TestApi(NamesCase):
    def test_post_names_and_get_them_back(self):
        ask, calls = model(lambda i: "Some name")
        with mock.patch.object(hooknames, "quick", return_value=mock.Mock(ask=ask)):
            response = self.client.post("/v1/phone/hooks/names", headers=HEADERS,
                                        json={"package": "com.example.notes", "label": "Notes", "hooks": HOOKS})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["missing"], 0)
        got = self.client.get("/v1/phone/hooks/names", headers=HEADERS).json()
        self.assertEqual(len(got["apps"]["com.example.notes"]), 3)
        one = self.client.get("/v1/phone/hooks/names?app=com.example.other", headers=HEADERS).json()
        self.assertEqual(one, {"apps": {"com.example.other": {}}})

    def test_bad_bodies_and_no_token(self):
        self.assertEqual(self.client.post("/v1/phone/hooks/names", headers=HEADERS, json={"hooks": []}).status_code, 400)
        self.assertEqual(self.client.post("/v1/phone/hooks/names", headers=HEADERS, json={"package": " ", "hooks": []}).status_code, 400)
        self.assertEqual(self.client.get("/v1/phone/hooks/names").status_code, 403)


if __name__ == "__main__":
    unittest.main()
