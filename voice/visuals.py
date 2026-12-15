"""A reply's visuals (hub/visuals.py) made ready for the bubbles beside the orb, on this machine.

A picture gets `src`, what the bubble loads: a file here as a file:// address, an http(s) address as it is, and one
from the hub's file store fetched into the cache first, since the hub wants its token in a header. A picture path
that is not on this machine is left out. An html page and a table are written under pages/ in the state dir, so the
central card shows them whole through the web view (presence/webcard.py); the bubble keeps `page`. Anything big
is cut to what the bubble shows, so presence.json stays small.
"""

import hashlib
import html
import json
import logging
import mimetypes
import os
from pathlib import Path
from urllib.parse import unquote

import httpx

from hub import visuals as hubvisuals

from . import presence

log = logging.getLogger("diablo.visuals")

CACHE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "diablo" / "visuals"
KEEP_IMAGES = 60
KEEP_PAGES = 20
IMAGE_BYTES = 20 * 1024 * 1024
FETCH_TIMEOUT_S = 20
ROWS_MOST = 50
ITEMS_MOST = 50
CODE_CHARS = 20000
VISUAL_BYTES = 64 * 1024
SUFFIXES = {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp",
            "image/svg+xml": ".svg", "image/bmp": ".bmp"}


def _keep_newest(folder, pattern, most):
    for stale in sorted(folder.glob(pattern), key=lambda p: p.stat().st_mtime)[:-most]:
        stale.unlink(missing_ok=True)


def _fetched(cfg, visual, client=None):
    file_id = "".join(ch for ch in str(visual.get("file") or "") if ch.isalnum() or ch in "-_")[:64]
    if not file_id:
        return None
    CACHE.mkdir(parents=True, exist_ok=True)
    found = next(iter(sorted(CACHE.glob(f"{file_id}.*"))), None)
    if found is not None:
        found.touch()
        return found
    url = f"{cfg['hub_url'].rstrip('/')}/v1/files/{file_id}"
    try:
        getter = client.get if client is not None else httpx.get
        reply = getter(url, headers={"X-Diablo-Token": cfg.get("hub_token", "")}, timeout=FETCH_TIMEOUT_S)
        reply.raise_for_status()
    except httpx.HTTPError as error:
        log.warning("picture %s not fetched: %s", file_id, error)
        return None
    if len(reply.content) > IMAGE_BYTES:
        return None
    kind = reply.headers.get("content-type", "").split(";")[0].strip().lower()
    suffix = SUFFIXES.get(kind) or Path(str(visual.get("name") or "")).suffix.lower() or ".png"
    if not kind.startswith("image/") and suffix not in SUFFIXES.values():
        return None
    target = CACHE / f"{file_id}{suffix}"
    tmp = CACHE / f".{file_id}.{os.getpid()}.part"
    tmp.write_bytes(reply.content)
    tmp.replace(target)
    _keep_newest(CACHE, "*.*", KEEP_IMAGES)
    return target


def _local(path):
    target = Path(os.path.expanduser(str(path or ""))).resolve()
    if not target.is_file():
        target = Path(os.path.expanduser(unquote(str(path or "")))).resolve()
    kind, _ = mimetypes.guess_type(target.name)
    if not target.is_file() or not (kind or "").startswith("image/") or target.stat().st_size > IMAGE_BYTES:
        return None
    return target


def image(cfg, visual, client=None):
    """{"kind": "image", "src", "caption"} for one picture, or None when it can not be shown here."""
    caption = str(visual.get("caption") or "")
    if visual.get("url"):
        url = str(visual["url"])
        return {"kind": "image", "src": url, "caption": caption} if url.lower().startswith(("https://", "http://")) else None
    target = _fetched(cfg, visual, client) if visual.get("file") else _local(visual.get("path"))
    return {"kind": "image", "src": target.as_uri(), "caption": caption} if target is not None else None


def page(text, title=""):
    """A page under pages/ named by what is in it, for the central card's web view. Its path."""
    folder = presence.STATE_DIR / "pages"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"visual{hashlib.sha256(text.encode()).hexdigest()[:20]}.html"
    if path.exists():
        path.touch()
    else:
        path.write_text(text)
    _keep_newest(folder, "visual*.html", KEEP_PAGES)
    return str(path)


def table_page(visual):
    """A table as a plain page; the web view gives tables the cards' accents."""
    cells = lambda row, tag: "".join(f"<{tag}>{html.escape(str(cell))}</{tag}>" for cell in row)
    head = visual.get("head") or []
    rows = [row for row in visual.get("rows") or [] if isinstance(row, list)]
    title = html.escape(str(visual.get("title") or ""))
    return ("<!doctype html><html><head><meta charset=\"utf-8\"><title>" + title + "</title></head><body>"
            + (f"<h3>{title}</h3>" if title else "") + "<table>"
            + (f"<thead><tr>{cells(head, 'th')}</tr></thead>" if head else "")
            + "<tbody>" + "".join(f"<tr>{cells(row, 'td')}</tr>" for row in rows) + "</tbody></table></body></html>")


def _small(visual):
    out = dict(visual)
    if isinstance(out.get("rows"), list):
        out["rows"] = out["rows"][:ROWS_MOST]
    if isinstance(out.get("items"), list):
        out["items"] = out["items"][:ITEMS_MOST]
    for key in ("code", "diff"):
        if isinstance(out.get(key), str):
            out[key] = out[key][:CODE_CHARS]
    if len(json.dumps(out)) > VISUAL_BYTES:
        out = {key: out[key] for key in ("kind", "title", "page") if key in out}
    return out


def ready(cfg, visuals, client=None):
    """The visuals as the bubble draws them, in order, those that can not be shown here left out."""
    out = []
    for visual in visuals or []:
        if not isinstance(visual, dict) or not visual.get("kind"):
            continue
        try:
            if visual["kind"] == "image":
                shown = image(cfg, visual, client)
            elif visual["kind"] == "html" and str(visual.get("html") or "").strip():
                shown = {"kind": "html", "title": str(visual.get("title") or ""), "page": page(str(visual["html"]))}
            elif visual["kind"] == "table":
                shown = _small(dict(visual, page=page(table_page(visual))))
            else:
                shown = _small(visual)
        except (OSError, ValueError, TypeError) as error:
            log.warning("a %s could not be shown: %s", visual.get("kind"), error)
            shown = None
        if shown is not None:
            out.append(shown)
    return out[:hubvisuals.VISUALS_MOST]
