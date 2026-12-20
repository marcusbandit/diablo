import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx

from hub import releases
from tests.test_hub_api import HEADERS, ApiCase


def rel(tag, draft=False, body="notes", assets=(), hidden=False):
    return {
        "tag_name": tag,
        "draft": draft or hidden,
        "name": f"Diablo desktop {tag}",
        "body": body,
        "html_url": f"https://github.com/you/diablo/releases/tag/{tag}",
        "published_at": None if draft else "2026-11-10T12:00:00Z",
        "assets": [
            {"name": a, "browser_download_url": f"https://example/{a}", "url": f"https://api.example/assets/{a}", "size": 4}
            for a in assets
        ],
    }


LIST = [
    rel("phone-v9.0.0"),
    rel("v2.0"),
    rel("desktop-v0.2.0"),
    rel("desktop-v1.0.0", body="### Added\n- all of it", assets=["Diablo-1.0.0-x86_64.AppImage"]),
    rel("desktop-v1.1.0-rc.1"),
    rel("desktop-v2.0.0", draft=True),
    rel("desktop-vbogus"),
]


class TestPick(unittest.TestCase):
    def setUp(self):
        releases.reset()

    def test_the_newest_published_desktop_release_wins(self):
        best = releases.pick(LIST)
        self.assertEqual(best["version"], "1.0.0")
        self.assertEqual(best["notes"], "### Added\n- all of it")
        self.assertEqual(best["assets"][0]["name"], "Diablo-1.0.0-x86_64.AppImage")
        self.assertFalse(best["prerelease"])

    def test_release_candidates_only_when_asked(self):
        self.assertEqual(releases.pick(LIST, include_pre=True)["version"], "1.1.0-rc.1")

    def test_semver_order(self):
        chain = ["1.0.0-alpha", "1.0.0-alpha.1", "1.0.0-beta", "1.0.0-beta.2", "1.0.0-beta.11", "1.0.0-rc.1", "1.0.0", "1.0.1", "1.10.0"]
        keys = [releases.sort_key(v) for v in chain]
        self.assertEqual(keys, sorted(keys))

    def test_no_desktop_release_is_none(self):
        self.assertIsNone(releases.pick([rel("phone-v1.0.0")]))

    def test_answers_are_cached_and_failures_keep_the_last_list(self):
        calls = []

        def ok():
            calls.append(1)
            return LIST

        def down():
            raise httpx.ConnectError("offline")

        first = releases.latest(now=1000, fetcher=ok)
        self.assertTrue(first["ok"])
        releases.latest(now=1500, fetcher=ok)
        self.assertEqual(len(calls), 1)
        stale = releases.latest(now=1000 + releases.TTL_S + 1, fetcher=down)
        self.assertFalse(stale["ok"])
        self.assertEqual(stale["release"]["version"], "1.0.0")


class TestEndpoint(ApiCase):
    def setUp(self):
        super().setUp()
        releases.reset()

    def test_needs_a_token(self):
        self.assertEqual(self.client.get("/v1/desktop/release").status_code, 403)

    def test_answers_with_the_newest_release(self):
        with mock.patch.object(releases, "fetch", return_value=LIST):
            r = self.client.get("/v1/desktop/release", headers=HEADERS)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["release"]["tag"], "desktop-v1.0.0")
        self.assertTrue(r.json()["ok"])

    def test_github_down_is_an_empty_answer_not_an_error(self):
        with mock.patch.object(releases, "fetch", side_effect=httpx.ConnectError("offline")):
            r = self.client.get("/v1/desktop/release", headers=HEADERS)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["release"], None)
        self.assertFalse(r.json()["ok"])


APP_LIST = [
    rel("desktop-v9.0.0", assets=["Diablo.AppImage"]),
    rel("app-v0.12.0", assets=["diablo-next-0.12.0.apk"]),
    rel("app-v0.13.0", assets=["diablo-next-0.13.0.apk", "notes.txt"]),
    rel("app-v0.14.0", hidden=True, assets=["diablo-next-0.14.0.apk"]),
    rel("app-v0.15.0-rc.1", assets=["diablo-next-0.15.0-rc.1.apk"]),
]


class TestAppFeed(ApiCase):
    def setUp(self):
        super().setUp()
        releases.reset()
        state = mock.patch.dict("os.environ", {"XDG_STATE_HOME": self.tmp.name})
        state.start()
        self.addCleanup(state.stop)
        self.fetched = []

    def downloader(self, asset, target, progress=None):
        self.fetched.append(asset["name"])
        target.write_bytes(b"apk!")

    def test_the_newest_app_release_with_its_apk_hidden_ones_included(self):
        with mock.patch.object(releases, "prefetch") as ahead:
            out = releases.app_latest(fetcher=lambda: APP_LIST)
        self.assertEqual(out["release"]["tag"], "app-v0.14.0")
        self.assertEqual(out["release"]["apk"], {"name": "diablo-next-0.14.0.apk", "size": 4})
        self.assertEqual(out["release"]["published"], "2026-11-10T12:00:00Z")
        self.assertNotIn("assets", out["release"])
        ahead.assert_called_once_with("app-v0.14.0")

    def test_a_published_release_wins_over_an_older_hidden_one(self):
        listed = APP_LIST + [rel("app-v0.16.0", assets=["diablo-next-0.16.0.apk"])]
        with mock.patch.object(releases, "prefetch"):
            self.assertEqual(releases.app_latest(fetcher=lambda: listed)["release"]["tag"], "app-v0.16.0")

    def test_a_draft_never_published_is_left_out(self):
        for staged in (rel("app-v0.16.0", draft=True), rel("app-v0.16.0", draft=True, assets=["diablo-next-0.16.0.apk"])):
            releases.reset()
            with mock.patch.object(releases, "prefetch"):
                self.assertEqual(releases.app_latest(fetcher=lambda: APP_LIST + [staged])["release"]["tag"], "app-v0.14.0")

    def test_the_desktop_feed_still_skips_drafts(self):
        self.assertIsNone(releases.DESKTOP.pick([rel("desktop-v3.0.0", hidden=True, assets=["Diablo.AppImage"])]))

    def test_what_changed_comes_from_every_release_that_says_so(self):
        said = [
            rel("app-v0.13.0", body="## What changed\n\n- Lamps answer faster\n- Minor UI fixes\n\n## What's Changed\n* feat: a thing by @someone\n- not this",
                assets=["diablo-next-0.13.0.apk"]),
            rel("app-v0.9.0", body="## What changed\r\n- Groceries remember the shop\r\n"),
            rel("app-v0.10.0", body="## What's Changed\n* feat: only for coders"),
            rel("app-v0.14.0", body="## What changed\n- Not out yet", draft=True),
            rel("app-v0.11.0", body="## What changed\n- Hidden but still told", hidden=True),
            rel("desktop-v1.0.0", body="## What changed\n- Another app"),
        ]
        with mock.patch.object(releases, "prefetch"):
            out = releases.app_latest(fetcher=lambda: said)
        self.assertEqual(out["changes"], [
            {"version": "0.13.0", "lines": ["Lamps answer faster", "Minor UI fixes"]},
            {"version": "0.11.0", "lines": ["Hidden but still told"]},
            {"version": "0.9.0", "lines": ["Groceries remember the shop"]},
        ])

    def test_a_release_without_an_apk_is_no_release(self):
        with mock.patch.object(releases, "prefetch"):
            self.assertIsNone(releases.app_latest(fetcher=lambda: [rel("app-v1.0.0")])["release"])

    def test_the_apk_is_fetched_once_and_older_ones_go(self):
        releases.APP.latest(fetcher=lambda: APP_LIST)
        folder = releases.apk_dir()
        folder.mkdir(parents=True)
        (folder / "diablo-next-0.12.0.apk").write_bytes(b"old")
        path = releases.apk("app-v0.14.0", downloader=self.downloader)
        self.assertEqual(path.read_bytes(), b"apk!")
        self.assertEqual(releases.apk("app-v0.14.0", downloader=self.downloader), path)
        self.assertEqual(self.fetched, ["diablo-next-0.14.0.apk"])
        self.assertEqual([p.name for p in folder.iterdir()], ["diablo-next-0.14.0.apk"])

    def test_only_the_newest_release_is_served(self):
        releases.APP.latest(fetcher=lambda: APP_LIST)
        self.assertIsNone(releases.apk("app-v0.12.0", downloader=self.downloader))
        self.assertIsNone(releases.apk("app-v0.13.0", downloader=self.downloader))
        self.assertIsNone(releases.apk("app-v0.15.0-rc.1", downloader=self.downloader))
        self.assertEqual(self.fetched, [])

    def test_a_draft_apk_comes_through_the_api_with_the_token(self):
        seen = []

        def github(request):
            seen.append((request.url.host, request.headers.get("authorization"), request.headers.get("accept")))
            if request.url.host == "api.github.com":
                return httpx.Response(302, headers={"Location": "https://objects.example.com/apk?signature=abc"})
            return httpx.Response(200, content=b"apk!")

        def stream(method, url, headers=None, timeout=None, follow_redirects=False):
            client = httpx.Client(transport=httpx.MockTransport(github), follow_redirects=follow_redirects)
            self.addCleanup(client.close)
            return client.stream(method, url, headers=headers, timeout=timeout)

        asset = {"name": "diablo-next-0.14.0.apk", "api": "https://api.github.com/repos/example/app/releases/assets/7", "size": 4}
        target = Path(self.tmp.name) / asset["name"]
        with mock.patch.object(releases, "token", return_value="gh-test-token"), mock.patch.object(releases.httpx, "stream", side_effect=stream):
            releases.download(asset, target)
        self.assertEqual(target.read_bytes(), b"apk!")
        self.assertEqual(seen[0], ("api.github.com", "Bearer gh-test-token", "application/octet-stream"))
        self.assertEqual(seen[1][:2], ("objects.example.com", None))

    def test_endpoints(self):
        self.assertEqual(self.client.get("/v1/app/release").status_code, 403)
        self.assertEqual(self.client.get("/v1/app/apk/app-v0.13.0").status_code, 403)
        with mock.patch.object(releases, "fetch", return_value=APP_LIST), mock.patch.object(releases, "download", side_effect=self.downloader), mock.patch.object(releases, "prefetch"):
            r = self.client.get("/v1/app/release", headers=HEADERS)
            self.assertEqual(r.json()["release"]["version"], "0.14.0")
            apk = self.client.get("/v1/app/apk/app-v0.14.0", headers=HEADERS)
            self.assertEqual(apk.status_code, 200)
            self.assertEqual(apk.content, b"apk!")
            self.assertEqual(apk.headers["content-type"], releases.APK_TYPE)
            self.assertEqual(self.client.get("/v1/app/apk/app-v0.13.0", headers=HEADERS).status_code, 404)

    def test_github_refusing_the_apk_is_a_502(self):
        def broken(asset, target, progress=None):
            raise httpx.HTTPStatusError("no", request=httpx.Request("GET", "https://api.example"), response=httpx.Response(404))

        with mock.patch.object(releases, "fetch", return_value=APP_LIST), mock.patch.object(releases, "download", side_effect=broken), mock.patch.object(releases, "prefetch"):
            self.assertEqual(self.client.get("/v1/app/apk/app-v0.14.0", headers=HEADERS).status_code, 502)


class TestApkOnItsWay(ApiCase):
    """A phone asking while the hub still fetches the APK from GitHub is sent the bytes as they land."""

    def setUp(self):
        super().setUp()
        releases.reset()
        state = mock.patch.dict("os.environ", {"XDG_STATE_HOME": self.tmp.name})
        state.start()
        self.addCleanup(state.stop)
        releases.APP.latest(fetcher=lambda: [rel("app-v1.0.0", assets=["diablo-next-1.0.0.apk"])])
        self.go = threading.Event()
        self.calls = 0

    def slow(self, asset, target, progress=None):
        self.calls += 1
        part = target.with_name(target.name + ".part")
        with open(part, "wb") as f:
            progress(0)
            f.write(b"ap")
            f.flush()
            progress(2)
            self.go.wait(5)
            f.write(b"k!")
            f.flush()
            progress(4)
        part.replace(target)

    def test_the_first_bytes_go_out_before_github_is_done(self):
        out = releases.serve("app-v1.0.0", downloader=self.slow)
        self.assertIsInstance(out, releases.Fetch)
        self.assertEqual(out.size, 4)
        chunks = out.stream()
        self.assertEqual(next(chunks), b"ap")
        self.assertFalse(out.done)
        self.go.set()
        self.assertEqual(b"".join(chunks), b"k!")
        self.assertEqual(releases.serve("app-v1.0.0", downloader=self.slow).read_bytes(), b"apk!")
        self.assertEqual(self.calls, 1)

    def test_everyone_asking_meanwhile_shares_one_fetch(self):
        first = releases.serve("app-v1.0.0", downloader=self.slow)
        releases.prefetch("app-v1.0.0")
        second = releases.serve("app-v1.0.0", downloader=self.slow)
        self.assertIs(first, second)
        self.go.set()
        self.assertEqual(b"".join(first.stream()), b"apk!")
        self.assertEqual(b"".join(second.stream()), b"apk!")
        self.assertEqual(self.calls, 1)

    def test_github_failing_midway_breaks_the_stream(self):
        def dies(asset, target, progress=None):
            part = target.with_name(target.name + ".part")
            with open(part, "wb") as f:
                progress(0)
                f.write(b"ap")
                f.flush()
                progress(2)
                self.go.wait(5)
            raise httpx.ReadError("gone")

        out = releases.serve("app-v1.0.0", downloader=dies)
        chunks = out.stream()
        self.assertEqual(next(chunks), b"ap")
        self.go.set()
        with self.assertRaises(OSError) as raised:
            next(chunks)
        self.assertIsInstance(raised.exception.__cause__, httpx.ReadError)
        self.assertFalse(releases.apk_dir().joinpath("diablo-next-1.0.0.apk").exists())

    def test_an_older_fetch_finishing_last_leaves_the_newest_apk(self):
        folder = releases.apk_dir()
        folder.mkdir(parents=True)
        (folder / "diablo-next-0.9.0.apk.part").write_bytes(b"old")
        newest = folder / "diablo-next-1.0.0.apk"
        newest.write_bytes(b"apk!")
        old = {"name": "diablo-next-0.9.0.apk", "api": "https://api.example/old", "size": 3}

        def finish_old(asset, target, progress=None):
            target.with_name(target.name + ".part").replace(target)

        fetch = releases._fetch(old, folder / old["name"], finish_old)
        fetch.wait(5)
        self.assertIsNone(fetch.error)
        self.assertEqual(newest.read_bytes(), b"apk!")

    def test_a_cold_apk_through_the_endpoint(self):
        threading.Timer(0.3, self.go.set).start()
        with mock.patch.object(releases, "download", side_effect=self.slow):
            r = self.client.get("/v1/app/apk/app-v1.0.0", headers=HEADERS)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.content, b"apk!")
        self.assertEqual(r.headers["content-type"], releases.APK_TYPE)
        self.assertEqual(r.headers["content-length"], "4")


class TestFeedRepo(unittest.TestCase):
    def test_a_feed_with_no_repo_set_never_asks_github(self):
        feed = releases.Feed(lambda: "", releases.APP_PREFIX)
        with mock.patch.object(releases.httpx, "get", side_effect=AssertionError("asked GitHub")):
            out = feed.latest()
        self.assertIsNone(out["release"])

    def test_the_app_feed_reads_the_repo_the_hub_follows(self):
        answer = mock.Mock(json=lambda: [rel("app-v1.0.0", assets=["diablo-next-1.0.0.apk"])])
        with mock.patch.dict("os.environ", {"DIABLO_REPO": "you/diablo", "DIABLO_ARCHIVE_REPO": "you/archive"}), \
                mock.patch.object(releases.httpx, "get", return_value=answer) as get:
            releases.fetch(releases.APP.repo)
            releases.fetch(releases.DESKTOP.repo)
        self.assertEqual([c.args[0] for c in get.call_args_list],
                         ["https://api.github.com/repos/you/diablo/releases", "https://api.github.com/repos/you/archive/releases"])

    def test_unset_repos_are_empty(self):
        with mock.patch.dict("os.environ", {"DIABLO_REPO": "", "DIABLO_ARCHIVE_REPO": ""}):
            self.assertEqual(releases.APP.repo, "")
            self.assertEqual(releases.DESKTOP.repo, "")


if __name__ == "__main__":
    unittest.main()
