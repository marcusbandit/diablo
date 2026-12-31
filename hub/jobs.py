"""The job he ordered, and the ordinary steps it covers while it goes on (hub/gate.py, hub/outside.py).

He orders a job in his own words, such as "finish the sign-up and give it an address on my domain". What the job needs on the
way is his order too: filling in the fields, the next button, choosing from a list, moving between tabs, closing a tab it opened,
the login code the site mails him. So the hub asks about none of those, also not across his next lines.

What a job covers the hub learns only from him: what his own lines say, a card he said yes to, and the steps it already let run
as his (in a turn that read nothing from outside, or one his words covered). Never from a page, a mail or what a tool answered,
so a job never widens to a window, a site or a person that only such text named.

One job is kept for each conversation in jobs.json beside the hub's other state, where no session can read or write it:

    began    when his line that began it came; a line after GAP_S of quiet from him begins a new job
    windows  the windows on his desktop its steps worked in, kept for the record: a step may work in any window (desk_step)
    sites    the sites his yes or his words had its steps open: only those get presses on a page (page_step)
    visited  every site its steps opened: one of them may mail a login code, typed only on that same site
    pages    the site in front in each window, as far as its steps tell (page_after)
    opened   how many tabs it opened and has not closed, so closing one of its own is ordinary

It ends when he has said nothing for JOB_S. A line of his that goes on with the same work ("let's continue to the next step",
"why did you stop?") keeps it going, so does a yes.

An ordinary step (desk_step) is a call of the desktop's steps tool (Tool.job "steps") in a window he names by name that runs no
commands: clicking, choosing, filling in, keys, tabs, scrolling, opening an app or a plain address (one that carries nothing away,
reading.address), writing no key or card number, no mail address of somebody he did not name and no site the job did not name,
writing nothing into a window where words reach other people (chats, mail), and pressing no key that closes a window or deletes. What voice/hands.py calls risky still stops there with needs_confirm. A step on a page in the browser
(page_step) is ordinary on a site of the job when its button only goes on. Spending money, sending to other people, deleting,
root, merging, publishing and agreeing to terms are never ordinary, so those cards stay.

A login code that a site of the job mailed him after the job began is kept here for the job (grant_code) and only its place
holder goes to the brain. The steps tool types the code itself (fill_codes), and what any tool answers has the code taken out
again (hide_codes), so it is never in a transcript, the history, a fact, a log or a repo.
"""

import datetime
import email.utils
import json
import os
import re
import secrets
import threading
import time
import urllib.parse

from . import db, lockguard, localenv, reading, sensitive

JOB_S = 3600
GAP_S = 20 * 60
LOOK_BACK_S = 6 * 3600
ROWS_MOST = 300
CODE_S = 15 * 60
SLACK_S = 120
DESK = "steps"  # Tool.job of the tool that takes steps on his desktop
OPENS = "opens"  # Tool.job of the tool that opens a page for him
TERMINALS = re.compile(r"term|kitty|alacritty|^foot|wezterm|konsole|ghostty|tilix|terminator|urxvt|^st$|tmux|xterm|warp|console|ptyxis|kgx|tabby|"
                       r"guake|yakuake|tilda|cool-retro|contour|rio\b|blackbox|shell", re.I)
# Windows that keep his secrets or set up his machine: never a place for a step that only a job let run.
KEEPS = re.compile(r"keepass|bitwarden|1password|proton ?pass|seahorse|kwallet|keyring|passwords?\b|authenticator|"
                   r"settings|control ?cent(?:er|re)|systemsettings|gnome-control|polkit|pavucontrol|nm-connection|firewall", re.I)
# Keys that paste, which could put what the turn read, or a secret, where nobody sees it typed.
PASTES = re.compile(r"^(?:ctrl\+(?:shift\+)?v|shift\+insert|ctrl\+shift\+insert)$", re.I)
# Keys that move the focus to another window or tab: after one, a step no longer knows where it writes.
MOVES_FOCUS = re.compile(r"^(?:alt\+(?:shift\+)?tab|ctrl\+(?:shift\+)?tab|ctrl\+page_?(?:up|down)|ctrl\+(?:prior|next|t|w|[1-9])|alt\+[1-9])$", re.I)
TAB_KEYS = {"ctrl+tab", "ctrl+shift+tab", "ctrl+pageup", "ctrl+pagedown", "ctrl+page_up", "ctrl+page_down", "ctrl+prior", "ctrl+next",
            *(f"alt+{n}" for n in range(1, 10)), *(f"ctrl+{n}" for n in range(1, 10))}
CLOSES_TAB = {"ctrl+w", "ctrl+f4"}
QUIET_STEPS = {"focus", "wait", "scroll"}
STEPS = {"focus", "click", "click_text", "click_at", "fill", "type", "key", "scroll", "wait", "open"}
# Keys that close a window, quit an app, clear what a browser keeps or delete what is chosen: never a step of a job by itself.
NEVER_KEYS = re.compile(r"(?:^|\+)(?:super|logo|win|meta)\b|^alt\+f4$|^ctrl\+q$|^ctrl\+shift\+(?:w|q|delete|del)$|(?:^|\+)(?:delete|del)$", re.I)
# What a button may not say for a step to be ordinary: money, words to other people, deleting, publishing, agreeing in his name.
RISKY = re.compile(
    r"\b(?:pay|pays|paying|payment|buy|purchase|order now|place order|submit order|checkout|check out|subscribe|donate|tip|transfer|"
    r"send(?! (?:a |the |me |another |one more )?(?:(?:new |fresh |verification |login |security |sms |text |one[- ]time |confirmation )?(?:code|pin)s?|(?:new |fresh |verification |login |sign[- ]in |magic |confirmation )links?)\b)|"
    r"share|post|publish|invite|reply|forward|comment|message|tweet|"
    r"delete|remove|erase|wipe|discard|cancel (?:my |the )?(?:account|subscription|plan|order)|close (?:my |the )?account|unsubscribe|deactivate|"
    r"sign out|log out|logout|uninstall|format|reset|"
    r"agree|accept (?:the |all )?(?:terms|conditions|agreement|policy|policies)|terms|consent|sign (?:the )?(?:contract|agreement)|"
    r"allow|authori[sz]e|grant|confirm|sign up|signup|register|create (?:an |my |your |the )?account|"
    r"betal|køb|bestil|slet|fjern|afmeld|log ud|accepter|godkend|tillad|bekræft|opret konto|tilmeld)\b", re.I)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
HOST = re.compile(r"(?:https?://)?((?:[a-z0-9-]+\.)+[a-z]{2,})(?::\d+)?(?:[/?#]\S*)?", re.I)
SPOKEN_AT = re.compile(r"\b([\w.+-]+) at ((?:[\w-]+\.)+[a-z]{2,})\b", re.I)
SPOKEN_DOT = re.compile(r"\s+dot\s+", re.I)
SECOND = {"co", "com", "org", "net", "ac", "gov", "edu", "ltd", "plc"}
# Hosts where anybody may have a site of their own: one of them names only that site, never the whole host.
SHARED = {"github.io", "gitlab.io", "vercel.app", "pages.dev", "workers.dev", "netlify.app", "herokuapp.com", "web.app", "firebaseapp.com",
          "appspot.com", "blogspot.com", "wordpress.com", "wixsite.com", "squarespace.com", "myshopify.com", "glitch.me", "onrender.com",
          "fly.dev", "surge.sh", "ngrok.io", "ngrok-free.app", "ngrok.app", "trycloudflare.com", "azurewebsites.net", "cloudfront.net",
          "amazonaws.com", "duckdns.org", "ddns.net", "no-ip.org", "repl.co", "replit.app", "pythonanywhere.com", "notion.site",
          "webflow.io", "framer.app", "carrd.co", "neocities.org", "000webhostapp.com", "sharepoint.com", "translate.goog"}
# Names that end like a site but are files.
FILES = {"md", "py", "txt", "json", "js", "ts", "sh", "png", "jpg", "jpeg", "gif", "pdf", "html", "htm", "csv", "toml", "yaml", "yml",
         "log", "conf", "cfg", "ini", "zip", "tar", "gz", "rs", "go", "kt", "qml", "css", "lock", "env", "xml", "svg", "mp3", "mp4", "webp"}
# Window names that are no window of their own: whatever is in front then, or an address the brain read somewhere.
NO_WINDOW = re.compile(r"^(?:front|active|focused|current|top|this|that|it|0x[0-9a-f]+)$", re.I)
# Windows where what is typed reaches other people: writing there, or Enter, is never a step of a job by itself.
TALKS = re.compile(r"\b(?:discord|vesktop|webcord|slack|telegram|signal|whatsapp|messenger|caprine|microsoft teams|beeper|zulip|mattermost|"
                   r"thunderbird|evolution|geary|outlook|gmail|proton mail|weechat|hexchat|irssi)\b", re.I)
APP = re.compile(r"[\w][\w .+-]{0,39}")
SUBMITS = re.compile(r"(?:^|\+)(?:return|enter|kp_enter)$", re.I)
PLACE = "[[code:{}]]"
PLACED = re.compile(r"\[\[code:([\w-]{6,40})\]\]")

_lock = threading.RLock()
_codes = {}


def path():
    return lockguard.STATE / "jobs.json"


def _load():
    try:
        found = json.loads(path().read_text())
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def _save(kept):
    path().parent.mkdir(parents=True, exist_ok=True)
    temporary = path().with_name(f".jobs-{os.getpid()}-{threading.get_ident()}.json")
    temporary.write_text(json.dumps(kept, ensure_ascii=False))
    os.replace(temporary, path())


def _chat(conv):
    conv = str(conv or "main")
    return conv[4:] if conv.startswith("web-") else None


def his_rows(conv, now=None):
    """His own lines in this conversation of the last hours, newest first, as (when, text). What he forwarded is not his,
    and what was said to a locked screen orders nothing."""
    from . import approval
    from .outside import kept_beside

    now = time.time() if now is None else now
    with db.read() as conn:
        rows = conn.execute("SELECT ts, source, text, meta FROM messages WHERE ts > ? AND role = 'user' ORDER BY id DESC LIMIT ?",
                            (now - LOOK_BACK_S, ROWS_MOST)).fetchall()
    found = []
    for row in rows:
        meta = kept_beside(row["meta"])
        if meta.get("chat") != _chat(conv) or meta.get("forwarded") or meta.get("superseded_by") or approval.said_locked(meta) or not str(row["text"] or "").strip():
            continue
        if row["source"] not in approval.HIS and not approval.in_chat_app(meta):
            continue
        found.append((float(row["ts"]), " ".join(str(row["text"]).split())))
    return found


def current(conv, now=None):
    """The job that goes on in this conversation, or None when he has said nothing for JOB_S."""
    now = time.time() if now is None else now
    rows = his_rows(conv, now)
    if not rows or now - rows[0][0] > JOB_S:
        return None
    began, words = rows[0][0], [rows[0][1]]
    for when, text in rows[1:]:
        if began - when > GAP_S:
            break
        began = when
        words.append(text)
    words.reverse()
    with _lock:
        kept = _load().get(str(conv or "main")) or {}
    if abs(float(kept.get("began") or 0) - began) > 1:
        kept = {}
    return {"conv": str(conv or "main"), "began": began, "last": rows[0][0], "words": " ".join(words),
            "windows": list(kept.get("windows") or []), "sites": list(kept.get("sites") or []), "opened": int(kept.get("opened") or 0),
            "pages": dict(kept.get("pages") or {}), "visited": list(kept.get("visited") or [])}


def _keep(job):
    with _lock:
        kept = _load()
        now = time.time()
        for conv in [conv for conv, each in kept.items() if now - float((each or {}).get("at") or 0) > LOOK_BACK_S]:
            del kept[conv]
        pages = dict(list((job.get("pages") or {}).items())[-20:])
        kept[job["conv"]] = {"began": job["began"], "at": now, "windows": job["windows"][-20:], "sites": job["sites"][-40:], "opened": max(0, job["opened"]),
                             "pages": pages, "visited": (job.get("visited") or [])[-40:]}
        _save(kept)


def window_of(arguments):
    return " ".join(str(arguments.get("window") or "").split()).lower()


def steps_of(arguments):
    steps = arguments.get("steps")
    if isinstance(steps, str):
        try:
            steps = json.loads(steps)
        except ValueError:
            return None
    return steps if isinstance(steps, list) and all(isinstance(step, dict) for step in steps) else None


def key_of(step):
    return re.sub(r"\s+", "", str(step.get("key") or "")).lower()


def host_of(target):
    text = str(target or "").strip()
    try:
        host = urllib.parse.urlsplit(text if "//" in text else f"//{text}").hostname or ""
    except ValueError:
        return ""
    return host.lower() if HOST.fullmatch(host) else ""


def domain(host):
    """The part of a site's name its owner registered: play.google.com is google.com, shop.example.co.uk is example.co.uk."""
    labels = [label for label in str(host or "").lower().strip(".").split(".") if label]
    if len(labels) >= 3 and (len(labels[-1]) == 2 and labels[-2] in SECOND or ".".join(labels[-2:]) in SHARED):
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def heard(words):
    """His words with what speech to text spells out written as it is meant: "hello at example dot com" is hello@example.com."""
    words = SPOKEN_DOT.sub(".", str(words or ""))
    return SPOKEN_AT.sub(lambda found: f"{found[1]}@{found[2]}", words).lower()


def named_sites(words):
    """The sites his words name. A mail address names a person, not a site, and a file name is no site."""
    return {domain(found[1]) for found in HOST.finditer(EMAIL.sub(" ", heard(words))) if found[1].rpartition(".")[2] not in FILES}


def sites_of(job):
    return {domain(site) for site in job["sites"]} | named_sites(job["words"])


def calm(kind, arguments):
    """Whether a call of the steps tool only moves where he looks: brings a window forward, waits, scrolls or goes to another tab. Like
    Tool.calm it keeps nothing and sends nothing, so it never asks."""
    steps = steps_of(arguments or {}) if kind == DESK else None
    return bool(steps) and not TERMINALS.search(window_of(arguments)) and all(step.get("do") in QUIET_STEPS or step.get("do") == "key" and key_of(step) in TAB_KEYS for step in steps)


def desk_step(job, arguments):
    """Why this call of the steps tool is no ordinary step of the job, or "" when it is."""
    steps, window = steps_of(arguments), window_of(arguments)
    if arguments.get("ask_first"):
        return "it asks him first"
    if not steps:
        return "it names no steps"
    if not window or NO_WINDOW.match(window) or TERMINALS.search(window):
        return "it does not name its window, or the window runs commands"
    if KEEPS.search(window):
        return f"{window} keeps his secrets or sets up his machine"
    sites, words, opened = sites_of(job), heard(job["words"]), job["opened"]
    elsewhere = ""  # set once a step may have put another window, app or unnamed page in front: writing after it is no ordinary step
    for step in steps:
        kind = step.get("do")
        if kind not in STEPS:
            return f"it has a step {kind}"
        if step.get("confirmed"):
            return "a step of it says he confirmed it"
        if kind == "open":
            target = str(step.get("target") or "").strip()
            host = host_of(target)
            if host and domain(host) not in sites and not reading.address(target):
                return f"it opens {target[:80]}, which could carry away what was read and which neither his words nor the job named"
            if not host and (not APP.fullmatch(target) or TERMINALS.search(target) or KEEPS.search(target)):
                return f"it opens {target[:80]}, which is no plain address or app it may open"
            if not host or domain(host) not in sites:
                elsewhere = target[:80]
            opened += bool(host)
        if kind == "key" and key_of(step) == "ctrl+t":
            opened += 1
        writes = kind in ("type", "fill") or kind == "key" and (SUBMITS.search(key_of(step)) or PASTES.search(key_of(step)))
        if writes and TALKS.search(window):
            return f"it writes in {window}, where words reach other people"
        if writes and elsewhere:
            return f"it writes after opening {elsewhere}, without looking at what is in front first"
        if kind == "key" and PASTES.search(key_of(step)):
            return "it pastes what nobody sees typed"
        if kind in ("type", "fill"):
            text = PLACED.sub("", str(step.get("text") or ""))
            if sensitive.problem(text, False):
                return "it writes something secret"
            for address in EMAIL.findall(text):
                if address.lower() not in localenv.own_addresses() and address.lower() not in words:
                    return f"it writes {address}, whom he did not name"
            for found in HOST.finditer(EMAIL.sub("", text)):
                if domain(found[1]) not in sites:
                    return f"it writes {found[0][:80]}, which neither his words nor the job named"
        if kind in ("click", "click_text"):
            label = str(step.get("text") or step.get("name") or "")
            if RISKY.search(label):
                return f"it presses {label[:80]}"
        if kind == "key":
            key = key_of(step)
            if NEVER_KEYS.search(key):
                return f"it presses {key}"
            if key in CLOSES_TAB:
                if opened <= 0:
                    return "it closes a tab the job did not open"
                opened -= 1
            if MOVES_FOCUS.search(key):
                elsewhere = key
    return ""


def ordinary(arguments):
    """Whether a card about this call of the steps tool is about an ordinary step, one a short yes may answer: what it does, not
    whether he ordered it, and every click names what it clicks."""
    steps = steps_of(arguments or {}) or []
    if any(step.get("do") == "click_at" or step.get("do") == "click" and not str(step.get("name") or "").strip() for step in steps):
        return False
    return not desk_step({"conv": "", "began": 0, "last": 0, "words": "", "windows": [], "sites": [], "opened": 99}, arguments or {})


def page_step(job, about):
    """Why a step on a page in his browser is no ordinary step of the job, or "" when it is. about is what the browser said of it."""
    site = host_of(about.get("site"))
    if not site or domain(site) not in sites_of(job):
        return "the job is not on this site"
    if about.get("signs_in") or about.get("dialog") or about.get("to") or about.get("frame"):
        return "it signs in, answers the site's own question or sends somewhere else"
    button = str(about.get("button") or "")
    if not button or button == "a button without a name":
        return "it opens an address that does something, or presses a button without a name"
    if RISKY.search(button):
        return f"it presses {button[:80]}"
    for field in about.get("fields") or []:
        if sensitive.problem(str(field.get("value") or ""), False):
            return "it sends something secret"
    return ""


def covers(conv, kind, arguments, now=None):
    """Whether the job that goes on in this conversation covers this call as one of its ordinary steps."""
    job = current(conv, now)
    if job is None or kind != DESK:
        return False
    return not desk_step(job, arguments)


def failed(said):
    """Whether what a tool answered says it did not do it all: an error, a step that waits for a yes, a step that failed."""
    try:
        found = json.loads(str(said or ""))
    except ValueError:
        return str(said or "").lower().startswith(("not run", "not done", "error"))
    return isinstance(found, dict) and any(found.get(key) for key in ("error", "needs_confirm", "failed_step", "asks"))


def note(conv, kind, arguments, said="", sites=True, learn=True):
    """What a call that ran, on his words or his yes, tells about the job: the window it works in, the sites it opens, the tabs it
    opens and closes. A call that did not go through says nothing. sites is False for a call that ran only as an ordinary step: a
    plain address it opened is no site of the job, so it gets no press on its page (page_step); a login code it mails is typed only
    on its own page (fill_codes). learn is False for a call that did not run on his words or his yes: it only tells which page is in
    front of each window."""
    if kind not in (DESK, OPENS) or failed(said):
        return
    job = current(conv)
    if job is None:
        return
    if not learn:
        window = window_of(arguments)
        if kind == DESK and window:
            for step in steps_of(arguments) or []:
                job["pages"][window] = page_after(step, job["pages"].get(window, ""))
            _keep(job)
        return
    if kind == OPENS:
        host = host_of(arguments.get("address") or arguments.get("url"))
        if sites and host and host not in job["sites"]:
            job["sites"].append(host)
        if host and host not in job["visited"]:
            job["visited"].append(host)
        _keep(job)
        return
    window = window_of(arguments)
    if window and not NO_WINDOW.match(window) and window not in job["windows"]:
        job["windows"].append(window)
    for step in steps_of(arguments) or []:
        if step.get("do") == "open":
            host = host_of(step.get("target"))
            if sites and host and host not in job["sites"]:
                job["sites"].append(host)
            if host and host not in job["visited"]:
                job["visited"].append(host)
            job["opened"] += bool(host)
        elif step.get("do") == "key" and key_of(step) in CLOSES_TAB:
            job["opened"] -= 1
        elif step.get("do") == "key" and key_of(step) == "ctrl+t":
            job["opened"] += 1
        if window:
            job["pages"][window] = page_after(step, job["pages"].get(window, ""))
    _keep(job)


def sender_domain(sender):
    return domain(email.utils.parseaddr(str(sender or ""))[1].rpartition("@")[2])


def arrived(date):
    """When a mail's Date header says it was sent. One without a zone is in UTC, as the standard has it."""
    try:
        found = email.utils.parsedate_to_datetime(str(date or ""))
    except (TypeError, ValueError, IndexError):
        return 0.0
    return (found if found.tzinfo else found.replace(tzinfo=datetime.timezone.utc)).timestamp()


def grant_code(conv, sender, date, code, now=None):
    """The place holder for a login code that a site of the job mailed him since the job began, or "" when the code stays his alone. A
    site of the job is one his words or his yes gave it, or one its steps opened: the code is typed only on a page of that very site."""
    now = time.time() if now is None else now
    job = current(conv, now)
    if job is None or not code:
        return ""
    at = arrived(date)
    if not at or at < job["began"] - SLACK_S or at > now + SLACK_S:
        return ""
    site = sender_domain(sender)
    if site not in sites_of(job) | {domain(host) for host in job["visited"]}:
        return ""
    with _lock:
        for token in [token for token, each in _codes.items() if now - each["at"] > CODE_S]:
            del _codes[token]
        token = next((token for token, each in _codes.items() if each["code"] == code and each["conv"] == job["conv"]), "") or secrets.token_hex(6)
        _codes[token] = {"code": code, "conv": job["conv"], "began": job["began"], "at": now, "site": site}
    return PLACE.format(token)


def codes_for(conv, now=None):
    """The codes granted to the job that goes on in this conversation."""
    now = time.time() if now is None else now
    with _lock:
        return [each["code"] for each in _codes.values() if each["conv"] == str(conv or "main") and now - each["at"] <= CODE_S]


def fill_codes(conv, arguments, now=None):
    """The steps with each place holder of a code replaced by the code itself, for the job it was granted to. Raises LookupError
    for a place holder that names no code of this job any more."""
    now = time.time() if now is None else now
    steps = steps_of(arguments or {})
    if not steps or not any(PLACED.search(str(step.get("text") or "")) for step in steps):
        return arguments
    job = current(conv, now)
    if job is None or desk_step(job, arguments):
        raise LookupError("a login code is typed only as an ordinary step of the job he ordered, with no step that waits for his yes")

    page = job["pages"].get(window_of(arguments), "")

    def put(found):
        with _lock:
            each = _codes.get(found[1])
        if not each or job is None or each["conv"] != job["conv"] or abs(each["began"] - job["began"]) > 1 or now - each["at"] > CODE_S:
            raise LookupError("that code is no longer kept for this job; read the mail again")
        if not page or domain(page) != each.get("site"):
            raise LookupError("a login code is typed only on a page of the site that mailed it: open that site in this window first")
        return each["code"]
    filled = []
    for step in steps:
        filled.append(dict(step, text=PLACED.sub(put, str(step["text"]))) if isinstance(step.get("text"), str) else step)
        page = page_after(step, page)
    return dict(arguments, steps=filled)


def page_after(step, page):
    """The site in front after a step, as far as the steps tell: an open names it, and another tab, an app or an address typed
    leaves it unknown. A click stays on the page it was on."""
    kind = step.get("do")
    if kind == "open":
        return host_of(step.get("target"))
    if kind == "key" and MOVES_FOCUS.search(key_of(step)):
        return ""
    if kind in ("type", "fill") and HOST.search(EMAIL.sub("", PLACED.sub("", str(step.get("text") or "")))):
        return ""
    return page


def hide_codes(conv, text, now=None):
    """A tool's answer with every code granted to this conversation's job taken out, however it was spaced."""
    text = str(text or "")
    for code in codes_for(conv, now):
        spaced = r"[\s-]*".join(map(re.escape, code))
        text = re.sub(rf"(?<![\w]){spaced}(?![\w])", "(the code)", text)
    return text
