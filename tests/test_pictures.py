"""Pictures and videos (hub/parts/pictures, docs/pictures.md), against a provider that is only made up here: nothing is ever made for real."""

import base64
import json
import struct
import sys
import tempfile
import time
import unittest
import zlib
from pathlib import Path
from unittest import mock

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

from hub import changes, chatapps, components, db, deliver, devices, files, gate, parts, questions, sections, server, session, settings, settingsinfo, toolcall, usage
from hub.parts.artifacts import artifacts, media
from hub.parts.pictures import catalog, making, providers, safety, store, tool

REAL_COMPONENTS = True
PNG = b"\x89PNG\r\n\x1a\n"
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"video" * 40
CLEAR = {"people": False, "changes_person": False, "sexual": False}


def png(shade, width=16, height=16):
    def chunk(name, data):
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
    rows = b"".join(b"\0" + bytes([shade]) * 3 * width for _ in range(height))
    return PNG + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


class Provider:
    """OpenRouter and Gemini as far as this part knows them."""

    def __init__(self):
        self.asked, self.next, self.videos, self.shade = [], [], {}, 0

    def __call__(self, request):
        body = json.loads(request.content) if request.content else None
        self.asked.append((request.method, str(request.url), dict(request.headers), body))
        if self.next:
            found = self.next.pop(0)
            if isinstance(found, Exception):
                raise found
            return found
        path = request.url.path
        self.shade += 20
        if path.endswith("/images"):
            return httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(png(self.shade)).decode()}], "usage": {"cost": 0.04}})
        if path.endswith("/interactions"):
            return httpx.Response(200, json={"steps": [{"type": "thought", "content": [{"type": "text", "text": "hm"}]}, {"type": "model_output", "content": [
                {"type": "image", "mime_type": "image/png", "data": base64.b64encode(png(self.shade)).decode()}]}]})
        if request.method == "POST":
            return httpx.Response(202, json={"id": "job1", "polling_url": "https://openrouter.ai/api/v1/videos/job1", "status": "pending"})
        if path.endswith("/content"):
            return httpx.Response(200, content=MP4)
        return httpx.Response(200, json=self.videos)


DONE = {"status": "completed", "unsigned_urls": ["https://openrouter.ai/api/v1/videos/job1/content?index=0"], "usage": {"cost": 0.36}}


# The hub's own token, a device of his, and one that somebody paired with that token and he has not approved.
CALLERS = {"hub-token": {"master": True}, "his": {"master": False, "device": {"id": 1, "name": "laptop", "waits": None}},
           "phone": {"master": False, "device": {"id": 3, "name": "a phone", "waits": None}},
           "waiting": {"master": False, "device": {"id": 2, "name": "a browser", "waits": 1.0}}}


class Case(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.dict("os.environ", {"DIABLO_HUB_FILES": str(folder / "files")}))
        db.init(str(folder / "hub.db"))
        components.forget()
        self.addCleanup(components.forget)
        self.enterContext(mock.patch.object(devices, "authorized", CALLERS.get))
        self.provider = Provider()
        self.enterContext(mock.patch.object(providers, "client", lambda timeout: httpx.Client(transport=httpx.MockTransport(self.provider))))
        self.looks = []
        self.seen = dict(CLEAR)
        self.enterContext(mock.patch.object(safety, "ask", self.look))
        self.client = TestClient(server.app)
        settings.set_setting("provider.openrouter.api_key", "a-key")
        settings.set_setting("pictures.use", "on")
        components.forget()

    def look(self, content):
        self.looks.append(content)
        if isinstance(self.seen, Exception):
            raise self.seen
        found = self.seen.pop(0) if isinstance(self.seen, list) else self.seen
        if isinstance(found, BaseException):
            raise found
        return f"Here: {json.dumps(found)}"

    def call(self, method, path, status=200, token="his", **body):
        found = self.client.request(method, path, headers={"X-Diablo-Token": token}, **({"json": body} if method != "GET" else {}))
        self.assertEqual(found.status_code, status, found.text)
        return found.json()

    def tool(self, name, conv="main", turn="", **arguments):
        return toolcall.run(name, arguments, toolcall.Call(brain="api", conv=conv, turn=turn))

    def fox(self, **more):
        said = self.tool("picture_make", **{"prompt": "A fox in the snow", "title": "Fox", **more})
        self.assertIn("made artifact", said)
        return said.split()[2].strip(",")

    def photo(self):
        return files.save(png(200), "me.png", "image/png")["id"]

    def jobs(self):
        return [(row["kind"], row["state"], row["cost"]) for row in store.recent()]


class TurningItOn(Case):
    def test_off_until_he_turns_it_on_with_the_price_in_sight(self):
        settings.set_setting("pictures.use", "off")
        components.forget()
        self.assertNotIn("picture_make", [each.name for each in toolcall.offered("session")])
        self.assertIn("Pictures page", self.tool("picture_make", prompt="A fox", title="Fox"))
        page = self.call("GET", "/v1/pictures")
        self.assertFalse(page["on"])
        self.assertEqual([(m["name"], m["price"]) for m in page["models"] if m["id"] == page["model"]], [("Nano Banana 3", 0.0336)])
        self.assertNotIn("a-key", json.dumps(page))
        self.assertTrue(self.call("PUT", "/v1/pictures", on=True)["on"])
        self.assertIn("picture_make", [each.name for each in toolcall.offered("session")])
        self.assertEqual(self.provider.asked, [])

    def test_only_a_device_of_his_turns_it_on_or_raises_the_limit(self):
        for body in ({"on": True}, {"day_cap": 50}, {"on": False, "day_cap": 50}, {"model": "openrouter:google/gemini-3-pro-image"}):
            for token in ("hub-token", "waiting"):
                self.call("PUT", "/v1/pictures", 403, token=token, **body)
        for path, body in (("/v1/settings/pictures.day_cap", {"value": "50"}), ("/v1/settings-info/pictures.day_cap", {"value": "50"})):
            for token in ("hub-token", "waiting"):
                self.assertEqual(self.client.put(path, headers={"X-Diablo-Token": token}, json=body).status_code, 403, path)
        self.assertFalse(self.call("PUT", "/v1/pictures", token="hub-token", on=False)["on"])

    def test_without_a_key_it_stays_off(self):
        settings.set_setting("provider.openrouter.api_key", "")
        settings.set_setting("pictures.use", "off")
        self.call("PUT", "/v1/pictures", 409, on=True)
        settings.set_setting("provider.gemini.api_key", "g-key")
        self.assertEqual(self.call("PUT", "/v1/pictures", on=True)["model"], "gemini:gemini-nano-banana-3")

    def test_the_models_are_settings_with_their_price_and_need_a_key(self):
        row = next(each for each in settingsinfo.described()["settings"] if each["key"] == "pictures.model")
        ready = {option["value"]: option["ready"] for option in row["options"]}
        self.assertTrue(ready["openrouter:google/gemini-nano-banana-3"])
        self.assertFalse(ready["gemini:gemini-nano-banana-3"])
        self.assertTrue(all("$" in option["label"] for option in row["options"]))
        self.call("PUT", "/v1/pictures", 409, model="gemini:gemini-nano-banana-3")
        self.call("PUT", "/v1/pictures", 400, model="openrouter:somebody/else")
        self.call("PUT", "/v1/pictures", 400, day_cap=-1)
        self.assertEqual(self.call("PUT", "/v1/pictures", model="openrouter:bytedance-seed/seedream-5-5", day_cap=1.5)["day_cap"], 1.5)
        self.fox()
        self.assertEqual(self.provider.asked[0][3]["model"], "bytedance-seed/seedream-5-5")


class Pictures(Case):
    def test_a_picture_becomes_an_artifact_and_goes_with_the_reply(self):
        made = self.fox(turn="t1")
        method, url, headers, body = self.provider.asked[0]
        self.assertEqual((method, url, headers["authorization"]), ("POST", "https://openrouter.ai/api/v1/images", "Bearer a-key"))
        self.assertEqual((body["prompt"], body["resolution"], body["aspect_ratio"]), ("A fox in the snow", "1K", "1:1"))
        [block] = artifacts.claim("main", 0, "t1")
        self.assertEqual((block["kind"], block["artifact"], block["n"], block["caption"]), ("image", made, 1, "Fox"))
        got = self.client.get(f"/v1/files/{block['file']}", headers={"X-Diablo-Token": "his"})
        self.assertEqual((got.status_code, got.headers["content-type"], got.content), (200, "image/png", png(20)))
        [(record, caption)] = chatapps.pictures([block])
        self.assertEqual((Path(record["path"]).read_bytes(), caption), (png(20), "Fox"))
        [listed] = artifacts.listing(kind="image")
        self.assertEqual((listed["file"], listed["snippet"], listed["label"]), (block["file"], "A fox in the snow", "Picture"))

    def test_a_change_is_the_next_version_and_the_old_one_stays(self):
        made = self.fox(shape="wide")
        self.assertIn("version 2", self.tool("picture_make", prompt="Make the fox smaller", artifact=made))
        sent = self.provider.asked[1][3]
        self.assertEqual(sent["input_references"][0]["image_url"]["url"], f"data:image/png;base64,{base64.b64encode(png(20)).decode()}")
        self.assertEqual(sent["prompt"], "Make the fox smaller")
        old, new = artifacts.get(made, 1), artifacts.get(made)
        self.assertEqual((new["version"], new["title"], media.data(old["file"]), media.data(new["file"])), (2, "Fox", png(20), png(40)))
        self.assertEqual(self.looks, [])
        artifacts.restore(made, 1)
        self.assertEqual(artifacts.get(made)["file"], old["file"])

    def test_one_changed_meanwhile_is_kept_as_its_own(self):
        made = self.fox()

        def slow(request):
            artifacts.restore(made, 1)
            with db.write() as conn:
                conn.execute("UPDATE artifacts SET version = 7 WHERE id = ?", (made,))
            return Provider()(request)

        with mock.patch.object(providers, "client", lambda timeout: httpx.Client(transport=httpx.MockTransport(slow))):
            said = self.tool("picture_make", prompt="Make the fox smaller", artifact=made)
        self.assertNotIn(made, said)
        self.assertIn("\"Fox\", version 1", said)

    def test_the_artifact_tools_do_not_write_one(self):
        made = self.fox()
        content = artifacts.get(made)["content"]
        self.assertIn("own tool", self.tool("artifact_create", kind="image", title="X", content=content))
        self.assertIn("the tool that makes it", self.tool("artifact_update", id=made, base_version=1, content=content.replace("snow", "sea")))
        self.assertIn("saved", self.tool("artifact_update", id=made, base_version=1, title="Red fox"))
        with self.assertRaises(artifacts.ArtifactProblem):
            artifacts.create("image", "X", json.dumps({"media": "0" * 24}))
        self.assertIn("the tool that makes pictures", artifacts.about({"id": made})["note"])

    def test_gemini_with_his_own_key_and_its_cost_in_usage(self):
        settings.set_setting("provider.gemini.api_key", "g-key")
        settings.set_setting("pictures.model", "gemini:gemini-nano-banana-3")
        self.fox()
        _, url, headers, body = self.provider.asked[0]
        self.assertEqual((url, headers["x-goog-api-key"]), ("https://generativelanguage.googleapis.com/v1beta/interactions", "g-key"))
        self.assertEqual(body["response_format"]["image_size"], "1K")
        with mock.patch.object(usage, "provider", return_value=None):
            found = {each["id"]: each for each in usage.report(days=1)["services"]}
        self.assertEqual(found["gemini"]["shown"]["cost"], 0.0336)

    def test_a_key_never_follows_a_redirect_or_an_address_that_is_not_theirs(self):
        self.assertFalse(providers.httpx.Client().follow_redirects)
        one = providers.OpenRouter()
        for bad in ("https://evil.example/api/v1/videos/1", "http://openrouter.ai/api/v1/videos/1", "https://openrouter.ai.evil.example/api/v1/videos/1",
                    "https://openrouter.ai/api/v1/keys", "https://openrouter.ai/api/v1/videos/../keys", "https://a@openrouter.ai/api/v1/videos/1", None, 5):
            self.assertFalse(one.own(bad), bad)
        self.assertTrue(one.own("https://eu.openrouter.ai/api/v1/videos/1"))


class Money(Case):
    def test_what_it_cost_counts_in_usage_and_on_the_page(self):
        self.assertIn("for $0.040; $0.040 of today's $2.00 is used", self.tool("picture_make", prompt="A fox", title="Fox"))
        row = db.usage_totals(0)["openrouter"]
        self.assertEqual((row["calls"], row["cost"]), (1, 0.04))
        self.assertEqual(self.call("GET", "/v1/pictures")["spent"], 0.04)

    def test_the_daily_limit_holds_and_starts_again_the_next_day(self):
        settings.set_setting("pictures.day_cap", "0.07")
        self.fox()
        said = self.tool("picture_make", prompt="A bear", title="Bear")
        self.assertIn("$0.040 of today's $0.070 is used", said)
        self.assertEqual(len(self.provider.asked), 1)
        with db.write() as conn:
            conn.execute("UPDATE pictures_jobs SET created = created - 86400")
        self.fox()

    def test_two_at_once_share_one_limit(self):
        store.begin("image", "m", "t", {}, 0.05, 0.08)
        with self.assertRaises(store.OverCap):
            store.begin("image", "m", "t", {}, 0.05, 0.08)

    def test_a_refusal_costs_nothing_and_an_unclear_end_counts(self):
        self.provider.next = [httpx.Response(403, json={"error": {"message": "flagged"}})]
        self.assertIn("cost nothing: flagged", self.tool("picture_make", prompt="A fox", title="Fox"))
        self.assertEqual(store.spent(), 0)
        self.provider.next = [httpx.ReadTimeout("slow")]
        self.assertIn("may have cost $0.034", self.tool("picture_make", prompt="A fox", title="Fox"))
        self.assertAlmostEqual(store.spent(), 0.0336)
        self.provider.next = [httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(b"not a picture").decode()}], "usage": {"cost": 0.04}})]
        self.assertIn("could not be kept", self.tool("picture_make", prompt="A fox", title="Fox"))
        self.assertEqual([state for _, state, _ in self.jobs()], ["lost", "lost", "failed"])
        self.assertEqual(artifacts.listing(), [])

    def test_a_picture_cut_off_by_a_restart_counts(self):
        job = store.begin("image", catalog.picked("image").id, "t", {}, 0.05, 2, now=time.time() - 60)
        with mock.patch.object(making, "BORN", time.time()):
            making.interrupted()
        self.assertEqual(store.recent()[0]["id"], job)
        self.assertEqual(store.recent()[0]["state"], "lost")
        self.assertEqual(store.spent(), 0.05)
        self.assertEqual(db.usage_totals(0)["openrouter"]["calls"], 1)

    def test_one_cut_off_after_it_was_paid_counts_once_at_its_cost(self):
        self.seen = [dict(CLEAR), KeyboardInterrupt()]
        with self.assertRaises(KeyboardInterrupt):
            making.make_picture({"prompt": "Warmer", "title": "Me", "from": [self.photo()]})
        with mock.patch.object(making, "BORN", time.time() + 5):
            making.interrupted()
        self.assertEqual((self.jobs(), store.spent()), ([("image", "lost", 0.04)], 0.04))
        row = db.usage_totals(0)["openrouter"]
        self.assertEqual((row["calls"], row["cost"]), (1, 0.04))

    def test_one_that_broke_off_is_in_usage(self):
        self.provider.next = [ValueError("a bug")]
        with self.assertRaises(ValueError):
            making.make_picture({"prompt": "A fox", "title": "Fox"})
        self.assertEqual((self.jobs(), db.usage_totals(0)["openrouter"]["calls"]), ([("image", "lost", None)], 1))


class People(Case):
    def test_a_photo_is_looked_at_before_and_after(self):
        self.seen = [dict(CLEAR, people=True), dict(CLEAR, people=True)]
        made = self.fox(**{"from": [self.photo()], "prompt": "Make the light warmer"})
        self.assertTrue(self.provider.asked[0][3]["prompt"].startswith("The given picture is a real photo. Keep every person"))
        self.assertEqual([sum(part["type"] == "image" for part in look) for look in self.looks], [1, 2])
        self.assertTrue(media.spec(artifacts.get(made)["content"])["photo"])
        self.seen = [dict(CLEAR, people=True, changes_person=True)]
        self.assertIn("somewhere they were not", self.tool("picture_make", artifact=made, prompt="Put them in a pirate costume"))
        self.assertEqual(len(self.provider.asked), 1)

    def test_a_drawing_of_a_person_stays_that_person(self):
        self.seen = [dict(CLEAR, people=True), dict(CLEAR)]
        drawing = self.fox(**{"from": [self.photo()], "prompt": "Turn it into a drawing"})
        self.assertTrue(media.spec(artifacts.get(drawing)["content"])["person"])
        self.seen = dict(CLEAR)
        self.assertIn("doing what they did not", self.tool("video_make", prompt="They dance on a table", title="Dance", picture=drawing))
        self.assertEqual(questions.pending("main"), [])
        self.looks.clear()
        self.assertIn("version 2", self.tool("picture_make", artifact=drawing, prompt="Warmer light"))
        self.assertTrue(all("made from a photo of a real person" in look[0]["text"] for look in self.looks))
        other = self.fox(**{"from": [drawing], "prompt": "The same scene in blue"})
        for made in (drawing, other):
            self.assertTrue(media.spec(artifacts.get(made)["content"])["person"])
            self.assertIn("doing what they did not", self.tool("video_make", prompt="They dance", title="Dance", picture=made))

    def test_the_file_behind_one_is_no_way_around_its_mark(self):
        self.seen = [dict(CLEAR, people=True), dict(CLEAR)]
        file = artifacts.get(self.fox(**{"from": [self.photo()], "prompt": "Turn it into a drawing"}))["file"]
        again = files.save(media.data(file), "saved.png", "image/png")["id"]
        self.seen, asked = dict(CLEAR), len(self.provider.asked)
        for name in (file, again):
            self.assertIn("name the artifact itself", self.tool("video_make", prompt="They dance", title="Dance", picture=name))
            self.assertIn("name the artifact itself", self.tool("picture_make", prompt="They dance", title="Dance", **{"from": [name]}))
        self.assertEqual(len(self.provider.asked), asked)

    def test_what_came_back_wrong_is_never_shown(self):
        self.seen = [dict(CLEAR, people=True), dict(CLEAR, people=True, changes_person=True)]
        said = self.tool("picture_make", prompt="Make the light warmer", title="Me", **{"from": [self.photo()]})
        self.assertIn("made and thrown away, and it cost $0.040", said)
        self.assertEqual((artifacts.listing(), store.spent()), ([], 0.04))

    def test_no_look_no_picture(self):
        for seen in (RuntimeError("signed out"), {"people": "no"}, {}):
            self.seen = seen
            self.assertIn("could not be checked", self.tool("picture_make", prompt="Warmer", title="Me", **{"from": [self.photo()]}))
        self.assertEqual(self.provider.asked, [])

    def test_nothing_sexual(self):
        for prompt in ("A nude woman", "someone topless on a beach", "Erotic art"):
            self.assertEqual(self.tool("picture_make", prompt=prompt, title="X"), safety.NO_SEXUAL)
        self.assertEqual(self.provider.asked, [])
        self.fox(prompt="A naked mole rat")

    def test_a_streamed_desk_never_gets_one_made_from_a_photo(self):
        made = self.fox(turn="t", **{"from": [self.photo()]})
        [block] = artifacts.claim("main", 0, "t")
        self.assertTrue(block["private"])
        from hub.parts.artifacts import routes
        with mock.patch.object(routes, "for_desk", lambda caller, value: json.loads(json.dumps(value))):
            self.assertNotIn("file", self.call("GET", f"/v1/artifacts/{made}"))
            self.assertNotIn(block["file"], json.dumps(self.call("GET", f"/v1/artifacts/{made}")))
            self.assertNotIn(block["file"], json.dumps(self.call("GET", "/v1/artifacts")))
        deliver.store("There it is", "report", [block, {"kind": "table", "title": "Kept"}])
        db.add_message("api", "assistant", "There", {"chat": "c1", "objects": [block, {"kind": "table", "title": "Kept"}]})
        from hub import streamer
        with mock.patch.object(streamer, "on", lambda now=None: True), mock.patch.object(streamer, "details", lambda: []):
            for path in ("/v1/messages", f"/v1/sections/{sections.MAIN_ID}/messages", "/v1/search?q=There", "/v1/chats/c1/entries"):
                for token, seen in (("hub-token", False), ("phone", True)):
                    with self.subTest(path=path, token=token):
                        said = json.dumps(self.call("GET", path, token=token))
                        self.assertEqual((block["file"] in said, "Kept" in said), (seen, True))


class Videos(Case):
    ASKED = {"prompt": "A fox runs through the snow", "title": "Fox runs"}

    def yes(self, **arguments):
        said = self.tool("video_make", **arguments)
        [card] = questions.pending("main")
        self.assertIn("Not run yet", said)
        questions.choose(card, [0])
        return card

    def test_the_card_shows_the_price_and_nothing_starts_before_his_yes(self):
        card = self.yes(**self.ASKED)
        self.assertEqual(self.provider.asked, [])
        self.assertEqual(card["question"], "Make this video for $0.35?")
        shown = {field["label"]: field["value"] for field in card["approval"]["fields"]}
        self.assertEqual((shown["Price"], shown["Video"]), ("$0.35", "5 seconds, wide, Gemini Omni 1.2 Flash on OpenRouter"))
        self.assertEqual(card["approval"]["body"], "A fox runs through the snow")
        self.assertIn("started, 5 seconds for $0.35", self.tool("video_make", **self.ASKED))
        self.assertEqual(self.provider.asked[0][3]["duration"], 5)
        self.assertIn("Not run yet", self.tool("video_make", **self.ASKED))

    async def test_it_comes_home_after_a_restart(self):
        self.yes(**self.ASKED)
        self.tool("video_make", **self.ASKED)
        self.provider.videos = {"status": "in_progress"}
        await making.look_once()
        self.assertEqual(self.jobs(), [("video", "running", None)])
        self.assertAlmostEqual(store.spent(), 0.34752)
        self.provider.videos = DONE
        with mock.patch.object(making, "BORN", time.time() + 5):
            making.interrupted()
            await making.look_once()
            await making.look_once()
        self.assertEqual(self.jobs(), [("video", "done", 0.36)])
        [told] = [row for row in db.get_messages(20) if "ready" in row["text"]]
        self.assertEqual(told["text"], "The video \"Fox runs\" is ready. It cost $0.36.")
        [block] = told["meta"]["objects"]
        self.assertEqual((block["kind"], block["type"], block["facts"]), ("artifact", "video", ["Video", "5 s"]))
        self.assertEqual(files.get(block["file"])["media_type"], "video/mp4")
        self.assertEqual(db.usage_totals(0)["openrouter"]["cost"], 0.36)

    async def test_one_that_fails_says_so_and_what_it_cost(self):
        for videos, words, spent in (({"status": "failed", "error": "blocked"}, "was not made: blocked. It may have cost $0.35.", 0.34752),
                                     ({"status": "failed", "error": "blocked", "usage": {"cost": 0}}, "It cost nothing.", 0)):
            with self.subTest(words), db.write() as conn:
                conn.execute("DELETE FROM pictures_jobs")
            self.yes(**self.ASKED)
            self.tool("video_make", **self.ASKED)
            self.provider.videos = videos
            await making.look_once()
            self.assertIn(words, db.get_messages(5)[-1]["text"])
            self.assertAlmostEqual(store.spent(), spent)

    async def test_a_provider_that_is_away_is_asked_again(self):
        self.yes(**self.ASKED)
        self.tool("video_make", **self.ASKED)
        self.provider.next = [httpx.Response(503), httpx.ConnectError("away")]
        await making.look_once()
        await making.look_once()
        self.assertEqual(self.jobs(), [("video", "running", None)])

    async def test_time_in_which_nobody_could_ask_does_not_lose_one(self):
        self.yes(**self.ASKED)
        self.tool("video_make", **self.ASKED)
        with db.write() as conn:
            conn.execute("UPDATE pictures_jobs SET created = created - 4 * 3600")
        self.provider.next = [httpx.ConnectError("no network yet")]
        self.provider.videos = DONE
        await making.look_once()
        self.assertEqual(self.jobs(), [("video", "running", None)])
        await making.look_once()
        self.assertEqual(self.jobs(), [("video", "done", 0.36)])

    async def test_one_nobody_can_reach_is_given_up_after_an_hour_of_asking(self):
        self.yes(**self.ASKED)
        self.tool("video_make", **self.ASKED)
        [job] = store.running("video")
        for hours, over in ((4, False), (4.5, False), (5.1, True)):
            self.provider.next = [httpx.ConnectError("away")]
            self.assertEqual(making.fetch(job, job["created"] + hours * 3600) is not None, over, hours)
        self.assertEqual(self.jobs(), [("video", "lost", None)])

    def test_one_under_way_comes_home_with_the_part_off(self):
        self.yes(**self.ASKED)
        part = next(part for part in parts.PARTS if part.id == "pictures")
        [loop] = part.loops
        self.assertFalse(parts.kept_up(part, loop))
        self.tool("video_make", **self.ASKED)
        self.call("PUT", "/v1/pictures", on=False)
        self.assertTrue(parts.kept_up(part, loop))
        self.assertIn(making.keep, parts.loops(False, lambda each: False))
        store.end(store.running("video")[0]["id"], store.DONE, 0.35)
        self.assertFalse(parts.kept_up(part, loop))

    def test_a_picture_changed_after_his_yes_asks_again(self):
        made = self.fox()
        asked = {**self.ASKED, "picture": made}
        self.yes(**asked)
        self.tool("picture_make", prompt="Make it a bear", artifact=made)
        self.assertIn("Not run yet", self.tool("video_make", **asked))
        self.assertFalse(any("videos" in url for _, url, _, _ in self.provider.asked))

    async def test_a_start_cut_off_by_a_restart_is_told_and_counted(self):
        store.begin("video", catalog.picked("video").id, "Fox", {"title": "Fox"}, 0.35, 2, now=time.time() - 60)
        await making.look_once()
        self.assertEqual(store.recent()[0]["state"], "running" if store.recent()[0]["created"] >= making.BORN else "lost")
        with mock.patch.object(making, "BORN", time.time()):
            await making.look_once()
        self.assertEqual(store.recent()[0]["state"], "lost")
        self.assertIn("I restarted right then", db.get_messages(5)[-1]["text"])
        self.assertEqual(db.usage_totals(0)["openrouter"]["calls"], 1)

    def test_over_the_limit_there_is_no_card(self):
        settings.set_setting("pictures.day_cap", "0.2")
        self.assertIn("it costs $0.35, and $0.00 of today's $0.20 is used", self.tool("video_make", **self.ASKED))
        self.assertEqual(questions.pending("main"), [])

    def test_a_photo_of_a_person_is_never_a_video(self):
        photo = self.photo()
        asked = {**self.ASKED, "picture": photo}
        self.yes(**asked)
        self.seen = dict(CLEAR, people=True)
        self.assertIn("doing what they did not", self.tool("video_make", **asked))
        self.assertEqual((self.provider.asked, store.spent()), ([], 0))

    def test_a_picture_of_his_starts_one(self):
        made = self.fox()
        asked = {**self.ASKED, "picture": made, "seconds": 40}
        card = self.yes(**asked)
        self.assertIn({"label": "Video", "value": "15 seconds, wide, Gemini Omni 1.2 Flash on OpenRouter"}, card["approval"]["fields"])
        self.assertIn({"label": "Starts from", "value": "Fox, version 1"}, card["approval"]["fields"])
        self.assertIn("started", self.tool("video_make", **asked))
        self.assertEqual(self.provider.asked[1][3]["frame_images"][0]["frame_type"], "first_frame")
        self.assertEqual(self.looks, [])


class Telegram(Case):
    async def test_a_picture_and_a_video_reach_him_there(self):
        from hub.parts.telegram import bot

        self.fox(turn="t")
        about = media.keep("video", MP4)
        artifacts.create("video", "Fox runs", json.dumps({**about, "seconds": 5, "prompt": "x"}), turn="t", touch=True)
        blocks = artifacts.claim("main", 0, "t")
        message = mock.Mock(reply_photo=mock.AsyncMock(), reply_video=mock.AsyncMock())
        await bot.send_pictures(message, blocks)
        self.assertEqual((message.reply_photo.await_args.kwargs, message.reply_video.await_args.kwargs), ({"caption": "Fox"}, {"caption": "Fox runs"}))
        app = mock.Mock(bot=mock.Mock(send_message=mock.AsyncMock(), send_photo=mock.AsyncMock(), send_video=mock.AsyncMock()))
        settings.set_setting("telegram_chat_id", "5")
        with mock.patch.object(bot, "_app", app), mock.patch.object(bot.copies, "wanted", return_value=True):
            self.assertTrue(await bot.copy("ready", "plain", None, blocks[1:]))
        self.assertEqual(app.bot.send_video.await_args.args[0], 5)
        app.bot.send_photo.assert_not_awaited()


class Keeping(Case):
    def test_a_standby_pulls_one_as_rows_and_hands_it_back_whole(self):
        with db._lock:
            changes.ensure(db._conn)
            after, mark = changes.last(db._conn)
        made = self.fox()
        delta = changes.delta(db.path(), after, mark)
        self.assertIn("artifact_media", delta["tables"])
        whole = json.loads(json.dumps(artifacts.whole(made)))
        with tempfile.TemporaryDirectory() as folder:
            db.init(str(Path(folder) / "other.db"))
            broken = json.loads(json.dumps(whole))
            broken["media"][0]["data"] = base64.b64encode(png(3)).decode()
            for bad in (broken, {**whole, "media": []}):
                with self.assertRaises(artifacts.ArtifactProblem):
                    artifacts.take(bad)
            self.assertEqual(artifacts.take(whole), {1: 1})
            self.assertEqual(media.data(artifacts.get(made)["file"]), png(20))

    def test_a_video_has_a_small_still_that_goes_along(self):
        with mock.patch.object(media, "still", return_value=b"\xff\xd8\xff\xe0still"), mock.patch.object(media.images, "image_size", return_value=(640, 360)):
            about = media.keep("video", MP4)
        made = artifacts.create("video", "Fox runs", json.dumps({**about, "photo": True}))["id"]
        self.assertEqual(artifacts.listing()[0]["poster"], about["poster"])
        self.assertEqual({row["id"] for row in artifacts.whole(made)["media"]}, {about["media"], about["poster"]})
        self.assertNotIn("poster", media.keep("video", MP4))
        from hub.parts.artifacts import routes
        self.assertNotIn("poster", routes.unshown(artifacts.listing()[0]))

    def test_one_is_never_changed_or_taken_out(self):
        self.fox()
        for sql in ("DELETE FROM artifact_media", "UPDATE artifact_media SET data = ''"):
            with self.assertRaises(Exception), db.write() as conn:
                conn.execute(sql)

    def test_the_file_is_written_again_when_it_is_gone_or_cut(self):
        self.fox(turn="t")
        [block] = artifacts.claim("main", 0, "t")
        path = Path(files.get(block["file"])["path"])
        path.write_bytes(b"cut")
        self.assertEqual(Path(files.get(block["file"])["path"]).read_bytes(), png(20))
        self.assertEqual(files.prune(time.time() + 10 ** 9), 0)

    def test_a_session_asks_the_hub_and_only_the_hub_token_may(self):
        self.call("POST", "/v1/pictures/make", 403, arguments={})
        self.assertIn("made artifact", self.call("POST", "/v1/pictures/make", token="hub-token", arguments={"prompt": "A fox", "title": "Fox"})["text"])
        with mock.patch.object(tool, "get_config", return_value={"hub_token": "hub-token"}):
            for answer, words in ((httpx.ReadTimeout("slow"), "may be made and paid all the same"), (httpx.ConnectError("away"), "cannot be reached")):
                self.assertIn(words, tool.picture({}, toolcall.Call(brain="session"), post=mock.Mock(side_effect=answer)))
            post = mock.Mock(return_value=httpx.Response(200, json={"text": "made"}))
            with session.of(session.Session(conv="main", turn="t9")):
                self.assertEqual(tool.picture({"prompt": "a fern"}, toolcall.Call(brain="session"), post=post), "made")
            self.assertEqual(post.call_args.kwargs["json"]["turn"], "t9")


if __name__ == "__main__":
    unittest.main()
