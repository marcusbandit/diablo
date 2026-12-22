"""Incremental mid-speech clause extraction for live computer control."""

import difflib
import re

from ... import liveaudit

KNOWN_SITES = liveaudit.SITE_URLS
_SITE_NAMES = "|".join(sorted((re.escape(k) for k in KNOWN_SITES), key=len, reverse=True))
_DOMAIN = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.(?:com|org|net|io|tv|dev|app|dk|co|uk|gg|me|ai|edu|gov))(?:/[^\s,;.!?]*)?"

_SITE_HOME = re.compile(
    rf"\b(?:go(?:\s+back)?\s+to|open(?: up)?|navigate to|visit|head(?:\s+back)?\s+to|pull up|load)\s+(?:the\s+)?(?:home(?:\s+(?:screen|page))?\s+(?:of|on)\s+)?(?P<site>{_SITE_NAMES})(?:\s+home(?:\s+(?:screen|page))?)?\b",
    re.I,
)
_OPEN_URL = re.compile(
    rf"\b(?:go to|open(?: up)?|navigate to|visit|head to|pull up|load)\s+(?:the\s+)?(?P<site>{_SITE_NAMES}|{_DOMAIN})\b",
    re.I,
)
_OPEN_APP = re.compile(
    r"\b(?:go to|switch to|open(?: up)?|focus|bring up)\s+(?:my\s+|the\s+)?"
    r"(?P<app>browser|web browser|zen|firefox|chrome|chromium|brave|terminal|foot|ghostty|kitty|discord|vesktop|spotify|files|obsidian)\b",
    re.I,
)
_SEE_MAKING = re.compile(
    r"\b(?:see|check|watch)\s+what\s+(?P<query>[a-z0-9][a-z0-9 _.'-]{0,40}?)\s+(?:has been|have been|is|was|'s)\s+(?:making|posting|uploading|doing|putting out|working on)\b",
    re.I,
)
_SEARCH = re.compile(
    r"(?:\b(?:find|see|watch|show me|look for|get|(?:start\s+)?play(?:ing)?|put on)\s+(?:something|a video|videos?|anything|a clip|one|the latest(?: video)?|the newest(?: video)?)\s+(?:from|by|of)\s+|"
    r"\b(?:search(?: for)?|look up|find)\s+(?:the\s+)?(?:channel\s+)?)"
    r"(?P<query>(?:[^.?!,;]|,(?=\s*(?:episode|ep\.?|part|pt\.?|season|chapter|#?\d+)\b))+)",
    re.I,
)
_PLAY_SPECIFIC = re.compile(
    r"\b(?:and\s+|then\s+)?(?:(?:start\s+)?play(?:ing)?|watch|put on)\s+"
    r"(?P<poss>his|her|their)\s+"
    r"(?P<title>(?:[^.?!,;]|,(?=\s*(?:episode|ep\.?|part|pt\.?|season|chapter|#?\d+)\b))+)",
    re.I,
)
_SEE_POSS_VIDEO = re.compile(
    r"\b(?:(?:want|wanna|like)\s+to\s+)?(?:see|watch|play|open)\s+(?:his|her|their)\s+"
    r"(?:most\s+\w+|latest|newest|best|top|first|newest|popular)\s+video\b",
    re.I,
)
_PLAY_OTHER = re.compile(
    r"\b(?:and\s+|then\s+)?(?:find|play|watch|pick|put on|open)\s+(?:something else|another(?:\s+(?:video|one))?|a different(?:\s+(?:video|one))?)\b",
    re.I,
)
_PLAY = re.compile(
    r"\b(?:and\s+|then\s+)?(?:play\s+(?:it|one|that|that one|a video|the video|something|the first(?: one| video)?|the latest(?: one| video)?|the newest(?: one| video)?)|"
    r"watch\s+(?:it|one|that|the first(?: one| video)?|the latest(?: one| video)?)|"
    r"(?:open|click)\s+the\s+(?:first|top|latest|newest)\s+video(?:\s+(?:you\s+find|there|on\s+screen))?|"
    r"put\s+it\s+on)\b",
    re.I,
)
_QUERY_BOUNDARY = re.compile(
    r"\s+(?:(?:and\s+|then\s+)?(?:play\b|watch\b|open\b|click\b|press\b|scroll\b|type\b|go\s+to\b|switch\s+to\b|close\b|put\s+it\s+on\b|turn\s+(?:the\s+)?volume\b|make\s+it\b|full\s?screen\b|pause\b)|"
    r"and\s+(?:show|find|search|go|switch|turn|make|full\s?screen|pause)\b|"
    r"then\s+|on\s+(?:youtube|twitch|google)\b|please\b|now\b|because\b|so\s+i\b)",
    re.I,
)
_FULLSCREEN = re.compile(
    r"\b(?:(?:make|put)\s+(?:(?:the|this|that)\s+)?(?P<pre>video|player|window|browser|app|it)\s+(?:in(?:to)?\s+)?full\s?screen|"
    r"full\s?screen(?:[\s,]+(?:the|this|that))?(?:[\s,]+(?P<post>video|player|window|browser|app|it))?)\b",
    re.I,
)
_MEDIA_PAUSE = re.compile(
    r"\b(?:you\s+can\s+|can\s+you\s+|please\s+)?(?P<verb>pause|resume|unpause)(?:\s+(?:the|that|this)\s+(?:video|music|song|track|player|youtube)|\s+(?:it|that|this))?\b",
    re.I,
)
_SEEK_CMD = re.compile(
    r"\b(?:(?P<back10>(?:rewind|skip back|go back)\s+(?:ten|10)\s*(?:seconds?|secs?))|"
    r"(?P<fwd10>(?:fast forward|skip (?:forward|ahead)|go forward)\s+(?:ten|10)\s*(?:seconds?|secs?))|"
    r"(?P<back>(?:rewind|skip back|seek back))|"
    r"(?P<fwd>(?:fast forward|skip (?:forward|ahead)|seek forward))|"
    r"(?P<fback>(?:previous|last)\s+frame)|"
    r"(?P<ffwd>next\s+frame))\b",
    re.I,
)
_KEY_CMD = re.compile(
    r"\b(?P<cmd>new tab|next tab|previous tab|reopen tab|reload|refresh|go back|page up|page down|volume up|volume down|turn (?:the )?volume up|turn (?:the )?volume down|mute|unmute)\b",
    re.I,
)
_WORKSPACE = re.compile(r"\b(?:workspace|desktop)\s+(?P<num>10|[1-9]|one|two|three|four|five|six|seven|eight|nine|ten)\b", re.I)
_WS_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_FILLER_QUERY = frozenset((
    "something", "something else", "else", "anything", "another", "another one", "another video",
    "a", "the", "my", "to", "for", "from", "by", "of", "video", "videos", "channel", "on", "youtube", "it", "that",
    "me", "us", "you", "him", "her", "them", "this", "here", "there", "out", "what", "where", "who", "how", "why",
    "one", "some", "more", "all", "up", "down", "back", "now", "please", "just", "his", "their",
))
_DESCRIPTORS = frozenset((
    "newest", "latest", "new", "last", "recent", "most", "version", "episode", "episodes", "video", "videos", "one", "first", "top",
    "best", "popular", "the", "a", "an", "of", "his", "her", "their", "its", "from", "by",
))
_VAGUE = frozenset((
    "newest", "latest", "recent", "version", "episode", "episodes", "video", "videos", "me", "the", "a", "an", "of", "from", "by",
    "something", "anything", "else", "another", "some", "more", "this", "that", "it", "one", "please", "just",
))
_RECENT = frozenset(("newest", "latest", "recent", "version", "episode", "episodes", "video", "videos"))
_JOINS = frozenset(("the", "a", "an", "of", "from", "by", "his", "her", "their", "its", "most", "new", "last"))
_STILL_TALKING = re.compile(r"^\s*(?:\.\.\.|\u2026)")
_TRAILING = re.compile(r"(?:\s+(?:and|then|please|also|so|but|while|og|så))+\s*$", re.I)
_LEADING = re.compile(r"^(?:(?:me|for me|for us)\s+)+")
_WATCH_TRIGGER = re.compile(
    r"\b(?:see|watch|(?:start\s+)?play(?:ing)?|put on)\s+(?:something|a video|videos?|anything|a clip|one|the latest(?: video)?|the newest(?: video)?)\s+(?:from|by|of)\b",
    re.I,
)


def norm_key(text):
    return " ".join(re.findall(r"[a-z0-9]+", str(text or "").lower()))


def already_acted(key, acted_keys):
    kind, val = key
    for old_kind, old_val in acted_keys:
        if old_kind != kind:
            continue
        if old_val == val:
            return True
        if kind == "fullscreen":
            return True
        if kind in ("search", "play_video") and old_val and val:
            a, b = old_val.replace(" ", ""), val.replace(" ", "")
            if a == b or difflib.SequenceMatcher(None, a, b).ratio() >= 0.85:
                return True
    return False


def is_filler(query):
    """Nothing in it but words like "the newest version": it names no one and nothing to look for yet."""
    words = norm_key(query).split()
    return not words or norm_key(query) in _FILLER_QUERY or all(w in _VAGUE for w in words)


def subject(query):
    """Who or what a search is about, without "newest episode": "Example Show newest episode" is Example Show. Only a run of
    such words with a word like newest or episode in it goes, so "Top Gear" and "Formula One" keep their names."""
    words = str(query or "").split()
    keys = [norm_key(w) for w in words]
    head = 0
    while head < len(words) and keys[head] in _DESCRIPTORS:
        head += 1
    recent = [at for at in range(head) if keys[at] in _RECENT]
    if recent:
        cut = recent[-1] + 1
        while cut < head and keys[cut] in _JOINS:
            cut += 1
        words, keys = words[cut:], keys[cut:]
    tail = len(words)
    while tail and keys[tail - 1] in _DESCRIPTORS:
        tail -= 1
    recent = [at for at in range(tail, len(words)) if keys[at] in _RECENT]
    if recent:
        cut = recent[0]
        while cut > tail and keys[cut - 1] in _JOINS:
            cut -= 1
        words = words[:cut]
    out = " ".join(words).strip(" ,.;")
    return out or str(query or "").strip()


def _clean_query(raw):
    q = _TRAILING.sub("", str(raw or "").strip()).strip()
    q = _LEADING.sub("", q).strip()
    q = re.sub(r"^(?:the\s+|a\s+|an\s+|something\s+from\s+|a\s+video\s+from\s+|videos?\s+from\s+)", "", q, flags=re.I).strip()
    q = re.sub(r"\s+(?:channel|page|videos?)\s*$", "", q, flags=re.I).strip()
    q = re.sub(r"[.?!,;]+$", "", q).strip()
    return q


def _query_ready(raw_after_start, full_fresh, match_end, over):
    boundary = _QUERY_BOUNDARY.search(raw_after_start)
    if boundary:
        return raw_after_start[:boundary.start()], boundary.start(), True
    if over:
        return raw_after_start, len(raw_after_start), True
    talking = bool(_STILL_TALKING.match(full_fresh[match_end:]))
    if not talking and match_end < len(full_fresh) and full_fresh[match_end] in ".?!,;" and full_fresh[match_end + 1:].strip():
        return raw_after_start, len(raw_after_start), True
    words = raw_after_start.split()
    if len(words) >= 2 and words[-1].lower() in ("and", "then", "please"):
        trimmed = " ".join(words[:-1])
        return trimmed, raw_after_start.rfind(words[-1]), True
    return raw_after_start, len(raw_after_start), False


def extract(fresh, over=False, acted_keys=(), last_creator=""):
    """Returns the earliest actionable clause in fresh, or None if not yet actionable."""
    text = str(fresh or "")
    if not text.strip():
        return None

    candidates = []

    for m in _OPEN_APP.finditer(text):
        app = m.group("app").lower()
        canonical = "browser" if app in ("browser", "web browser", "zen", "firefox", "chrome", "chromium", "brave") else app
        key = ("open_app", canonical)
        candidates.append((m.start(), m.end(), {
            "do": "open_app",
            "target": app,
            "clause": m.group(0).strip(),
            "key": key,
            "skip": already_acted(key, acted_keys),
            "end_char": m.end(),
        }))

    for m in _SITE_HOME.finditer(text):
        raw_site = m.group("site").lower().strip(".")
        site_key = raw_site.replace(" ", "")
        is_home = "home" in m.group(0).lower()
        url = KNOWN_SITES.get(raw_site)
        if not url:
            continue
        key = ("open_url", f"{site_key}_home" if is_home else site_key)
        candidates.append((m.start(), m.end(), {
            "do": "open_url",
            "url": url,
            "site": site_key,
            "new_tab": not is_home,
            "clause": m.group(0).strip(),
            "key": key,
            "skip": already_acted(key, acted_keys),
            "end_char": m.end(),
        }))

    for m in _OPEN_URL.finditer(text):
        raw_site = m.group("site").lower().strip(".")
        site_key = raw_site.replace(" ", "")
        if raw_site in KNOWN_SITES:
            continue
        if not over and m.end() == len(text.rstrip()):
            continue
        url = raw_site if "://" in raw_site else f"https://{raw_site}"
        key = ("open_url", site_key)
        candidates.append((m.start(), m.end(), {
            "do": "open_url",
            "url": url,
            "site": site_key,
            "new_tab": True,
            "clause": m.group(0).strip(),
            "key": key,
            "skip": already_acted(key, acted_keys),
            "end_char": m.end(),
        }))

    for m in _SEE_MAKING.finditer(text):
        query = _clean_query(m.group("query"))
        if not query or norm_key(query) in _FILLER_QUERY:
            continue
        key = ("search", norm_key(query))
        candidates.append((m.start(), m.end(), {
            "do": "search",
            "query": query,
            "watch": True,
            "clause": m.group(0).strip(),
            "key": key,
            "skip": already_acted(key, acted_keys),
            "end_char": m.end(),
        }))

    for m in _PLAY_OTHER.finditer(text):
        key = ("play_video", "other")
        candidates.append((m.start(), m.end(), {
            "do": "play_video",
            "creator": "",
            "different": True,
            "clause": m.group(0).strip(),
            "key": key,
            "skip": already_acted(key, acted_keys),
            "end_char": m.end(),
        }))

    for m in _SEARCH.finditer(text):
        raw_q = m.group("query")
        trimmed, rel_end, ready = _query_ready(raw_q, text, m.end(), over)
        query = _clean_query(trimmed)
        query_at = m.start("query")
        if ready and is_filler(query) and text[m.end():m.end() + 1] == ",":
            query_at = m.end() + 1
            after = re.match(r"(?:[^.?!,;]|,(?=\s*(?:episode|ep\.?|part|pt\.?|season|chapter|#?\d+)\b))+", text[query_at:])
            raw_q = after.group(0) if after else ""
            trimmed, rel_end, ready = _query_ready(raw_q, text, query_at + len(raw_q), over)
            query = _clean_query(trimmed)
        if not ready or not query or is_filler(query):
            continue
        if norm_key(query) in KNOWN_SITES:
            continue
        end_char = query_at + rel_end
        if end_char < len(text) and text[end_char] in ".?!,;":
            end_char += 1
        key = ("search", norm_key(query))
        watch = bool(_WATCH_TRIGGER.search(m.group(0)))
        candidates.append((m.start(), end_char, {
            "do": "search",
            "query": query,
            "watch": watch,
            "clause": text[m.start():end_char].strip(),
            "key": key,
            "skip": already_acted(key, acted_keys),
            "end_char": end_char,
        }))

    for m in _SEE_POSS_VIDEO.finditer(text):
        creator = last_creator or ""
        key = ("play_video", norm_key(creator) or "any")
        candidates.append((m.start(), m.end(), {
            "do": "play_video",
            "creator": creator,
            "clause": m.group(0).strip(),
            "key": key,
            "skip": already_acted(key, acted_keys),
            "end_char": m.end(),
        }))

    for m in _PLAY_SPECIFIC.finditer(text):
        raw_t = m.group("title")
        trimmed, rel_end, ready = _query_ready(raw_t, text, m.end(), over)
        title = re.sub(r"[.?!,;]+$", "", str(trimmed or "").strip()).strip()
        if not ready or not title or norm_key(title) in _FILLER_QUERY:
            continue
        if re.match(r"^(?:most\s+\w+|latest|newest|best|top|first|popular)\s+video$", title, re.I):
            continue
        end_char = m.start("title") + rel_end
        if end_char < len(text) and text[end_char] in ".?!,;":
            end_char += 1
        query = f"{last_creator} {title}".strip() if last_creator and norm_key(last_creator) not in norm_key(title) else title
        key = ("search", norm_key(query))
        candidates.append((m.start(), end_char, {
            "do": "search",
            "query": query,
            "watch": True,
            "title": title,
            "creator": last_creator or "",
            "clause": text[m.start():end_char].strip(),
            "key": key,
            "skip": already_acted(key, acted_keys),
            "end_char": end_char,
        }))

    for m in _PLAY.finditer(text):
        creator = last_creator or ""
        key = ("play_video", norm_key(creator) or "any")
        candidates.append((m.start(), m.end(), {
            "do": "play_video",
            "creator": creator,
            "clause": m.group(0).strip(),
            "key": key,
            "skip": already_acted(key, acted_keys),
            "end_char": m.end(),
        }))

    for m in _FULLSCREEN.finditer(text):
        hint = (m.group("pre") or m.group("post") or "").lower()
        if hint in ("window", "browser", "app"):
            target = "window"
        elif hint in ("video", "player"):
            target = "video"
        else:
            target = "auto"
        key = ("fullscreen", target)
        candidates.append((m.start(), m.end(), {
            "do": "fullscreen",
            "target": target,
            "clause": m.group(0).strip(),
            "key": key,
            "skip": already_acted(key, acted_keys),
            "end_char": m.end(),
        }))

    for m in _MEDIA_PAUSE.finditer(text):
        verb = m.group("verb").lower()
        cmd = "pause" if verb == "pause" else "resume"
        key = ("key_cmd", cmd)
        candidates.append((m.start(), m.end(), {
            "do": "key_cmd",
            "cmd": cmd,
            "clause": m.group(0).strip(),
            "key": key,
            "skip": already_acted(key, acted_keys),
            "end_char": m.end(),
        }))

    for m in _SEEK_CMD.finditer(text):
        for grp, cmd in (
            ("back10", "seek_back_10"), ("fwd10", "seek_forward_10"),
            ("back", "seek_back"), ("fwd", "seek_forward"),
            ("fback", "frame_back"), ("ffwd", "frame_forward"),
        ):
            if m.group(grp):
                key = ("key_cmd", cmd)
                candidates.append((m.start(), m.end(), {
                    "do": "key_cmd",
                    "cmd": cmd,
                    "clause": m.group(0).strip(),
                    "key": key,
                    "skip": already_acted(key, acted_keys),
                    "end_char": m.end(),
                }))
                break

    for m in _WORKSPACE.finditer(text):
        raw_num = m.group("num").lower()
        num = int(raw_num) if raw_num.isdigit() else _WS_WORDS.get(raw_num, 0)
        if 1 <= num <= 10:
            key = ("workspace", str(num))
            candidates.append((m.start(), m.end(), {
                "do": "workspace",
                "workspace": num,
                "clause": m.group(0).strip(),
                "key": key,
                "skip": already_acted(key, acted_keys),
                "end_char": m.end(),
            }))

    for m in _KEY_CMD.finditer(text):
        raw_cmd = m.group("cmd").lower()
        cmd = "volume up" if "volume up" in raw_cmd else "volume down" if "volume down" in raw_cmd else raw_cmd
        key = ("key_cmd", cmd)
        candidates.append((m.start(), m.end(), {
            "do": "key_cmd",
            "cmd": cmd,
            "clause": m.group(0).strip(),
            "key": key,
            "skip": already_acted(key, acted_keys),
            "end_char": m.end(),
        }))

    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], -item[1]))
    return candidates[0][2]


def extract_all(text, over=True, acted_keys=(), last_creator=""):
    """Extracts every actionable clause in order from a multi-step utterance."""
    remaining = str(text or "")
    seen = list(acted_keys)
    creator = str(last_creator or "")
    out = []
    offset = 0
    while remaining.strip():
        clause = extract(remaining, over=over, acted_keys=seen, last_creator=creator)
        if clause is None:
            break
        end = int(clause.get("end_char") or 0)
        if end <= 0:
            break
        if not clause.get("skip"):
            item = dict(clause)
            item["end_char"] = offset + end
            out.append(item)
            if item.get("key"):
                seen.append(item["key"])
            if item.get("do") == "search":
                creator = item.get("creator") or subject(item.get("query")) or creator
                if item.get("watch"):
                    play_key = ("play_video", norm_key(item.get("title") or creator) or "any")
                    if not already_acted(play_key, seen):
                        seen.append(play_key)
                        out.append({
                            "do": "play_video",
                            "creator": item.get("creator") or subject(item.get("query")),
                            "title": item.get("title") or "",
                            "clause": f"play {item.get('title') or item.get('query')}",
                            "key": play_key,
                            "skip": False,
                            "end_char": offset + end,
                        })
        remaining = remaining[end:]
        offset += end
    return out
