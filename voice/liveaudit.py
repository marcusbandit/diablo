"""Outcome verification and private local audit log for computer control orders."""

import json
import os
import re
import subprocess
import time
from pathlib import Path

STATE_DIR = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "diablo"
AUDIT_FILE = "computer-audit.jsonl"

SITE_URLS = {
    "youtube": "https://www.youtube.com",
    "you tube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "github": "https://github.com",
    "reddit": "https://www.reddit.com",
    "twitch": "https://www.twitch.tv",
    "wikipedia": "https://en.wikipedia.org",
    "gmail": "https://mail.google.com",
    "spotify": "https://open.spotify.com",
    "netflix": "https://www.netflix.com",
}

_WATCH_CREATOR = re.compile(
    r"(?:\b(?:see|watch|(?:start\s+)?play(?:ing)?|put on|find|show me|open)\b.{0,40}?\b(?:something|a video|video|videos|anything|clip|episode|one)\s+(?:from|by|of)\s+|"
    r"\b(?:watch|play)\s+(?:some\s+)?(?:videos?\s+(?:from|by|of)\s+)?)"
    r"([A-Za-z0-9][A-Za-z0-9 _.'-]{1,50})",
    re.I,
)
_PLAY_TITLE = re.compile(
    r"\b(?:play|watch|open)\s+(?:his|her|their|the)\s+"
    r"(?!first\b|latest\b|newest\b|video\b|browser\b|tab\b|window\b|page\b|home\b)"
    r"([A-Za-z0-9][A-Za-z0-9 _.'-]{1,60}(?:,\s*(?:episode|ep\.?|part|season|chapter)\s*[a-z0-9]+)?)",
    re.I,
)
_SEE_MAKING = re.compile(
    r"\b(?:see|check|watch)\s+what\s+([A-Za-z0-9][A-Za-z0-9 _.'-]{1,40}?)\s+(?:has been|have been|is|was|'s)\s+(?:making|posting|uploading|doing|putting out|working on)\b",
    re.I,
)
_WATCH_INTENT = re.compile(
    r"\b(?:watch|(?:start\s+)?play(?:ing)?\s+(?:it|one|that|a video|the video|something|the first|the latest|the newest|another|his\b|her\b|their\b)|"
    r"(?:want|wanna|like)\s+to\s+(?:see|watch)\s+(?:something|what\s+\S+|(?:his|her|their|a|the)\s+[^.?!]{0,40}video\b)|"
    r"open\s+the\s+(?:first|latest|newest|top)\s+video|put on\s+a\s+video|find\s+(?:something\s+(?:from|else)|another\s+video))\b",
    re.I,
)
_FULLSCREEN_VIDEO = re.compile(r"\bfull\s?screen(?:[\s,]+(?:the|this|that))?(?:[\s,]+(?:video|player))?\b", re.I)
_FULLSCREEN_WINDOW = re.compile(r"\bfull\s?screen(?:[\s,]+(?:the|this|that))?[\s,]+(?:window|browser|app)\b", re.I)
_SITE_RE = re.compile(
    r"\b(?:go(?:\s+back)?\s+to|open(?: up)?|navigate to|visit|head to|pull up)\s+(?:the\s+)?(?:home(?:\s+(?:screen|page))?\s+(?:of|on)\s+)?"
    r"(youtube|you tube|google|github|reddit|twitch|wikipedia|gmail|spotify|netflix|[a-z0-9-]+(?:\.[a-z0-9-]+)+(?:/\S*)?)\b",
    re.I,
)
_TRAILING_CLAUSE = re.compile(r"\b(?:and|then)\s+(?:play|click|open|press|type|search|find|watch|scroll)\b.*$", re.I)
_CLEAN_TAIL = re.compile(r"\s+(?:and|then|on youtube|on twitch|please|now|for me)\b.*$", re.I)
_BROWSER_WORDS = ("browser", "zen", "firefox", "chrome", "chromium", "brave")


def _norm(text):
    return " ".join(re.findall(r"[a-z0-9]+", str(text or "").lower()))


def _clean_creator(raw):
    raw = _CLEAN_TAIL.sub("", str(raw or "").strip())
    raw = re.sub(r"[.?!,;]+$", "", raw).strip()
    if raw.lower() in ("youtube", "you tube", "it", "that", "something", "a video", "video", "my browser", "the browser"):
        return ""
    return raw


def infer_goal(text, partials=()):
    full = " ".join(str(text or "").split())
    combined = full or (partials[-1].get("text", "") if partials else "")
    site_match = _SITE_RE.search(combined)
    site = ""
    url = ""
    if site_match:
        raw_site = site_match.group(1).lower().strip(".")
        site = raw_site.replace(" ", "")
        url = SITE_URLS.get(raw_site) or (raw_site if "://" in raw_site else f"https://{raw_site}")
    title_match = _PLAY_TITLE.search(combined)
    video_title = _CLEAN_TAIL.sub("", title_match.group(1).strip()).strip(" .?!;,") if title_match else ""
    creator_match = _SEE_MAKING.search(combined) or _WATCH_CREATOR.search(combined)
    creator = _clean_creator(creator_match.group(1)) if creator_match else ""
    if video_title and creator and _norm(creator).startswith(("his ", "her ", "their ")):
        creator = ""
    if not creator and site in ("youtube", "twitch"):
        from_match = re.search(r"\b(?:from|by)\s+([A-Za-z0-9][A-Za-z0-9 _.'-]{1,40})", combined, re.I)
        if from_match:
            creator = _clean_creator(from_match.group(1))
    if _WATCH_INTENT.search(combined) or _SEE_MAKING.search(combined) or video_title or (site in ("youtube", "twitch") and creator):
        summary = f"Play {video_title}" if video_title else (f"Play a video from {creator}" if creator else "Play a video")
        if site:
            summary += f" on {site}"
        return {
            "kind": "watch_video",
            "site": site or "youtube",
            "url": url or SITE_URLS.get(site or "youtube", ""),
            "creator": creator,
            **({"title": video_title} if video_title else {}),
            "summary": summary,
        }
    if _FULLSCREEN_VIDEO.search(combined) and not _FULLSCREEN_WINDOW.search(combined):
        return {"kind": "fullscreen_video", "summary": "Fullscreen video"}
    if site:
        return {"kind": "open_site", "site": site, "url": url, "summary": f"Open {site}"}
    low = combined.lower()
    if re.search(r"\b(?:go to|switch to|focus|open)\s+(?:my\s+|the\s+)?(browser|zen|firefox|chrome|terminal|discord|spotify)\b", low):
        target = re.search(r"\b(?:go to|switch to|focus|open)\s+(?:my\s+|the\s+)?([a-z0-9 .-]+)", low).group(1).strip(" .?!")
        return {"kind": "focus_window", "target": target, "summary": f"Focus {target}"}
    if re.search(r"\b(?:pause|resume|play|next track|previous track|volume|mute|unmute)\b", low):
        return {"kind": "media_control", "summary": combined[:100]}
    if re.search(r"\b(?:type|write|enter)\b", low):
        return {"kind": "type_text", "summary": combined[:100]}
    return {"kind": "desktop_action", "summary": combined[:120] or "desktop action"}


def transcript_gaps(partials, final, goal=None):
    gaps = []
    final_norm = _norm(final)
    final_words = final_norm.split()
    longest = ""
    for item in partials or ():
        txt = item.get("text", "") if isinstance(item, dict) else str(item)
        if len(_norm(txt).split()) > len(_norm(longest).split()):
            longest = txt
        trail = _TRAILING_CLAUSE.search(txt)
        if trail:
            clause = trail.group(0).strip()
            clause_words = _norm(clause).split()
            if clause_words and not all(w in final_words for w in clause_words):
                msg = f"partial had clause missing from final: {clause}"
                if msg not in gaps:
                    gaps.append(msg)
    long_words = _norm(longest).split()
    if long_words and len(final_words) < len(long_words):
        missing = [w for w in long_words if w not in final_words]
        if missing:
            gaps.append(f"final dropped words seen in partials: {' '.join(missing[:8])}")
    if goal and goal.get("kind") == "watch_video" and not re.search(r"\bplay\b", str(final or ""), re.I):
        gaps.append("no explicit 'play' word in final transcript; watch_video inferred from intent")
    return gaps


def read_end_state(run=None):
    runner = run or (lambda cmd: subprocess.run(cmd, capture_output=True, text=True, timeout=3))
    state = {"window_class": "", "window_title": "", "window_address": "", "url": "", "fullscreen": False, "fullscreen_client": 0, "players": [], "checked_at": time.time()}
    try:
        done = runner(["hyprctl", "-j", "activewindow"])
        if done.returncode == 0 and done.stdout.strip():
            active = json.loads(done.stdout)
            if isinstance(active, dict):
                state["window_class"] = str(active.get("class") or "")
                state["window_title"] = str(active.get("title") or "")
                state["window_address"] = str(active.get("address") or "")
                state["fullscreen"] = bool(active.get("fullscreen"))
                state["fullscreen_client"] = int(active.get("fullscreenClient") or 0)
    except Exception:
        pass
    try:
        done = runner(["playerctl", "-a", "metadata", "--format", "{{playerInstance}}|{{status}}|{{artist}}|{{title}}|{{xesam:url}}"])
        if done.returncode == 0:
            for line in done.stdout.splitlines():
                parts = line.split("|", 4)
                if len(parts) == 5:
                    state["players"].append({
                        "player": parts[0].strip(),
                        "status": parts[1].strip(),
                        "artist": parts[2].strip(),
                        "title": parts[3].strip(),
                        "url": parts[4].strip(),
                    })
    except Exception:
        pass
    if not state["url"] and state["players"]:
        playing_url = next((p["url"] for p in state["players"] if p.get("status", "").lower() == "playing" and p.get("url")), "")
        any_url = next((p["url"] for p in state["players"] if p.get("url")), "")
        state["url"] = playing_url or any_url
    return state


def _looks_like_channel_or_listing(title, url):
    low_url = str(url or "").lower()
    low_title = str(title or "").lower()
    if any(tok in low_url for tok in ("/@", "/channel/", "/c/", "/user/", "/videos", "/results?", "search_query=")):
        return True
    if low_url.rstrip("/") in ("https://www.youtube.com", "https://youtube.com", "http://www.youtube.com"):
        return True
    if low_title.strip() in ("youtube", "home - youtube"):
        return True
    return False


def _creator_matches(creator, *fields):
    want = _norm(creator)
    if not want:
        return True
    compact_want = want.replace(" ", "")
    for field in fields:
        have = _norm(field)
        if not have:
            continue
        if want in have or compact_want in have.replace(" ", ""):
            return True
    return False


def _title_tokens(text):
    raw = _norm(text)
    raw = re.sub(r"\bepisodes?\b", "ep", raw)
    raw = re.sub(r"\bpart\b", "pt", raw)
    nums = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10"}
    stop = {"the", "a", "an", "of", "in", "on", "to", "for", "and", "video", "his", "her", "their"}
    return [nums.get(w, w) for w in raw.split() if w not in stop]


def _title_matches(want_title, *fields):
    want = _title_tokens(want_title)
    if not want:
        return True
    have = set()
    for field in fields:
        have.update(_title_tokens(field))
    if not have:
        return False
    hits = sum(1 for tok in want if tok in have)
    return hits >= max(1, (len(want) + 1) // 2) and all(tok in have for tok in want if tok.isdigit())


def _downgrade_on_failed_steps(verdict, reason, actions):
    failed = [a for a in (actions or ()) if not a.get("ok")]
    if verdict != "done" or not failed:
        return verdict, reason
    ok_count = sum(1 for a in actions if a.get("ok"))
    last_fail = str(failed[-1].get("detail") or failed[-1].get("step") or "a step failed")
    if ok_count > 0:
        return "partly_done", f"step failed: {last_fail}"
    return "failed", last_fail


def evaluate(goal, end_state, actions=()):
    kind = (goal or {}).get("kind") or "desktop_action"
    state = end_state or {}
    title = str(state.get("window_title") or "")
    url = str(state.get("url") or "")
    players = list(state.get("players") or [])

    if kind == "watch_video":
        creator = str(goal.get("creator") or "")
        want_title = str(goal.get("title") or "")
        playing = [p for p in players if str(p.get("status") or "").lower() == "playing"]
        video_playing = bool(state.get("video_playing")) or bool(playing)
        is_watch_url = "/watch" in url.lower() or any("/watch" in str(p.get("url") or "").lower() for p in playing)
        listing_only = _looks_like_channel_or_listing(title, url) and not is_watch_url
        if not video_playing:
            if listing_only or (creator and _creator_matches(creator, title, url)):
                return "failed", "opened channel or listing page only; no video is playing"
            return "failed", "no video is playing"
        if want_title:
            matched_title = any(
                _title_matches(want_title, p.get("title"), p.get("url"), title, url)
                for p in (playing or [{}])
            )
            if not matched_title:
                return "failed", f"playing video does not match requested title: {want_title}"
        if creator:
            matched = any(
                _creator_matches(creator, p.get("title"), p.get("artist"), p.get("url"), title, url)
                for p in (playing or [{}])
            )
            if not matched:
                if any(a.get("ok") for a in actions):
                    return "partly_done", f"a video is playing but does not clearly match {creator}"
                return "failed", f"playing video does not match {creator}"
        playing_title = (playing[0].get("title") if playing else "") or title or "video"
        return _downgrade_on_failed_steps("done", f"video is playing: {playing_title[:80]}", actions)

    if kind == "fullscreen_video":
        if bool(state.get("video_fullscreen")) or int(state.get("fullscreen_client") or 0) >= 2:
            return _downgrade_on_failed_steps("done", "video is fullscreen", actions)
        if state.get("fullscreen"):
            return "failed", "only the browser window toggled fullscreen, not the video player"
        return "failed", "video is not fullscreen"

    if kind == "open_site":
        site = _norm(goal.get("site"))
        if site and (site in _norm(title) or site in _norm(url)):
            return _downgrade_on_failed_steps("done", f"site open: {title or url}", actions)
        return "failed", f"expected {goal.get('site')} to be open, saw {title or 'nothing'}"

    if kind == "focus_window":
        target = _norm(goal.get("target"))
        win_class = _norm(state.get("window_class"))
        win_title = _norm(title)
        if target in _BROWSER_WORDS and any(b in win_class for b in _BROWSER_WORDS):
            return _downgrade_on_failed_steps("done", f"focused {state.get('window_class')}", actions)
        if target and (target in win_class or target in win_title):
            return _downgrade_on_failed_steps("done", f"focused {state.get('window_class') or title}", actions)
        return "failed", f"expected {goal.get('target')} focused, saw {state.get('window_class') or 'none'}"

    if actions:
        ok_count = sum(1 for a in actions if a.get("ok"))
        if ok_count == len(actions):
            return "done", f"{ok_count} action(s) completed"
        if ok_count > 0:
            return "partly_done", f"{ok_count} of {len(actions)} actions completed"
        return "failed", str(actions[-1].get("detail") or "action failed")
    return "failed", "no actions ran"


class AuditLog:
    def __init__(self, path=None):
        self.path = Path(path) if path else STATE_DIR / AUDIT_FILE

    def record(self, entry):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass
        return entry

    def recent(self, limit=20):
        if not self.path.exists():
            return []
        rows = []
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        for line in lines[-max(1, int(limit)):]:
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
        return rows


class OrderAudit:
    def __init__(self, order_id, source="live", log=None, clock=time.monotonic, wall=time.time):
        self.order_id = str(order_id)
        self.source = source
        self.log = log or AuditLog()
        self.clock = clock
        self.wall = wall
        self.started_at = clock()
        self.wall_at = wall()
        self.partials = []
        self.final = ""
        self.actions = []

    def add_partial(self, text):
        text = str(text or "").strip()
        if not text:
            return
        if self.partials and self.partials[-1]["text"] == text:
            return
        self.partials.append({"at_ms": round((self.clock() - self.started_at) * 1000), "text": text})

    def set_final(self, text):
        self.final = str(text or "").strip()

    def add_action(self, clause, step, ok, input_events=(), detail="", clause_end_ms=None):
        now_ms = round((self.clock() - self.started_at) * 1000)
        row = {
            "at_ms": now_ms,
            "clause": str(clause or ""),
            "step": str(step or ""),
            "ok": bool(ok),
            "detail": str(detail or ""),
            "input_events": list(input_events or ()),
        }
        if clause_end_ms is not None:
            row["delay_ms"] = max(0, now_ms - int(clause_end_ms))
        self.actions.append(row)
        return row

    def finish(self, end_state=None, persist=True):
        checked = read_end_state() if end_state is None else dict(end_state)
        goal = infer_goal(self.final, self.partials)
        gaps = transcript_gaps(self.partials, self.final, goal)
        verdict, reason = evaluate(goal, checked, self.actions)
        entry = {
            "id": self.order_id,
            "at": self.wall_at,
            "source": self.source,
            "heard": {
                "partials": list(self.partials),
                "final": self.final,
                "transcript_gaps": gaps,
            },
            "goal": goal,
            "actions": list(self.actions),
            "end_state": checked,
            "verdict": verdict,
            "reason": reason,
        }
        if persist:
            self.log.record(entry)
        return entry
