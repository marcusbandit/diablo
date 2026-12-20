"""New mail, told to the owner as it arrives, without waiting for him to talk.

The owner asked on 2026-12-09: "Please tell me when I get a mail. Don't wait for me to talk to you."

Every mail hub/mailbox.py sorts comes through arrived(). Noise stays quiet: spam, promotions,
newsletters, job digests, his own mail, GitHub telling him about his own CI runs and pull requests,
mail he already acknowledged (hub/mailack.py), mail from a sender a saved fact says to ignore, and
mail that is hours old by the time it is read, as after a long downtime. Mail from the peer agent that the hub
answers itself is left to that path, and nothing here ever goes through mail_agent.

Only important mail is told (the owner, 2026-12-10: "They need to be important!!"). A code mail always is. Any
other mail whose summary says nothing is needed or it can be ignored is not told, unless it is a security alert
that says so only if he caused it; an important one already pinged, so it is just not said aloud. Past that, a
mail is told when the sorter called it important, when a person wrote it, or when it is about school, work, money,
orders or travel, or a security or login alert, and is not an automated notice that needs nothing: social
network activity, surveys, connections accepted, DNA matches and family trees, activity digests.

What is left gets a push into the app with the sender and the sorter's one line, and a code mail
carries its code. An important mail already pinged through mailbox.ping, so it gets no second push.
When the spoken half is on, the mail also joins a queue the loop (run) says aloud at his desk in
one short line, through the ears the way hub/proactive.py's offers are said but with no answer window
after it: only while the screen is unlocked, the ears are asleep, no turn runs, no question waits on
him, he is not in a call, dictating or in a fullscreen window, no guests are over, and no turn of
any conversation came in the last proactive.after_turn_min minutes. While he talks the queue waits;
mails that arrive close together are said as one line; when he is away from the desk the queue is
dropped, since the push already told him. A mail said aloud is kept in the acknowledged
store as announced, by its row and Message-ID only, so the next turn does not name it again while a
later mail with the same subject is still news; its "Still unread" reminder stays.

Settings: mail.announce turns all of it off, mail.announce_spoken only the spoken half. Both show
under On his own in the central card's Settings (hub/proactive.py view and change).
"""

import asyncio
import email.utils
import html
import logging
import random
import re
import threading
import time

from . import mailack, owner, settings

log = logging.getLogger(__name__)

NOISE = {"spam", "promotions", "newsletters"}
MATTERS = {"peer", "personal", "school", "work", "money", "orders", "travel", "codes"}
MAX_AGE_S = 2 * 3600
GATHER_S = 15
GATHER_MAX_S = 60
WAIT_MAX_S = 900
EARS_FRESH_S = 60
EARS_FREE = ("asleep",)
EARS_AWAY = ("off", "untrained")
TICK_S = 5
FACTS_TTL_S = 60
NAMES_SAID = 3

LINES = {
    "one": ("Mail from {who}: {summary}.",
            "A message from {who} just arrived: {summary}.",
            "You have mail from {who}, sir: {summary}."),
    "code": ("A verification code from {who} just arrived.",
             "{who} sent a login code.",
             "Your code from {who} is ready, sir."),
    "two": ("Two mails just arrived, from {first} and {second}.",
            "Two new mails came in, from {first} and {second}.",
            "You have two mails waiting, from {first} and {second}."),
    "many": ("{count} mails just arrived, including {names}.",
             "{count} new mails are waiting, among them {names}.",
             "{count} mails came in, sir, including {names}."),
}
CODE_LABEL = "Code"
COUNTS = {2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six", 7: "Seven", 8: "Eight", 9: "Nine", 10: "Ten"}

JOB_RE = re.compile(r"\b(?:new jobs?|jobs? for you|job ?alerts?|job recommendations?|jobs? (?:matching|near|in your)|jobagent"
                    r"|vacancies|nye stillinger|ledige stillinger|(?:positions?|roles?|openings?) for you)\b", re.I)
JOB_SENDER_RE = re.compile(r"^(?:job[-_.]?alerts?|jobs?[-_.]|jobagent|job[-_.]?(?:digest|recommendations?))", re.I)
CI_RE = re.compile(r"\b(?:run (?:failed|cancelled|canceled|succeeded|completed)|workflow run|all jobs (?:have )?"
                   r"(?:failed|completed|been cancelled)|build (?:failed|passed|fixed))\b", re.I)
VIA_RE = re.compile(r"\s*(?:\bvia\b.*|\(.*\))$", re.I)
IGNORE_TAGS = {"ignore", "mail/ignore", "acknowledged"}
OWNER_RE = re.escape(owner.called().lower())
NEVER_RE = re.compile(r"\bnever (?:surface|mention|bring|tell|show|announce)\b", re.I)
SPOKEN_CODE_RE = re.compile(r"\b(?:codes?|kode|verification|one[- ]?time|otp|2fa|pin|passcode|sign[- ]?in|log[- ]?in"
                            r"|login)\b", re.I)
CODE_WORD_RE = re.compile(r"\b(?:codes?|kode|verification|verify|one[- ]?time|otp|2fa|pin|passcode|sign[- ]?in|log[- ]?in"
                          r"|login|confirm(?:ation)?|bekræft\w*)\b", re.I)
CODE_RE = re.compile(r"(?<![\w./-])(\d{3}[ -]\d{3}|\d{4,8}|(?=[A-Z0-9-]{5,11}\b)(?=[A-Z0-9-]*\d)(?=[A-Z0-9-]*[A-Z])"
                     r"[A-Z0-9]{2,5}-?[A-Z0-9]{2,5})(?![\w/-])")
URL_RE = re.compile(r"https?://\S+|www\.\S+|\S+@\S+")
NOTHING_RE = re.compile(r"\b(?>nothing (?:is )?(?:needed|required)|nothing to do(?! with)|no (?:further )?(?:action|reply"
                        r"|response)(?: is)? (?:needed|required|necessary)|no (?:further )?action(?=\s*(?:[.;]|$))"
                        r"|(?:can|may) (?:safely )?be ignored|safe to ignore|no need to (?:act|reply|respond|do anything)"
                        r"|(?:purely|just) informational|for (?:your )?information only)\b"
                        r"(?![,;:]?\s*(?:(?:from|by|of) (?:him|you|" + OWNER_RE + r")\s*)?(?:if|unless)\b)", re.I)
CONDITIONAL_RE = re.compile(r"\b(?:if|unless) (?:it|this|that) (?:was ?n[o']t|was not|wasn't)\b|\bif (?:you|he|" + OWNER_RE + r") "
                            r"(?:did ?n[o']t|did not|didn't)\b", re.I)
SECURITY_RE = re.compile(r"\b(?:security (?:alert|warning|notice)|sikkerhedsadvarsel|sikkerhedsmeddelelse"
                         r"|new (?:sign[- ]?in|log[- ]?in|device)|(?:sign[- ]?in|log[- ]?in) (?:attempt|from|alert)"
                         r"|suspicious|unusual (?:activity|sign[- ]?in|log[- ]?in)|password (?:was |has been )?(?:changed"
                         r"|reset)|two[- ]factor|2fa|account (?:was |has been )?(?:locked|suspended|compromised|disabled)"
                         r"|data breach|unauthori[sz]ed)\b", re.I)
NOTICE_RE = re.compile(r"\b(?:shared (?:a |an )?(?:new )?(?:post|photo|video|reel|story)|posted (?:a new|for the first time)"
                       r"|new followers?|(?:accepted|viewed) your (?:connection|invitation|invite|profile)"
                       r"|started following you|likes? your (?:post|photo|comment|story)|tagged you"
                       r"|in (?:\d+ )?searches|surveys?|questionnaires?|spørgeskema\w*|tell us what you think"
                       r"|how did we do|rate your|your (?:feedback|opinion)|dna match\w*|family tree"
                       r"|theory of family relativity|(?:smart|record) match\w*"
                       r"|(?:daily|weekly|monthly) (?:digest|recap|activity)|activity (?:digest|summary|report)"
                       r"|year in review)", re.I)

_queue = []
_lock = threading.Lock()
_facts = {"at": 0.0, "rows": []}


def on(value):
    return str(value or "").strip().lower() not in ("0", "off", "false", "no", "")


def config():
    return {"enabled": on(settings.get("mail.announce")), "spoken": on(settings.get("mail.announce_spoken"))}


def view():
    cfg = config()
    return {"enabled": cfg["enabled"], "spoken": cfg["spoken"]}


def change(enabled=None, spoken=None):
    if enabled is not None:
        settings.set_setting("mail.announce", "on" if enabled else "off")
    if spoken is not None:
        settings.set_setting("mail.announce_spoken", "on" if spoken else "off")
    if not config()["enabled"] or not config()["spoken"]:
        with _lock:
            _queue.clear()
    return view()


def reset_for_tests():
    with _lock:
        _queue.clear()
    _facts.update(at=0.0, rows=[])


def who(row):
    """The sender as it is said: the display name without "via LinkedIn", else the address."""
    name = VIA_RE.sub("", " ".join(str(row.get("sender_name") or "").split())).strip(" \"'")
    return name or str(row.get("sender") or "someone")


def sent_at(headers):
    try:
        moment = email.utils.parsedate_to_datetime(str((headers or {}).get("date") or ""))
    except (TypeError, ValueError, IndexError):
        return None
    return moment.timestamp() if moment and moment.tzinfo else None


def job_digest(row, headers):
    from . import mailbox

    if not mailbox.automated(headers or {}, row["sender"]):
        return False
    return bool(JOB_SENDER_RE.match(row["sender"].partition("@")[0]) or JOB_RE.search(row.get("subject") or ""))


def github_noise(row, headers):
    """GitHub about his own activity, a pull request, or a CI run: he never wants it mentioned."""
    from . import mailbox

    sender, subject = row["sender"], row.get("subject") or ""
    if not sender.endswith("@github.com"):
        return False
    if mailbox.own_github(headers or {}, sender) or mailbox.pull_request_mail(sender, subject, row.get("message_id")):
        return True
    reason = str((headers or {}).get("x-github-reason") or "").lower()
    return reason == "ci_activity" or bool(CI_RE.search(subject))


def mail_facts(now=None):
    """Kept facts about mail and ignoring, read at most once a minute."""
    from . import db

    now = time.time() if now is None else now
    if now - _facts["at"] < FACTS_TTL_S:
        return _facts["rows"]
    rows = {}
    for tag in ("mail", "email", "ignore", "mail/ignore"):
        try:
            for fact in db.get_facts_tagged(tag, 200):
                rows[fact["id"]] = fact
        except Exception:
            log.exception("mail news: could not read facts tagged %s", tag)
    _facts.update(at=now, rows=list(rows.values()))
    return _facts["rows"]


def phrase_in(phrase, text):
    return bool(re.search(r"(?<![\w@.])" + re.escape(phrase) + r"(?![\w@])", text))


def ignored(row, facts=None):
    """A saved fact asks never to hear from this sender: it is tagged ignore or acknowledged, or says never to
    surface, mention or bring it up, and names the address or the full display name of two words or more. One
    word names a company too often to count, and a fact merely about mail mutes nobody."""
    facts = mail_facts() if facts is None else facts
    address = str(row.get("sender") or "").lower()
    name = " ".join(VIA_RE.sub("", str(row.get("sender_name") or "")).lower().split()).strip(" \"'")
    names = [phrase for phrase in (address, name if len(name.split()) >= 2 else "") if phrase]
    for fact in facts:
        text = " ".join(str(fact.get("text") or "").lower().split())
        tags = {str(tag).lower() for tag in fact.get("tags") or []}
        if not (tags & IGNORE_TAGS or NEVER_RE.search(text)):
            continue
        if any(phrase_in(phrase, text) for phrase in names):
            return True
    return False


def code_in(subject, body):
    """The code in a code mail: a short run of digits or capitals on a line that talks about a code, or the
    line right after one. Years and anything inside a link do not count."""
    lines = [str(subject or "")] + str(body or "").splitlines()
    near = 0
    for line in lines:
        clean = URL_RE.sub(" ", line)
        if CODE_WORD_RE.search(clean):
            near = 3
        if near:
            for found in CODE_RE.finditer(clean):
                code = found.group(1)
                if re.fullmatch(r"(?:19|20)\d\d", code):
                    continue
                return code
            near -= 1 if clean.strip() else 0
    return ""


def has_code(text):
    """Whether a line reads like it carries a code, so it is never said aloud."""
    clean = URL_RE.sub(" ", str(text or ""))
    return bool(SPOKEN_CODE_RE.search(clean)) and any(
        not re.fullmatch(r"(?:19|20)\d\d", found.group(1)) for found in CODE_RE.finditer(clean))


def quiet_reason(row, headers, box="inbox", acts_here=False, now=None):
    """Why this mail is not announced, or None when it is."""
    from . import mailbox

    now = time.time() if now is None else now
    cfg = config()
    if not cfg["enabled"]:
        return "announcements are off"
    if acts_here:
        return "agent mail the hub answers itself"
    if row["sender"] in {address.lower() for address in mailbox.accounts().values()}:
        return "his own mail"
    if row.get("category") in NOISE:
        return f"{row.get('category')}"
    if box == mailbox.SPAM and not row.get("important"):
        return "unimportant mail in Spam"
    if github_noise(row, headers):
        return "GitHub about his own work"
    if job_digest(row, headers):
        return "a job digest"
    sent = sent_at(headers)
    if sent is not None and now - sent > MAX_AGE_S:
        return "old mail"
    if mailack.known(row):
        return "already heard about"
    if ignored(row):
        return "a sender he asked to ignore"
    return unimportant(row, headers)


def unimportant(row, headers):
    """Why a mail that is not noise still does not matter enough to tell, or None when it does."""
    from . import mailbox

    summary = str(row.get("summary") or "")
    text = f"{row.get('subject') or ''}\n{summary}"
    if row.get("category") == "codes" or has_code(summary):
        return None
    alert = bool(SECURITY_RE.search(text))
    if NOTHING_RE.search(summary) and not (alert and CONDITIONAL_RE.search(summary)):
        return "nothing needed, the sorter says"
    if row.get("important"):
        return None
    if row.get("trust") == "agent":
        return "agent logistics"
    machine = mailbox.automated(headers or {}, row["sender"])
    if row.get("category") not in MATTERS and machine and not alert:
        return f"not important ({row.get('category') or 'unsorted'})"
    if machine and NOTICE_RE.search(text):
        return "an automated notice that needs nothing"
    return None


def push_text(row, account_email, link, code=""):
    from . import mailbox

    text = mailbox.ping_text(row, account_email, link)
    if code and code not in str(row.get("summary") or ""):
        head, _, rest = text.partition("\n")
        text = f"{head}\n<b>{CODE_LABEL}</b> {html.escape(code)}\n{rest}"
    return text


async def push(text, mail=None):
    from . import deliver

    try:
        if mail is not None:
            from . import mailbox

            return bool(await deliver.deliver(mailbox.mail_text(mail), "mail", objects=[mail], telegram_text=text,
                                              markup="html"))
        return bool(await deliver.deliver(text, "mail", markup="html"))
    except Exception:
        log.exception("mail news: push failed")
        return False


async def arrived(row, headers, body, box="inbox", acts_here=False, link="", account_email="", now=None):
    """A mail was just sorted: push it and queue it to be said, unless it is noise. Never raises."""
    from . import mailbox

    try:
        now = time.time() if now is None else now
        row = dict(mailbox.mail_row(row["id"]) or row)
        reason = await asyncio.to_thread(quiet_reason, row, headers, box, acts_here, now)
        if reason:
            log.info("mail news: #%s stays quiet: %s", row["id"], reason)
            return False
        code = code_in(row.get("subject"), body) if row.get("category") == "codes" else ""
        if not row.get("pinged"):
            await push(push_text(row, account_email, link, code), mailbox.mail_object(row, account_email, link, code=code))
        if config()["spoken"]:
            summary = mailbox.plain(row.get("summary"), 160)
            spoken_code = bool(code) or row.get("category") == "codes" or has_code(summary)
            with _lock:
                _queue.append({"id": row["id"], "who": who(row), "summary": summary, "code": spoken_code,
                               "at": now, "row": row})
        return True
    except Exception:
        log.exception("mail news: could not announce mail #%s", row.get("id") if isinstance(row, dict) else row)
        return False


def names_of(items):
    seen = []
    for item in items:
        if item["who"] not in seen:
            seen.append(item["who"])
    return seen


def joined(names):
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def line_for(items, rng=random):
    """One short line for the mails waiting to be said."""
    if len(items) == 1:
        item = items[0]
        if item["code"]:
            return rng.choice(LINES["code"]).format(who=item["who"])
        return rng.choice(LINES["one"]).format(who=item["who"], summary=item["summary"].rstrip(" .?!"))
    names = names_of(items)
    if len(items) == 2 and len(names) == 2:
        return rng.choice(LINES["two"]).format(first=names[0], second=names[1])
    count = COUNTS.get(len(items), str(len(items)))
    return rng.choice(LINES["many"]).format(count=count, names=joined(names[:NAMES_SAID]))


def desk(now=None):
    """free, busy or away: whether he can be spoken to at his desk right now."""
    from . import brains, character, lockguard, proactive, selfrestart

    now = time.time() if now is None else now
    if character.guests():
        return "away", "guests are over"
    from . import streamer

    if streamer.on():
        return "away", "streamer mode is on"
    ears = selfrestart.ears_view()
    state = ears["state"]
    if ears["age"] is None or ears["age"] > EARS_FRESH_S or not state or state in EARS_AWAY:
        return "away", f"the ears are {state or 'not reporting'}"
    screen = lockguard.screen()
    if screen != "unlocked":
        return "away", f"the screen is {screen or 'unknown'}"
    if state not in EARS_FREE:
        return "busy", f"the ears are {state}"
    if brains.any_busy():
        return "busy", "a turn is running"
    if proactive.waiting_on_him():
        return "busy", "a question waits on him"
    after = proactive.config()["after_turn_min"]
    held = proactive.talk_blockers(proactive.talk(now, after * 60), after)
    if held:
        return "busy", held[0]
    probe = proactive.desk_call(["probe"])
    if "call" not in probe:
        return "busy", f"the desk could not be read: {probe.get('why') or 'no answer'}"
    if probe.get("call"):
        return "busy", f"he is in a call ({probe['call']})"
    if probe.get("dictating"):
        return "busy", "he is dictating"
    if probe.get("fullscreen"):
        return "busy", "a window is fullscreen"
    return "free", ""


def still_news(item):
    try:
        return not mailack.known(item["row"])
    except Exception:
        return True


def say(line):
    from . import proactive

    return proactive.desk_call(["tell", line], persona="diablo")


def tick(now=None, rng=random):
    """Synchronous, in a worker thread: says what waits, when the moment is right. The line it said, or None."""
    now = time.time() if now is None else now
    with _lock:
        if not _queue:
            return None
        if not config()["enabled"] or not config()["spoken"]:
            _queue.clear()
            return None
        _queue[:] = [item for item in _queue if now - item["at"] <= WAIT_MAX_S]
        items = list(_queue)
    if not items:
        return None
    if now - items[-1]["at"] < GATHER_S and now - items[0]["at"] < GATHER_MAX_S:
        return None
    where, why = desk(now)
    if where == "away":
        drop(items)
        log.info("mail news: %d mail not said, %s", len(items), why)
        return None
    if where == "busy":
        return None
    fresh = [item for item in items if still_news(item)]
    if not fresh:
        drop(items)
        return None
    line = line_for(fresh, rng)
    said = say(line)
    if not said.get("ok"):
        why = str(said.get("why") or "")
        if not why.startswith("busy"):
            drop(items)
        log.info("mail news: not said: %s", why)
        return None
    drop(items)
    try:
        mailack.mark([{"mail_id": item["id"], "message_id": item["row"].get("message_id")} for item in fresh],
                     "announced", now)
    except Exception:
        log.exception("mail news: could not keep what was said")
    log.info("mail news: said %d mail", len(fresh))
    return line


def drop(items):
    ids = {id(item) for item in items}
    with _lock:
        _queue[:] = [item for item in _queue if id(item) not in ids]


def waiting():
    with _lock:
        return len(_queue)


async def run():
    """The loop the hub starts beside the mail handler: a look every few seconds while mail waits to be said."""
    while True:
        try:
            if waiting():
                await asyncio.to_thread(tick)
        except Exception:
            log.exception("mail news: look failed")
        await asyncio.sleep(TICK_S)
