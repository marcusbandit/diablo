"""Login and verification codes from mail, told to the owner within seconds, once, whichever inbox they came to.

The one path that tells a code. Two things feed it, both through tell():

- A fast loop (run) that every mail.codes.poll_seconds looks at the newest envelopes in the inbox of every
  account in mail.accounts, reads each new mail with --preview so it stays unread, and asks the one detector,
  hub/mailcode.py, for a code. It never waits for the model sorter.
- The sorter path (hub/parts/mail/mailbox.py handle_mail), which asks the same before its model call for every mail it
  reads, Spam included. It catches what the fast loop missed: a read that failed, mail that came while the hub
  was down, a mail older than the newest page.

tell() keeps one row per mail in the codes table of mail.db, keyed by Message-ID (account, box and uid when a
mail has none), so the same mail is told once whichever path or inbox saw it first. A mail with no code, or
only a booking PIN, is never told here. A code older than mail.codes.max_age_min is stale by the time it is
read and stays quiet, and so does a code in his own mail or from a sender a kept fact says to ignore.
mailnews.arrived stays quiet for a mail told here, and mailbox skips its ping.

Settings: components.mailcodes switches it off; mail.codes.poll_seconds (6) and mail.codes.max_age_min (30).
"""

import asyncio
import email.utils
import html
import logging
import time
from email.utils import parseaddr

from ... import loops, mailcode, settings

log = logging.getLogger(__name__)

# Every look is one himalaya process and one IMAP login per account. Six seconds over two accounts is the rate the
# old watcher kept on one account at three seconds for months without Gmail throttling it.
DEFAULTS = {"mail.codes.poll_seconds": "6", "mail.codes.max_age_min": "30"}
PAGE = 10
READ_TIMEOUT = 15
SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS codes (
    key TEXT PRIMARY KEY,
    account TEXT NOT NULL,
    uid TEXT NOT NULL,
    message_id TEXT NOT NULL DEFAULT '',
    sender TEXT NOT NULL DEFAULT '',
    code TEXT NOT NULL DEFAULT '',
    told REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS code_seen (
    account TEXT PRIMARY KEY,
    last_uid INTEGER NOT NULL
);
"""
_ready = set()
_lock = {"loop": None, "lock": None}


def lock():
    """One lock for tell() in the running event loop."""
    loop = asyncio.get_running_loop()
    if _lock["loop"] is not loop:
        _lock.update(loop=loop, lock=asyncio.Lock())
    return _lock["lock"]


def setting(key):
    value = settings.get(key)
    return str(value if value not in (None, "") else DEFAULTS.get(key, ""))


def number(key):
    try:
        return float(setting(key))
    except ValueError:
        return float(DEFAULTS[key])


def on():
    from ... import components

    try:
        return components.on("mailcodes")
    except Exception:
        log.exception("mail codes: could not read whether the component is on")
        return False


def tables():
    from ..mail import mailstore

    path = str(mailstore.db_path())
    if path not in _ready:
        with mailstore._lock:
            mailstore.conn().executescript(SCHEMA_SQL)
        _ready.add(path)


def reset_for_tests():
    _ready.clear()
    _lock.update(loop=None, lock=None)
    _failing.clear()


def key_of(account, box, uid, message_id):
    value = "".join(str(message_id or "").split()).strip("<>").lower()
    return f"id:{value}" if value else f"uid:{account}/{box}/{uid}"


def told(message_id="", account="", box="inbox", uid=""):
    """The row of a mail whose code was told, or None."""
    from ..mail import mailbox

    tables()
    keys = [key_of(account, box, uid, message_id)]
    if message_id:
        keys.append(key_of(account, box, uid, ""))
    marks = ",".join("?" * len(keys))
    rows = mailbox.query(f"SELECT * FROM codes WHERE key IN ({marks})", keys)
    return rows[0] if rows else None


def sent_at(headers):
    try:
        moment = email.utils.parsedate_to_datetime(str((headers or {}).get("date") or ""))
    except (TypeError, ValueError, IndexError):
        return None
    return moment.timestamp() if moment and moment.tzinfo else None


def who(headers):
    name, address = parseaddr(str((headers or {}).get("from") or ""))
    from ..mail import mailnews

    return mailnews.who({"sender_name": name, "sender": address.lower()})


def push_text(name, subject, code, link, account_email):
    head = f"<b>{html.escape(name)}</b>: {html.escape(subject)}" if subject else f"<b>{html.escape(name)}</b>"
    tail = f"\n<a href=\"{html.escape(link)}\">Open in Gmail</a>, {html.escape(account_email)}" if link else ""
    return f"{head}\n<b>Code</b> {html.escape(code)}{tail}"


async def tell(account, account_email, uid, headers, body, box="inbox", now=None):
    """Tell the code in this mail once. The Found it told now or before, or None when it has no code, comes from
    his own account or a sender he asked to ignore, is stale, or the push failed (the next path that reads it
    tries again). Never raises. One tell runs at a time, so a mail is only counted as told once its push went out,
    and the other path waits for that instead of taking a half-done claim for a told code."""
    from ..mail import mailbox, mailnews

    try:
        headers = headers or {}
        subject = str(headers.get("subject") or "")
        found = await asyncio.to_thread(mailcode.find, subject, body)
        if not found:
            return None
        name_part, sender = parseaddr(str(headers.get("from") or ""))
        sender = sender.lower()
        if sender in {address.lower() for address in mailbox.accounts().values()}:
            return None
        if await asyncio.to_thread(mailnews.ignored, {"sender": sender, "sender_name": name_part}):
            return None
        message_id = str(headers.get("message-id") or "")
        async with lock():
            tables()
            if told(message_id, account, box, uid):
                return found
            now = time.time() if now is None else now
            sent = sent_at(headers)
            if sent is not None and now - sent > number("mail.codes.max_age_min") * 60:
                log.info("mail codes: %s %s/%s holds a code too old to tell", account, box, uid)
                return None
            name = who(headers)
            link = mailbox.gmail_link(account_email, message_id) if message_id else ""
            row = {"id": f"code-{key_of(account, box, uid, message_id)}", "sender_name": name, "sender": sender,
                   "subject": subject, "summary": mailbox.plain(subject, 160) or "A sign-in code"}
            card = mailbox.mail_object(row, account_email, link, code=found.code)
            if not await mailnews.push(push_text(name, subject, found.code, link, account_email), card):
                return None
            mailbox.write("INSERT OR IGNORE INTO codes (key, account, uid, message_id, sender, code, told)"
                          " VALUES (?, ?, ?, ?, ?, ?, ?)",
                          (key_of(account, box, uid, message_id), account, f"{box}:{uid}", message_id, sender,
                           found.code, now))
        log.info("mail codes: told the code in %s %s/%s (%s)", account, box, uid, found.how)
        # Kept by its Message-ID only: a fingerprint of sender and subject would mute the next code from the same place.
        mailnews.queue_code(name, {"message_id": message_id}, now)
        return found
    except Exception:
        log.exception("mail codes: could not tell the code in %s %s/%s", account, box, uid)
        return None


def last_seen(account):
    from ..mail import mailbox

    tables()
    rows = mailbox.query("SELECT last_uid FROM code_seen WHERE account = ?", (account,))
    return rows[0]["last_uid"] if rows else None


def remember(account, uid):
    from ..mail import mailbox

    mailbox.write("INSERT OR REPLACE INTO code_seen (account, last_uid) VALUES (?, ?)", (account, int(uid)))


def newest(account):
    from ..mail import mailbox

    envs = mailbox.envelopes(account, 1, "", size=PAGE, timeout=READ_TIMEOUT, tries=1)
    return {int(env["id"]): env for env in envs if str(env.get("id", "")).isdigit()}


async def scan(account, account_email):
    """One look at an account's inbox: every mail newer than the last one looked at gets its code told. The
    first look only notes where the inbox stands. A read that fails is left to the sorter path."""
    from ..mail import mailbox

    envs = await asyncio.to_thread(newest, account)
    last = last_seen(account)
    if last is None:
        remember(account, max(envs, default=0))
        return 0
    fresh = sorted(uid for uid in envs if uid > last)
    for uid in fresh:
        try:
            headers, body = await asyncio.to_thread(mailbox.read, account, uid, "", READ_TIMEOUT, 1)
        except Exception as error:
            log.info("mail codes: could not read %s/%s, the sorter will: %s", account, uid, str(error)[:160])
        else:
            await tell(account, account_email, uid, headers, body)
        remember(account, uid)
    return len(fresh)


_failing = {}


async def tick():
    from ..mail import mailbox

    if mailbox.setting("mail.enabled") not in ("1", "true", "on"):
        return
    for account, account_email in mailbox.accounts().items():
        try:
            await scan(account, account_email)
        except Exception as error:
            # Once per outage, not every few seconds: the sorter path logs and counts real failures.
            why = str(error)[:200]
            if _failing.get(account) != why:
                log.info("mail codes: could not look at %s: %s", account, why)
            _failing[account] = why
        else:
            if _failing.pop(account, None) is not None:
                log.info("mail codes: %s can be read again", account)


async def run():
    """The fast loop the hub starts beside the mail handler."""
    log.info("mail codes: looking for codes every %ss", setting("mail.codes.poll_seconds"))
    while True:
        started = time.monotonic()
        try:
            await tick()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("mail codes: look failed")
        if not await loops.rest(max(1.0, number("mail.codes.poll_seconds") - (time.monotonic() - started))):
            return
