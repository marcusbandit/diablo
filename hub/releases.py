"""The newest app releases, looked up on GitHub for apps that cannot read GitHub themselves.

Two feeds. The desktop app asks GET /v1/desktop/release for the newest `desktop-vX.Y.Z` release in
the archive repo (DIABLO_ARCHIVE_REPO). The phone app asks GET /v1/app/release for the newest
`app-vX.Y.Z` release in the repo the hub follows (DIABLO_REPO), a release published once and hidden
again as a draft included, and downloads its APK from the hub with GET /v1/app/apk/<tag>, so the
phone never needs a GitHub token or a route to GitHub. The hub reads GitHub with its own access:
github_token in config.toml, else GITHUB_TOKEN, else the token of the logged-in gh CLI. Each list is
cached for an hour so a fleet of apps costs one API call, and the APK is kept on disk once fetched.
A feed whose repo is not set has no releases and never asks GitHub.

The APK of a new release is not on the hub until someone asks, and it takes some twenty seconds to
come from GitHub, twice as long as the phone's download waits for a byte. So it is
fetched once, by whoever asks first, and every phone that asks meanwhile is sent the bytes as they
land instead of waiting for the whole file.
"""

import logging
import os
import re
import subprocess
import threading
import time
from pathlib import Path

import httpx

from . import localenv
from .config import get_config

logger = logging.getLogger(__name__)

PREFIX = "desktop-v"
APP_PREFIX = "app-v"
APK_TYPE = "application/vnd.android.package-archive"
CHANGED = "## What changed"
TTL_S = 3600
FAIL_TTL_S = 300

_SEMVER = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+.*)?$")


def parse(version):
    m = _SEMVER.match(version or "")
    if not m:
        return None
    pre = tuple(m.group(4).split(".")) if m.group(4) else ()
    return int(m.group(1)), int(m.group(2)), int(m.group(3)), pre


def _pre_key(pre):
    if not pre:
        return (1,)
    return (0,) + tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in pre) + ((-1, 0, ""),)


def sort_key(version):
    p = parse(version)
    return (p[0], p[1], p[2], _pre_key(p[3])) if p else (-1, -1, -1, (0,))


def token():
    cfg = get_config()
    for value in (cfg.get("github_token"), (cfg.get("github") or {}).get("token") if isinstance(cfg.get("github"), dict) else None):
        if isinstance(value, str) and value.strip():
            return value.strip()
    if os.environ.get("GITHUB_TOKEN", "").strip():
        return os.environ["GITHUB_TOKEN"].strip()
    try:
        out = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    t = out.stdout.strip()
    return t if out.returncode == 0 and t else None


def _headers(accept="application/vnd.github+json"):
    headers = {"Accept": accept, "User-Agent": "diablo-hub", "X-GitHub-Api-Version": "2022-11-28"}
    t = token()
    if t:
        headers["Authorization"] = f"Bearer {t}"
    return headers


def desktop_repo():
    return localenv.github_repo(localenv.get("DIABLO_ARCHIVE_REPO"))


def app_repo():
    return localenv.github_repo()


def fetch(repo):
    if not repo:
        return []
    r = httpx.get(f"https://api.github.com/repos/{repo}/releases", params={"per_page": 100}, headers=_headers(), timeout=10)
    r.raise_for_status()
    data = r.json()
    return data if isinstance(data, list) else []


def changed(notes):
    """The one-liners under "## What changed" in a release's notes (app/scripts/what-changed.mjs)."""
    lines, inside = [], False
    for raw in str(notes or "").splitlines():
        line = raw.strip()
        if line.startswith("#"):
            inside = line == CHANGED
        elif inside and line.startswith("- ") and line[2:].strip():
            lines.append(line[2:].strip())
    return lines


class Feed:
    """The releases of one repo whose tags start with one prefix, cached. repo may be a function,
    read on every fetch, so a repo set in local.env needs no new Feed."""

    def __init__(self, repo, prefix, drafts=False):
        self._repo = repo
        self.prefix = prefix
        self.drafts = drafts
        self._lock = threading.Lock()
        self._cache = {"at": 0.0, "value": None, "ok": False}

    @property
    def repo(self):
        return self._repo() if callable(self._repo) else self._repo

    def counts(self, rel):
        """A published release, or for the app one published once and hidden again as a draft."""
        return isinstance(rel, dict) and (not rel.get("draft") or (self.drafts and bool(rel.get("published_at"))))

    def pick(self, releases, include_pre=False):
        """The newest release, release candidates only when asked for."""
        best = None
        for rel in releases:
            if not self.counts(rel):
                continue
            tag = rel.get("tag_name") or ""
            if not tag.startswith(self.prefix):
                continue
            version = tag[len(self.prefix):]
            parsed = parse(version)
            if not parsed or (parsed[3] and not include_pre):
                continue
            if best is None or sort_key(version) > sort_key(best["version"]):
                assets = [
                    {"name": a.get("name"), "url": a.get("browser_download_url"), "size": a.get("size"), "api": a.get("url")}
                    for a in rel.get("assets") or []
                    if isinstance(a, dict)
                ]
                best = {
                    "tag": tag,
                    "version": version,
                    "name": rel.get("name") or tag,
                    "notes": rel.get("body") or "",
                    "url": rel.get("html_url") or f"https://github.com/{self.repo}/releases/tag/{tag}",
                    "published": rel.get("published_at"),
                    "prerelease": bool(parsed[3]),
                    "assets": assets,
                }
        return best

    def latest(self, include_pre=False, now=None, fetcher=None):
        """The cached answer: {"release": {...} or None, "checked": epoch seconds, "ok": bool}."""
        now = time.time() if now is None else now
        with self._lock:
            ttl = TTL_S if self._cache["ok"] else FAIL_TTL_S
            fresh = self._cache["at"] and now - self._cache["at"] < ttl
            releases, ok, at = self._cache["value"], self._cache["ok"], self._cache["at"]
        if not fresh:
            try:
                releases, ok = (fetcher or (lambda: fetch(self.repo)))(), True
            except (httpx.HTTPError, ValueError, OSError):
                with self._lock:
                    releases = self._cache["value"] if self._cache["value"] is not None else []
                ok = False
            at = now
            with self._lock:
                self._cache.update(at=now, value=releases, ok=ok)
        return {"release": self.pick(releases or [], include_pre), "checked": at, "ok": ok}

    def changes(self):
        """[{version, lines}] of the cached releases that say what changed, newest first."""
        with self._lock:
            releases = self._cache["value"] or []
        out = []
        for rel in releases:
            if not self.counts(rel) or not (rel.get("tag_name") or "").startswith(self.prefix):
                continue
            version = rel["tag_name"][len(self.prefix):]
            parsed, lines = parse(version), changed(rel.get("body"))
            if parsed and not parsed[3] and lines:
                out.append({"version": version, "lines": lines})
        return sorted(out, key=lambda one: sort_key(one["version"]), reverse=True)

    def reset(self):
        with self._lock:
            self._cache.update(at=0.0, value=None, ok=False)


DESKTOP = Feed(desktop_repo, PREFIX)
APP = Feed(app_repo, APP_PREFIX, drafts=True)


def pick(releases, include_pre=False):
    return DESKTOP.pick(releases, include_pre)


def latest(include_pre=False, now=None, fetcher=None):
    return DESKTOP.latest(include_pre, now, fetcher)


def reset():
    DESKTOP.reset()
    APP.reset()
    with _fetch_lock:
        _fetches.clear()


def _apk(release):
    for asset in (release or {}).get("assets") or []:
        name = asset.get("name") or ""
        if name.endswith(".apk") and "/" not in name and asset.get("api"):
            return asset
    return None


def app_latest(now=None, fetcher=None):
    """The newest phone app release with an APK, as the phone reads it, and the APK fetched ahead."""
    out = APP.latest(now=now, fetcher=fetcher)
    release, asset = out["release"], _apk(out["release"])
    if not release or not asset:
        return {"release": None, "changes": [], "checked": out["checked"], "ok": out["ok"]}
    if not _cached(asset):
        prefetch(release["tag"])
    return {
        "release": {
            "tag": release["tag"],
            "version": release["version"],
            "name": release["name"],
            "notes": release["notes"],
            "published": release["published"],
            "apk": {"name": asset["name"], "size": asset.get("size")},
        },
        "changes": APP.changes(),
        "checked": out["checked"],
        "ok": out["ok"],
    }


def apk_dir():
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return Path(base) / "diablo" / "app-releases"


STALL_S = 60
FIRST_BYTES_S = 8


def _cached(asset):
    target = apk_dir() / asset["name"]
    size = asset.get("size")
    return target.exists() and (not isinstance(size, int) or target.stat().st_size == size)


def download(asset, target, progress=None):
    """Streams one release asset through GitHub's API, which also serves a private repo's assets.

    `progress` hears the bytes on disk so far, first with 0 once GitHub has answered."""
    tmp = target.with_name(target.name + ".part")
    with httpx.stream("GET", asset["api"], headers=_headers("application/octet-stream"), timeout=60, follow_redirects=True) as r:
        r.raise_for_status()
        with open(tmp, "wb") as f:
            got = 0
            if progress:
                progress(0)
            for chunk in r.iter_bytes(1 << 16):
                f.write(chunk)
                f.flush()
                got += len(chunk)
                if progress:
                    progress(got)
    size, got = asset.get("size"), tmp.stat().st_size
    if isinstance(size, int) and got != size:
        tmp.unlink(missing_ok=True)
        raise OSError(f"{asset['name']}: got {got} bytes, expected {size}")
    os.replace(tmp, target)


class Fetch:
    """One APK on its way from GitHub to disk, read by any number of phones as it lands."""

    def __init__(self, asset, target):
        self.asset = asset
        self.target = target
        self.part = target.with_name(target.name + ".part")
        self.size = asset.get("size") if isinstance(asset.get("size"), int) else None
        self._cond = threading.Condition()
        self.written = 0
        self.started = False
        self.done = False
        self.error = None

    def grew(self, written):
        with self._cond:
            self.written = written
            self.started = True
            self._cond.notify_all()

    def finish(self, error=None):
        with self._cond:
            self.done = True
            self.error = error
            self._cond.notify_all()

    def failed(self):
        """A fresh error for one waiter, so waiters never share a traceback."""
        return OSError(f"{self.asset['name']}: the fetch from GitHub failed: {self.error}")

    def wait(self, timeout=None, started=False):
        """Until the APK is on disk, or with `started` until its first bytes are; False on timeout."""
        with self._cond:
            return self._cond.wait_for(lambda: self.done or (started and self.started), timeout)

    def _open(self):
        try:
            return open(self.part, "rb")
        except FileNotFoundError:
            self.wait()
            if self.error:
                raise self.failed() from self.error
            return open(self.target, "rb")

    def stream(self, chunk=1 << 16):
        """The APK's bytes as they land, ending when the fetch does; raises when the fetch fails or stalls."""
        if not self.wait(STALL_S, started=True):
            raise OSError(f"{self.asset['name']}: GitHub did not start sending it")
        if self.error:
            raise self.failed() from self.error
        sent = 0
        with self._open() as f:
            while True:
                with self._cond:
                    if not self._cond.wait_for(lambda: self.done or self.written > sent, STALL_S):
                        raise OSError(f"{self.asset['name']}: stalled at {sent} bytes")
                    done, error = self.done, self.error
                if error:
                    raise self.failed() from error
                data = f.read(chunk)
                if data:
                    sent += len(data)
                    yield data
                elif done:
                    return
                else:
                    time.sleep(0.05)


_fetches = {}
_fetch_lock = threading.Lock()


def _newest(tag):
    """The APK asset of the newest app release and where it lives on disk; None when `tag` is not the newest."""
    release = APP.latest()["release"]
    asset = _apk(release)
    if not release or release["tag"] != tag or not asset:
        return None
    return asset, apk_dir() / asset["name"]


def _fetch(asset, target, downloader=None):
    """The fetch of `asset` under way, started when none is, so GitHub is asked once."""
    with _fetch_lock:
        running = _fetches.get(target)
        if running and not running.done:
            return running
        fetch = Fetch(asset, target)
        _fetches[target] = fetch
    threading.Thread(target=_run, args=(fetch, downloader), name=f"apk-{asset['name']}", daemon=True).start()
    return fetch


def _run(fetch, downloader):
    error = None
    try:
        if not _cached(fetch.asset):
            fetch.target.parent.mkdir(parents=True, exist_ok=True)
            (downloader or download)(fetch.asset, fetch.target, fetch.grew)
        newest = _apk(APP.latest()["release"])
        if newest and newest.get("name") == fetch.asset["name"]:
            with _fetch_lock:
                busy = {f.part for f in _fetches.values() if f is not fetch}
                for old in fetch.target.parent.iterdir():
                    if old != fetch.target and old not in busy:
                        old.unlink(missing_ok=True)
    except Exception as e:
        logger.warning("could not fetch the app release %s", fetch.asset["name"], exc_info=True)
        error = e
    finally:
        fetch.finish(error)
        with _fetch_lock:
            if _fetches.get(fetch.target) is fetch:
                del _fetches[fetch.target]


def apk(tag, downloader=None):
    """The APK of the newest app release on disk, fetched once; None when `tag` is not the newest.

    Only the newest release is served, so a phone can never be handed an older build."""
    found = _newest(tag)
    if not found:
        return None
    asset, target = found
    if _cached(asset):
        return target
    fetch = _fetch(asset, target, downloader)
    fetch.wait()
    if fetch.error:
        raise fetch.failed() from fetch.error
    return target


def serve(tag, downloader=None, wait_s=FIRST_BYTES_S):
    """What a phone asking for `tag` is sent: the APK's path once it is on disk, else the fetch under
    way to read as it lands. None when `tag` is not the newest. Raises when GitHub refuses it."""
    found = _newest(tag)
    if not found:
        return None
    asset, target = found
    if _cached(asset):
        return target
    fetch = _fetch(asset, target, downloader)
    fetch.wait(wait_s, started=True)
    if fetch.done:
        if fetch.error:
            raise fetch.failed() from fetch.error
        return target
    return fetch


def prefetch(tag):
    """Starts fetching the APK in the background, so a phone's download starts at once."""
    found = _newest(tag)
    if found and not _cached(found[0]):
        _fetch(*found)
