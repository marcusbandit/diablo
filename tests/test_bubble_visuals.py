"""Pictures and objects in the bubbles beside the orb: what the hub sends with a turn (hub/visuals.py), how the
ears make them ready and put them on the reply card (voice/visuals.py, voice/presence.py), how his own pictures
reach shell.qml (presence/busy.py), and that none of it is ever said."""

import importlib.util
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx
from fastapi.testclient import TestClient

from hub import brains, cues, db, devices, events, livewords, sentences, server, tts
from hub import visuals as hubvisuals
from voice import ears, presence
from voice import spoken as kept
from voice import visuals

_spec = importlib.util.spec_from_file_location("presence_feed_visuals", Path(__file__).resolve().parents[1] / "presence" / "busy.py")
feed = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(feed)

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000")


class TestImagesInText(unittest.TestCase):
    def test_markdown_paths_and_addresses_in_the_order_named(self):
        text = ("Here it is ![the chart](/tmp/chart.png). The older one is ~/Pictures/old.JPG, "
                "and the logo https://example.com/logo.webp?size=2.")
        self.assertEqual(hubvisuals.images_in(text), [
            {"kind": "image", "path": "/tmp/chart.png", "caption": "the chart"},
            {"kind": "image", "path": "~/Pictures/old.JPG", "caption": ""},
            {"kind": "image", "url": "https://example.com/logo.webp?size=2", "caption": ""},
        ])

    def test_a_link_to_a_picture_and_a_path_in_brackets_count(self):
        found = hubvisuals.images_in("See [the plot](https://example.com/plot.png) and (/srv/a b/x.png) or (/srv/shot.gif).")
        self.assertEqual([v.get("url") or v.get("path") for v in found], ["https://example.com/plot.png", "/srv/shot.gif"])

    def test_each_picture_once_and_never_from_code(self):
        text = "![a](/tmp/a.png) again /tmp/a.png\n```\ncp /tmp/b.png /tmp/c.png\n```\n"
        self.assertEqual([v["path"] for v in hubvisuals.images_in(text)], ["/tmp/a.png"])

    def test_no_picture_in_plain_words_links_or_relative_names(self):
        text = "The report is at https://example.com/report.html, see notes.png and example.com/x.png."
        self.assertEqual(hubvisuals.images_in(text), [])

    def test_a_path_with_spaces_counts_in_markdown(self):
        found = hubvisuals.images_in('![a](/srv/my shots/one 1.png) ![b](</srv/two 2.png> "title")')
        self.assertEqual([v["path"] for v in found], ["/srv/my shots/one 1.png", "/srv/two 2.png"])

    def test_a_name_with_brackets_stays_whole(self):
        text = "Here ![Chart](/srv/chart (1).png) and ![Map](https://example.com/Foo_(bar).jpg) done."
        self.assertEqual([v.get("path") or v.get("url") for v in hubvisuals.images_in(text)],
                         ["/srv/chart (1).png", "https://example.com/Foo_(bar).jpg"])
        self.assertEqual(ears.spoken(text, None), "Here and done.")
        splitter = sentences.Splitter()
        streamed = [line for letter in text for line in splitter.feed(letter)] + splitter.flush()
        self.assertEqual(streamed, [text])
        began = time.monotonic()
        hubvisuals.unspoken("![a](" + "(" * 300 + "x" * 300)
        self.assertLess(time.monotonic() - began, 1)

    def test_at_most_six(self):
        text = " ".join(f"/tmp/{n}.png" for n in range(9))
        self.assertEqual(len(hubvisuals.images_in(text)), hubvisuals.IMAGES_MOST)


class TestOfReply(unittest.TestCase):
    def test_pictures_in_the_text_then_the_objects(self):
        table = {"kind": "table", "head": ["a"], "rows": [["1"]]}
        out = hubvisuals.of_reply("Look: /tmp/a.png", [table, {"kind": "image", "file": "f1", "caption": "Scan", "name": "scan.png"}])
        self.assertEqual(out, [{"kind": "image", "path": "/tmp/a.png", "caption": ""}, table,
                               {"kind": "image", "caption": "Scan", "file": "f1", "name": "scan.png"}])

    def test_a_picture_object_the_text_named_lends_its_caption(self):
        out = hubvisuals.of_reply("/tmp/a.png", [{"kind": "image", "path": "/tmp/a.png", "caption": "The plan"}])
        self.assertEqual(out, [{"kind": "image", "path": "/tmp/a.png", "caption": "The plan"}])

    def test_objects_without_a_kind_or_a_picture_without_a_source_are_left_out(self):
        self.assertEqual(hubvisuals.of_reply("", [{"title": "x"}, {"kind": "image"}, "junk"]), [])

    def test_his_attachments_are_his_pictures(self):
        records = [{"id": "p1", "name": "cat.png", "media_type": "image/png"}, {"id": "t1", "name": "a.txt", "media_type": "text/plain"}]
        self.assertEqual(hubvisuals.of_files(records), [{"kind": "image", "file": "p1", "name": "cat.png", "caption": ""}])


class TestNeverSaid(unittest.TestCase):
    def test_the_voice_never_gets_a_picture(self):
        reply = "Here is the chart ![the chart](/tmp/chart.png). The file is /tmp/b.jpeg, and https://example.com/c.png too."
        self.assertEqual(ears.spoken(reply, None), "Here is the chart. The file is, and too.")

    def test_a_message_read_aloud_skips_its_pictures(self):
        self.assertEqual(kept.bare("Look ![plot](/tmp/plot.png) at **this**."), "Look at this.")

    def test_a_line_that_is_only_a_picture_is_not_said(self):
        self.assertEqual(ears.spoken("![the chart](/tmp/chart.png).", None), "")

    def test_a_streamed_caption_is_never_cut_into_speech(self):
        text = "Here it is. ![Sales. By quarter, all of it](/tmp/my charts/x.v2.png) The last is best."
        whole = sentences.split(text)
        self.assertEqual(whole[0], "Here it is.")
        self.assertEqual([said for said in (ears.spoken(line, None) for line in whole) if said], ["Here it is.", "The last is best."])
        splitter = sentences.Splitter()
        streamed = [line for at in range(0, len(text), 3) for line in splitter.feed(text[at:at + 3])] + splitter.flush()
        self.assertEqual(streamed, whole)

    def test_a_long_run_on_goes_around_a_picture(self):
        text = "word " * 40 + "![" + "a caption that goes on " * 4 + "](/tmp/x.png) " + "more " * 30 + "end."
        said = " ".join(ears.spoken(line, None) for line in sentences.split(text))
        self.assertNotIn("caption", said)
        self.assertNotIn("/tmp", said)
        self.assertEqual(len(said.split()), 71)

    def test_the_phone_and_a_voice_note_skip_pictures_too(self):
        said = []
        with mock.patch.object(tts.voices, "order", lambda *_, **__: ["fish"]), \
                mock.patch.object(tts.usage, "is_out", return_value=False), \
                mock.patch.object(tts, "_runs", lambda text, *_: said.append(text) or b"wav"):
            tts.speak(cues.read("[laughs] The chart ![Sales](/tmp/chart.png) is up."))
            tts.speak("Nothing to see.")
            with self.assertRaises(RuntimeError):
                tts.speak("![Sales](/tmp/chart.png)")
        self.assertEqual(said, ["The chart is up.", "Nothing to see."])
        self.assertNotIn("chart.png", said[0].expressive)
        self.assertTrue(said[0].expressive.startswith("[laughs]"))

    def test_plain_words_and_links_are_said_as_before(self):
        self.assertEqual(ears.spoken("Read [the docs](https://example.com/docs) now.", None), "Read the docs now.")


class HubCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        env = mock.patch.dict(os.environ, {"DIABLO_HUB_FILES": str(Path(self.tmp.name) / "files")})
        env.start()
        self.addCleanup(env.stop)
        for target in (server, devices):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        self.client = TestClient(server.app)


class TestHubSendsThem(HubCase):
    def test_the_reply_carries_its_visuals(self):
        turn = brains.Turn(text="Done. ![the plan](/tmp/plan.png)", objects=[{"kind": "readout", "cells": [{"v": "3", "k": "left"}]}],
                           backend="claude")
        with mock.patch.object(server.brains, "ask", mock.AsyncMock(return_value=turn)), mock.patch.object(server, "publish"):
            body = self.client.post("/v1/chat", headers=HEADERS, json={"text": "Show me", "client_id": "v1"}).json()
        self.assertEqual(body["visuals"], [{"kind": "image", "path": "/tmp/plan.png", "caption": "the plan"},
                                           {"kind": "readout", "cells": [{"v": "3", "k": "left"}]}])
        again = self.client.post("/v1/chat", headers=HEADERS, json={"text": "Show me", "client_id": "v1"}).json()
        self.assertEqual(again["visuals"], body["visuals"])

    def test_a_plain_reply_carries_none(self):
        with mock.patch.object(server.brains, "ask", mock.AsyncMock(return_value=brains.Turn(text="Done.", backend="claude"))), \
                mock.patch.object(server, "publish"):
            body = self.client.post("/v1/chat", headers=HEADERS, json={"text": "hi"}).json()
        self.assertEqual(body["visuals"], [])

    def test_his_spoken_line_with_a_picture_shows_it_with_his_words(self):
        record = self.client.post("/v1/files", params={"name": "cat.png"}, content=PNG,
                                  headers={**HEADERS, "content-type": "image/png"}).json()
        sent = []
        livewords._live.clear()
        livewords._closed.clear()
        self.addCleanup(livewords._live.clear)
        self.addCleanup(livewords._closed.clear)
        with mock.patch.object(events, "publish", lambda event: sent.append(json.loads(json.dumps(event)))):
            livewords.take("w1", "what is this", 1, "diablo")
            with mock.patch.object(server.brains, "ask", mock.AsyncMock(return_value=brains.Turn(text="A cat.", backend="claude"))), \
                    mock.patch.object(server, "publish"):
                self.client.post("/v1/chat", headers=HEADERS, json={"text": "What is this?", "client_id": "w1", "attachments": [record["id"]]})
        final = [e for e in sent if e.get("kind") == livewords.KIND and e["state"] == "final"]
        self.assertEqual(final[-1]["visuals"], [{"kind": "image", "file": record["id"], "name": "cat.png", "caption": ""}])
        self.assertNotIn("visuals", [e for e in sent if e.get("kind") == livewords.KIND][0])


class Disk(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for target, name, value in ((presence, "FILE", self.root / "presence.json"), (presence, "STATE_DIR", self.root),
                                    (visuals, "CACHE", self.root / "cache"), (feed, "CACHE", self.root / "cache")):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        presence._turns.clear()
        self.addCleanup(presence._turns.clear)

    def cards(self):
        return json.loads((self.root / "presence.json").read_text())["cards"]


class Hub:
    def __init__(self, files):
        self.files, self.asked = files, []

    def get(self, url, headers=None, timeout=None):
        self.asked.append((url, headers))
        file_id = url.rsplit("/", 1)[-1]
        if file_id not in self.files:
            return httpx.Response(404, request=httpx.Request("GET", url))
        return httpx.Response(200, content=self.files[file_id], headers={"content-type": "image/png"},
                              request=httpx.Request("GET", url))


CFG = {"hub_url": "http://hub.example.com:8755", "hub_token": TOKEN}


class TestReady(Disk):
    def test_a_picture_here_an_address_and_one_from_the_hub(self):
        here = self.root / "plan.png"
        here.write_bytes(PNG)
        hub = Hub({"f1": PNG})
        out = visuals.ready(CFG, [{"kind": "image", "path": str(here), "caption": "Plan"},
                                  {"kind": "image", "url": "https://example.com/a.png", "caption": ""},
                                  {"kind": "image", "file": "f1", "caption": "Scan"}], client=hub)
        self.assertEqual(out[0], {"kind": "image", "src": here.as_uri(), "caption": "Plan"})
        self.assertEqual(out[1], {"kind": "image", "src": "https://example.com/a.png", "caption": ""})
        self.assertEqual(out[2]["src"], (self.root / "cache" / "f1.png").as_uri())
        self.assertEqual((self.root / "cache" / "f1.png").read_bytes(), PNG)
        self.assertEqual(hub.asked, [("http://hub.example.com:8755/v1/files/f1", {"X-Diablo-Token": TOKEN})])
        visuals.ready(CFG, [{"kind": "image", "file": "f1"}], client=hub)
        self.assertEqual(len(hub.asked), 1, "a picture fetched once is kept")

    def test_a_picture_half_written_is_never_taken_for_a_whole_one(self):
        cache = self.root / "cache"
        cache.mkdir()
        replace = Path.replace
        seen = []

        def replacing(path, target):
            seen.append([p.name for p in cache.glob("f1.*")])
            return replace(path, target)
        with mock.patch.object(Path, "replace", replacing):
            visuals.ready(CFG, [{"kind": "image", "file": "f1"}], client=Hub({"f1": PNG}))
            feed.fetch_picture("http://hub.example.com:8755", {}, {"file": "f1b"}, lambda request, timeout=None: Opened(PNG))
        self.assertEqual(seen, [[], ["f1.png"]])
        self.assertEqual(sorted(p.name for p in cache.iterdir()), ["f1.png", "f1b.png"])

    def test_what_is_not_here_is_left_out(self):
        (self.root / "notes.txt").write_text("hi")
        out = visuals.ready(CFG, [{"kind": "image", "path": "/nowhere/x.png"}, {"kind": "image", "path": str(self.root / "notes.txt")},
                                  {"kind": "image", "file": "gone"}, {"kind": "image", "url": "ftp://example.com/x.png"}],
                            client=Hub({}))
        self.assertEqual(out, [])

    def test_pages_for_html_and_tables_and_big_objects_cut_down(self):
        out = visuals.ready(CFG, [{"kind": "html", "title": "Board", "html": "<p>hi</p>"},
                                  {"kind": "table", "title": "T", "head": ["a", "b"], "rows": [[str(n), "<x>"] for n in range(80)]},
                                  {"kind": "code", "code": "x" * 30000}])
        self.assertEqual(out[0]["kind"], "html")
        board = Path(out[0]["page"]).read_text()
        self.assertTrue(board.endswith("</head><p>hi</p>"))
        self.assertIn("default-src 'none'", board)
        self.assertIn("--ink:", board)
        self.assertNotIn("html", out[0])
        page = Path(out[1]["page"]).read_text()
        self.assertIn("<th>a</th>", page)
        self.assertIn("&lt;x&gt;", page)
        self.assertIn("<td>79</td>", page, "the page holds every row")
        self.assertEqual(len(out[1]["rows"]), visuals.ROWS_MOST)
        self.assertEqual(len(out[2]["code"]), visuals.CODE_CHARS)
        self.assertTrue(out[2]["cut"])

    def test_a_whole_page_keeps_its_own_head_after_the_policy(self):
        page = visuals.sealed("<!doctype html><html lang='en'><head><title>T</title></head><body>x</body></html>")
        self.assertLess(page.index("Content-Security-Policy"), page.index("<title>"))
        for given in ("<html><body><header>x</header></body></html>", "<!-- <head> --><p>x</p>", "<script>x</script><head></head>"):
            self.assertTrue(visuals.sealed(given).startswith("<!doctype html><html><head><meta"))

    def test_an_address_at_home_is_never_called(self):
        for url in ("http://localhost/a.png", "http://127.0.0.1/a.png", "http://192.0.2.1/a.png", "http://[::1]/a.png",
                    "http://printer/a.png", "http://nas.local/a.png", "http://2130706433/a.png", "https://"):
            self.assertIsNone(visuals.image(CFG, {"kind": "image", "url": url}), url)
        self.assertIsNotNone(visuals.image(CFG, {"kind": "image", "url": "http://example.com/a.png"}))


class TestOnTheCard(Disk):
    def test_visuals_that_come_after_the_card_go_onto_it(self):
        card = presence.show_reply("Here it is.", voiced=True, turn="t1")
        self.assertNotIn("visuals", self.cards()[0])
        self.assertTrue(presence.attach("t1", [{"kind": "image", "src": "file:///tmp/a.png", "caption": ""}], now=self.cards()[0]["at"]))
        shown = self.cards()[0]
        self.assertEqual(shown["id"], card)
        self.assertEqual(shown["visuals"], [{"kind": "image", "src": "file:///tmp/a.png", "caption": ""}])
        self.assertGreaterEqual(shown["ttl"], presence.VISUAL_TTL_S)

    def test_visuals_that_come_first_wait_for_the_card(self):
        self.assertFalse(presence.attach("t1", [{"kind": "readout", "cells": []}]))
        presence.show_reply("Three left.", voiced=True, turn="t1")
        self.assertEqual(self.cards()[0]["visuals"], [{"kind": "readout", "cells": []}])

    def test_a_card_that_grows_keeps_them(self):
        card = presence.show_reply("First.", voiced=True, turn="t1")
        presence.attach("t1", [{"kind": "list", "items": [{"title": "a"}]}])
        presence.show_reply("First. Second.", card_id=card, voiced=True, turn="t1")
        self.assertEqual(self.cards()[0]["visuals"], [{"kind": "list", "items": [{"title": "a"}]}])
        self.assertEqual(self.cards()[0]["lines"], ["First. Second."])

    def test_only_the_newest_card_of_the_turn_holds_them(self):
        presence.show_reply("On it.", voiced=True, turn="t1")
        presence.attach("t1", [{"kind": "code", "code": "x"}])
        presence.show_reply("Done.", voiced=True, persona="milim", turn="t1")
        self.assertEqual(["visuals" in c for c in self.cards()], [False, True])

    def test_another_turn_and_a_plain_card_are_left_alone(self):
        presence.show_reply("Other.", voiced=True, turn="t2")
        presence.show("Time", "05:02")
        presence.attach("t1", [{"kind": "code", "code": "x"}])
        self.assertEqual(["visuals" in c for c in self.cards()], [False, False])

    def test_the_ears_put_an_answers_visuals_on_its_card(self):
        here = self.root / "plan.png"
        here.write_bytes(PNG)
        tl = ears.timeline.Timeline()
        tl.note(client_id="ears-1")
        presence.show_reply("Here.", voiced=True, turn="ears-1")
        started = []
        with mock.patch.object(ears.threading, "Thread", lambda target, **_: mock.Mock(start=lambda: started.append(target))):
            ears.show_visuals(CFG, tl, {"visuals": [{"kind": "image", "path": str(here), "caption": ""}]})
            ears.show_visuals(CFG, tl, {"visuals": []})
        self.assertEqual(len(started), 1)
        started[0]()
        self.assertEqual(self.cards()[0]["visuals"], [{"kind": "image", "src": here.as_uri(), "caption": ""}])

    def test_an_answer_that_is_only_a_picture_gets_a_card_of_its_own(self):
        tl = ears.timeline.Timeline()
        shown = [{"kind": "image", "url": "https://example.com/a.png", "caption": "Plan"}]
        with mock.patch.object(ears.threading, "Thread", lambda target, **_: mock.Mock(start=target)):
            tl.note(client_id="ears-1")
            ears.show_visuals(CFG, tl, {"reply": "Here it is, sir.", "visuals": shown})
            self.assertFalse((self.root / "presence.json").exists(), "its card comes with his first words")
            tl.note(client_id="ears-2")
            ears.show_visuals(CFG, tl, {"reply": "![Plan](https://example.com/a.png)", "persona": "milim", "visuals": shown})
        card, = self.cards()
        self.assertEqual((card["turn"], card["persona"], card["lines"]), ("ears-2", "milim", []))
        self.assertEqual(card["visuals"], [{"kind": "image", "src": "https://example.com/a.png", "caption": "Plan"}])
        self.assertNotIn("voiced", card)


class Opened:
    def __init__(self, data, kind="image/png"):
        self.data, self.headers = data, {"Content-Type": kind}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self, _=None):
        return self.data


class TestHisPictures(Disk):
    def setUp(self):
        super().setUp()
        feed.WORDS_ID[0] = ""
        self.addCleanup(feed.WORDS_ID.__setitem__, 0, "")

    def event(self, visuals=None):
        return {"kind": "live_words", "id": "w1", "text": "What is this?", "persona": "diablo", "section": "diablo",
                "state": "final", "since": 10, "ttl_s": 20, **({"visuals": visuals} if visuals else {})}

    def test_his_pictures_are_fetched_and_ride_with_his_words(self):
        asked = []

        def opener(request, timeout=None):
            asked.append((request.full_url, request.headers))
            return Opened(PNG)
        pictures = feed.mine_pictures(self.event([{"kind": "image", "file": "p1", "caption": ""}, {"kind": "table"}]),
                                      "http://hub.example.com:8755", {"X-Diablo-Token": TOKEN}, opener)
        target = self.root / "cache" / "p1.png"
        self.assertEqual(pictures, [{"kind": "image", "src": target.as_uri(), "caption": ""}])
        self.assertEqual(target.read_bytes(), PNG)
        self.assertEqual(asked[0][0], "http://hub.example.com:8755/v1/files/p1")
        line = feed.words_line(self.event(), pictures)
        self.assertEqual(line["words"]["visuals"], pictures)

    def test_a_file_that_is_no_picture_is_left_out(self):
        pictures = feed.mine_pictures(self.event([{"kind": "image", "file": "p1", "name": "a.txt"}]), "http://hub.example.com:8755", {},
                                      lambda request, timeout=None: Opened(b"hi", "text/plain"))
        self.assertEqual(pictures, [])

    def test_words_without_pictures_are_as_before(self):
        self.assertNotIn("visuals", feed.words_line(self.event())["words"])

    def test_the_words_go_at_once_and_again_with_the_pictures(self):
        said, started = [], []
        with mock.patch.object(feed, "say", said.append), \
                mock.patch.object(feed.threading, "Thread", lambda target, daemon=None: mock.Mock(start=lambda: started.append(target))), \
                mock.patch.object(feed, "mine_pictures", return_value=[{"kind": "image", "src": "file:///tmp/p.png", "caption": ""}]):
            feed.say_words(self.event([{"kind": "image", "file": "p1"}]), "http://hub.example.com:8755", {})
            self.assertEqual(len(said), 1)
            self.assertNotIn("visuals", said[0]["words"])
            started[0]()
        self.assertEqual(said[1]["words"]["visuals"], [{"kind": "image", "src": "file:///tmp/p.png", "caption": ""}])


if __name__ == "__main__":
    unittest.main()
