"""An artifact on the desktop: the block of a reply opens as the thing itself in the central card (#1090). The hub makes the
page (hub/parts/artifacts/page.py) and presence/artifactpage.py fetches it for the web view."""

import base64
import importlib.util
import io
import json
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hub import streamer, web
from hub import visuals as hubvisuals
from hub.parts.artifacts import artifacts, media
from tests.test_artifacts import CHART, HEADERS, Case
from voice import visuals


def _presence(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "presence" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules), mock.patch.object(sys, "path", [str(ROOT / "presence"), *sys.path]):
        spec.loader.exec_module(module)
    return module


card = _presence("artifactpage")
TIMER = "<!doctype html><html><head><title>Tea</title></head><body><h1>Tea timer</h1><script>localStorage.setItem('cups', 1)</script></body></html>"
PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000")


class Desk(Case):
    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.object(card.busy, "config", return_value={"hub_url": "http://hub.example.com:8755/", "hub_token": HEADERS["X-Diablo-Token"]}))

    def opened(self, request, timeout=None):
        """The hub as the web view asks it."""
        reply = self.client.get(request.full_url.removeprefix("http://hub.example.com:8755"), headers={"X-Diablo-Token": request.get_header("X-diablo-token")})
        if reply.status_code != 200:
            raise urllib.error.HTTPError(request.full_url, reply.status_code, "", {}, None)
        return io.BytesIO(reply.content)

    def on_the_desk(self, visual):
        """What the central card draws for a visual of a reply, as presence/visuals.js names it."""
        return card.fetched(card.named(f"artifact:{visual['artifact']}"), self.opened)[0]

    def reply(self, turn):
        """The visuals of the reply to a turn, made ready by the ears."""
        return visuals.ready({}, hubvisuals.of_reply("Here it is.", artifacts.claim("main", 0, turn)))

    def test_a_web_page_shows_itself_when_made_and_its_newest_version_when_updated(self):
        self.call("artifact_create", turn="t1", kind="html", title="Tea timer", content=TIMER)
        [made] = self.reply("t1")
        first = self.on_the_desk(made)
        self.assertIn("<h1>Tea timer</h1>", first)
        self.assertIn("localStorage.setItem('cups', 1)", first)
        self.call("artifact_update", turn="t2", id=made["artifact"], base_version=1, edits=[{"find": "<h1>Tea timer</h1>", "replace": "<h1>Coffee timer</h1>"}])
        [updated] = self.reply("t2")
        self.assertEqual((updated["artifact"], updated["version"]), (made["artifact"], "v2"))
        for visual in (updated, made):
            self.assertIn("<h1>Coffee timer</h1>", self.on_the_desk(visual))

    def test_the_policy_stands_before_everything_the_page_brings(self):
        made = self.make("Tea", "<!-- <head> --><meta http-equiv=refresh content='0;url=https://example.com'><iframe src=x></iframe><script>x</script>", "html")
        page = self.on_the_desk({"artifact": made["id"]})
        self.assertTrue(page.startswith('<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src \'none\''))
        self.assertIn("connect-src 'none'", page)
        self.assertNotRegex(page, r"<iframe|http-equiv=refresh")
        self.assertIn(f"--bg:{hubvisuals.THEME['bg']};", page)

    def test_every_other_kind_is_readable_and_runs_no_script(self):
        shown = {
            "markdown": ("# Packing\n\n- socks\n", "<li>socks</li>"),
            "svg": ("<svg viewBox='0 0 9 9'><circle r='4'/></svg>", "<circle r='4'/>"),
            "chart": (json.dumps(CHART), "<rect "),
            "table": ('Tea,Cups\n"Green, mild",3\n<b>Black</b>,12\n', "<td>Green, mild</td><td class=number>3</td>"),
            "code": ("if a < b:\n    print('<b>')\n", "if a &lt; b:\n    print("),
        }
        for kind, (content, seen) in shown.items():
            page = self.on_the_desk({"artifact": self.make("Example", content, kind)["id"]})
            self.assertIn(seen, page, kind)
            self.assertNotIn("script-src", page, kind)
            self.assertNotRegex(page, r"<script|<b>", kind)

    def test_a_picture_and_a_video_come_along_whole(self):
        film = b"\x00\x00\x00\x18ftypmp42" + b"0" * 64
        with mock.patch.object(media, "still", return_value=b""):
            for kind, data, tag in (("image", PNG, '<img src="data:image/png;base64,'), ("video", film, '<video src="data:video/mp4;base64,')):
                page = self.on_the_desk({"artifact": self.make("Hills", json.dumps(media.keep(kind, data)), kind)["id"]})
                self.assertIn(tag + base64.b64encode(data).decode(), page)
        self.assertIn("media-src data:", page)

    def test_the_card_says_why_there_is_nothing(self):
        made = self.make("Tea", TIMER, "html")["id"]
        self.assertIn(card.WORDS["gone"], card.fetched("0" * 12, self.opened)[0])
        artifacts.change(made, deleted=True)
        self.assertIn(card.WORDS["gone"], card.fetched(made, self.opened)[0])
        blank = self.make("Costs", json.dumps({**CHART, "type": "pie", "series": [{"name": "one", "values": [0, 0]}]}), "chart")["id"]
        self.assertIn(card.WORDS["empty"], card.fetched(blank, self.opened)[0])

        def broken(problem):
            def opener(*_, **__):
                raise problem
            return opener
        self.assertIn(card.WORDS["away"], card.fetched(made, broken(urllib.error.URLError("no route")))[0])
        self.assertIn(card.WORDS["failed"], card.fetched(made, broken(urllib.error.HTTPError("", 500, "", {}, None)))[0])
        self.assertIn(card.WORDS["failed"], card.fetched(made, lambda *_, **__: io.BytesIO(b"<html>"))[0])

    def test_an_open_page_starts_over_for_a_new_version_only(self):
        made = self.make("Tea", TIMER, "html")["id"]
        first = card.fetched(made, self.opened)[1]
        artifacts.change(made, title="Tea time", pinned=True)
        self.assertTrue(card.stays(first, card.fetched(made, self.opened)[1]))
        self.assertTrue(card.stays(first, "away"))
        artifacts.update(made, first, content=TIMER.replace("Tea timer", "Coffee timer"))
        self.assertFalse(card.stays(first, card.fetched(made, self.opened)[1]))
        for had, got in ((first, "gone"), (first, "failed"), ("loading", first), ("loading", "away"), ("away", "away")):
            self.assertFalse(card.stays(had, got), (had, got))

    def test_a_table_is_split_as_in_the_web_app(self):
        cell = "x" * 200_000
        for content in ("Tea;Cups\r\nGreen;3\r\n", "\ufeffTea\tCups\nGreen\t3\n", "\ufeffTea,Cups\nGreen,3"):
            page = self.on_the_desk({"artifact": self.make("Tea", content, "table")["id"]})
            self.assertIn("<th>Tea</th><th class=number>Cups</th>", page)
            self.assertIn("<td>Green</td><td class=number>3</td>", page)
        self.assertIn(cell, self.on_the_desk({"artifact": self.make("Tea", f'Tea,Note\nGreen,"{cell}', "table")["id"]}))

    def test_only_an_id_names_an_artifact(self):
        for name in ("artifact:0123", "artifact:../settings", "/state/pages/visual1.html", "artifact:0123456789ab/x", "", None):
            self.assertEqual(card.named(name), "", name)

    def test_a_desk_on_stream_gets_it_without_his_details(self):
        spot = "12.34567, 45.67891"
        made = self.make("Notes", f"Meet at {spot} about tea.", "markdown")["id"]
        self.assertIn(spot, card.fetched(made, self.opened)[0])
        with mock.patch.object(streamer, "on", return_value=True), mock.patch.object(web, "desk_caller", return_value=True):
            page = card.fetched(made, self.opened)[0]
        self.assertNotIn(spot, page)
        self.assertIn("about tea", page)

    def test_an_open_card_hears_of_a_change(self):
        said = []
        stream = [f"data: {json.dumps({'kind': 'artifact', 'id': '0123456789ab', 'version': 2, 'deleted': False})}".encode()]

        class Stream(list):
            __enter__ = lambda self: self
            __exit__ = lambda self, *_: None
        feed = card.busy
        with mock.patch.object(feed.urllib.request, "urlopen", return_value=Stream(stream)), mock.patch.object(feed, "say", said.append), \
                mock.patch.object(feed, "change_watch"), mock.patch.object(feed, "watch_now", return_value={}), mock.patch.object(feed, "ask"), \
                mock.patch.object(feed, "check_load"), mock.patch.object(feed, "recheck"):
            feed.follow({"hub_url": "http://hub.example.com:8755", "hub_token": "x"})
        self.assertEqual(said, [{"artifact": ""}, {"artifact": "0123456789ab"}])


if __name__ == "__main__":
    unittest.main()
