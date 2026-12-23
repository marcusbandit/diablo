"""His calendar accounts: adding one, looking at it, and letting it go. One is only kept once it answered."""

import datetime as dt
import logging
import threading
import time
from urllib.parse import urlsplit

from ... import events, owner
from ..connections import addresses
from ..connections.wire import Problem
from . import caldav, feed, google, news, outlook, secret, signing, store
from .words import NAMES

logger = logging.getLogger(__name__)

ICS, CALDAV = "ics", "caldav"
KINDS = {ICS: feed, CALDAV: caldav, signing.GOOGLE: google, signing.OUTLOOK: outlook}
BACK_DAYS, AHEAD_DAYS = 31, 400
_looking = {}
_lock = threading.Lock()
_changing = threading.Lock()


def any_there():
    return bool(store.accounts())


def window():
    today = dt.datetime.now(owner.zone()).date()
    return today - dt.timedelta(days=BACK_DAYS), today + dt.timedelta(days=AHEAD_DAYS)


def changed_now():
    events.publish({"kind": "panel", "modules": ["calendar", "calendars", "today"]})
    events.publish({"kind": "calendars"})


def _take(source, account, calendar):
    """Reads one calendar into the copy, and what is new in it into the news."""
    began = time.time()
    found, whole = source.events(account, calendar, *window())
    news.seen(calendar, store.replace(calendar["id"], found, whole, began), AHEAD_DAYS)


def look(account_id):
    """Reads an account whole: its calendars, then what is in each he shows. What could not be read keeps its last copy.
    The code of what stood in the way, or nothing."""
    with _lock:
        turn = _looking.setdefault(account_id, threading.Lock())
    with turn:
        account = store.account(account_id)
        if account is None:
            return "missing"
        source, problem = KINDS[account["kind"]], ""
        try:
            if account["kind"] in signing.DOORS:
                signing.keep(account)
            store.keep_calendars(account_id, source.calendars(account))
            for calendar in store.calendars(account_id):
                if calendar["shown"]:
                    try:
                        _take(source, account, calendar)
                    except Problem as failed:
                        if failed.code in ("key", "signed_out"):
                            raise
                        problem = problem or failed.code
                    except Exception:
                        logger.exception("could not read the calendar %s", calendar["id"])
                        problem = problem or "strange"
        except Problem as failed:
            problem = failed.code
        store.change_account(account_id, problem=problem, checked=time.time())
        return problem


def refresh(calendar_id):
    """Reads one calendar again right after something in it was changed. When that fails the next round does it: the change is made, so nothing
    here may say otherwise. Returns whether it was read."""
    calendar = next((each for each in store.calendars() if each["id"] == calendar_id), None)
    account = store.account(calendar["account"]) if calendar else None
    if account is None:
        return False
    with _lock:
        turn = _looking.setdefault(account["id"], threading.Lock())
    read = False
    try:
        with turn:
            _take(KINDS[account["kind"]], account, calendar)
        read = True
    except Exception as error:
        logger.info("a calendar could not be read after a change: %s", getattr(error, "code", type(error).__name__))
    changed_now()
    return read


def add(kind, address, *, name="", user="", password=""):
    """Adds an account that takes a password or a secret address, once it answered. Raises Problem."""
    address = addresses.address(address.strip().replace("webcal://", "https://", 1), his=False)
    place = urlsplit(address)
    about = {"kind": kind, "name": name.strip() or NAMES.get(kind) or place.hostname, "address": address, "user": user.strip(), "mine": []}
    if kind == ICS:
        about["address"], password = f"{place.scheme}://{place.netloc}/", address
    elif not about["user"]:
        raise Problem("user")
    elif not password:
        raise Problem("secret")
    else:
        about["mine"] = caldav.find(about, password)[1]
    return kept(about, password)


def kept(about, key, known=None):
    """Keeps a new account and reads it. One that cannot be read is let go again."""
    secret.usable()
    account = store.add_account(**about)
    try:
        secret.put(account, key, known)
        problem = look(account["id"])
    except Exception:
        remove(account["id"])
        raise
    if problem and (about["kind"] == ICS or not store.calendars(account["id"])):
        remove(account["id"])
        raise Problem(problem)
    changed_now()
    return account


def _known(kind, mail, account_id):
    """The account a sign in is for: the one he did it for, else the one that is there under that address, or nothing. Raises Problem."""
    if not account_id:
        return next((each for each in store.accounts() if each["kind"] == kind and each["user"].lower() == mail.lower()), None)
    account = store.account(account_id)
    if account is None:
        raise Problem("missing")
    if account["user"].lower() != mail.lower():
        raise Problem("other_account")
    return account


def _ticked(new, mail):
    """Reads a day of his first calendar with the new tokens, while the old ones still stand: he may have left out a box."""
    source, today = KINDS[new["kind"]], window()[0]
    main = next((each for each in source.calendars(new) if each["main"]), None)
    try:
        if main:
            source.events({**new, "mine": [mail]}, main, today, today)
    except Problem as problem:
        if problem.code == "not_allowed":
            raise
        logger.info("a new sign in could not read its calendar yet: %s", problem.code)


def signed_in(said):
    """Ends a sign in: a new account, or one he signed in to again. What it is called. Raises Problem."""
    draft, tokens, about = signing.finish(said)
    kind, mail = draft["kind"], ""
    new = {"kind": kind, "address": draft["address"], "token": tokens["access"]}
    try:
        mail = KINDS[kind].who(new)
        if not mail:
            raise Problem("strange")
        _known(kind, mail, draft["account"])
        _ticked(new, mail)
        with _changing:
            account = _known(kind, mail, draft["account"])
            signing.take(account, tokens, about) if account else None
        account = account or kept({"kind": kind, "name": NAMES[kind], "address": draft["address"], "user": mail, "mine": [mail]}, tokens, about)
    except Problem as problem:
        if not signing.shares(kind, about["client"], mail):
            signing.give_back(kind, tokens, about)
        raise Problem({"not_allowed": "unticked", "api_off": "api_off_new"}.get(problem.code, problem.code)) from None
    look(account["id"])
    changed_now()
    events.publish({"kind": "calendars", "signed_in": account["id"]})
    return account["name"]


def remove(account_id):
    account = store.account(account_id)
    if account is None:
        raise Problem("missing")
    if account_id == secret.FEED:
        raise Problem("feed")
    with _changing:
        secret.usable()
        store.remove_account(account_id)
        signing.let_go(account) if account["kind"] in signing.DOORS else secret.drop(account)
    changed_now()


def feed_there():
    """The secret address in local.env is an account of its own, there while the address is."""
    there = store.account(secret.FEED) is not None
    if secret.fed() and not there:
        store.add_account(ICS, NAMES["feed"], "", account_id=secret.FEED)
    elif there and not secret.fed():
        store.remove_account(secret.FEED)
