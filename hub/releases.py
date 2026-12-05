"""The newest app releases, looked up on GitHub for apps that cannot read GitHub themselves.

Two feeds. The desktop app asks GET /v1/desktop/release for the newest `desktop-vX.Y.Z` release in
the private archive. The phone app asks GET /v1/app/release for the newest `app-vX.Y.Z` release in
this repo and downloads its APK from the hub with GET /v1/app/apk/<tag>, so the phone never needs
a GitHub token or a route to GitHub. The hub reads GitHub with its own access: github_token in
config.toml, else GITHUB_TOKEN, else the token of the logged-in gh CLI. Each list is cached for an
hour so a fleet of apps costs one API call, and the APK is kept on disk once fetched.
"""

import logging
import os
import re
import subprocess
import threading
import time
from pathlib import Path

import httpx

from .config import get_config

logger = logging.getLogger(__name__)

REPO = "marcusbandit/diablo-archive"  # the Qt desktop app and its releases stayed in the private archive
PREFIX = "desktop-v"
APP_REPO = "marcusbandit/diablo"
APP_PREFIX = "app-v"
APK_TYPE = "application/vnd.android.package-archive"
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


def fetch(repo=REPO):
    r = httpx.get(f"https://api.github.com/repos/{repo}/releases", params={"per_page": 50}, headers=_headers(), timeout=10)
    r.raise_for_status()
    data = r.json()
    return data if isinstance(data, list) else []


class Feed:
    """The releases of one repo whose tags start with one prefix, cached."""

    def __init__(self, repo, prefix):
        self.repo = repo
        self.prefix = prefix
        self._lock = threading.Lock()
        self._cache = {"at": 0.0, "value": None, "ok": False}

    def pick(self, releases, include_pre=False):
        """The newest published release, release candidates only when asked for."""
        best = None
        for rel in releases:
            if not isinstance(rel, dict) or rel.get("draft"):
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

    def reset(self):
        with self._lock:
            self._cache.update(at=0.0, value=None, ok=False)


DESKTOP = Feed(REPO, PREFIX)
APP = Feed(APP_REPO, APP_PREFIX)


def pick(releases, include_pre=False):
    return DESKTOP.pick(releases, include_pre)


def latest(include_pre=False, now=None, fetcher=None):
    return DESKTOP.latest(include_pre, now, fetcher)


def reset():
    DESKTOP.reset()
    APP.reset()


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
        return {"release": None, "checked": out["checked"], "ok": out["ok"]}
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
        "checked": out["checked"],
        "ok": out["ok"],
    }


def apk_dir():
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return Path(base) / "diablo" / "app-releases"


_apk_lock = threading.Lock()


def _cached(asset):
    target = apk_dir() / asset["name"]
    size = asset.get("size")
    return target.exists() and (not isinstance(size, int) or target.stat().st_size == size)


def download(asset, target):
    """Streams one release asset through GitHub's API, which also serves a private repo's assets."""
    tmp = target.with_name(target.name + ".part")
    with httpx.stream("GET", asset["api"], headers=_headers("application/octet-stream"), timeout=60, follow_redirects=True) as r:
        r.raise_for_status()
        with open(tmp, "wb") as f:
            for chunk in r.iter_bytes(1 << 16):
                f.write(chunk)
    size, got = asset.get("size"), tmp.stat().st_size
    if isinstance(size, int) and got != size:
        tmp.unlink(missing_ok=True)
        raise OSError(f"{asset['name']}: got {got} bytes, expected {size}")
    os.replace(tmp, target)


def apk(tag, downloader=None):
    """The APK of the newest app release on disk, fetched once; None when `tag` is not the newest.

    Only the newest release is served, so a phone can never be handed an older build."""
    release = APP.latest()["release"]
    asset = _apk(release)
    if not release or release["tag"] != tag or not asset:
        return None
    folder = apk_dir()
    target = folder / asset["name"]
    with _apk_lock:
        if _cached(asset):
            return target
        folder.mkdir(parents=True, exist_ok=True)
        (downloader or download)(asset, target)
        for old in folder.iterdir():
            if old != target:
                old.unlink(missing_ok=True)
        return target


_prefetching = set()
_prefetch_lock = threading.Lock()


def prefetch(tag):
    """Fetches the APK in the background, so a phone's download starts at once."""
    with _prefetch_lock:
        if tag in _prefetching:
            return
        _prefetching.add(tag)

    def run():
        try:
            apk(tag)
        except (httpx.HTTPError, OSError):
            logger.warning("could not fetch the app release %s", tag, exc_info=True)
        finally:
            with _prefetch_lock:
                _prefetching.discard(tag)

    threading.Thread(target=run, name=f"apk-{tag}", daemon=True).start()
