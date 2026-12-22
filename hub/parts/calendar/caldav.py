"""CalDAV (RFC 4791): iCloud, Fastmail, Nextcloud and every other server that takes a name and an app password."""

import datetime as dt
import re
from urllib.parse import unquote, urljoin
from xml.etree import ElementTree

from ..connections.wire import Problem
from . import ics, net, secret

DAV, CAL, APPLE = "{DAV:}", "{urn:ietf:params:xml:ns:caldav}", "{http://apple.com/ns/ical/}"
ASK = '<?xml version="1.0" encoding="utf-8"?><d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav" xmlns:a="http://apple.com/ns/ical/"><d:prop>{}</d:prop></d:propfind>'
WINDOW = ('<?xml version="1.0" encoding="utf-8"?><c:calendar-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:prop><d:getetag/><c:calendar-data/></d:prop>'
          '<c:filter><c:comp-filter name="VCALENDAR"><c:comp-filter name="VEVENT"><c:time-range start="{:%Y%m%dT000000Z}" end="{:%Y%m%dT000000Z}"/></c:comp-filter></c:comp-filter></c:filter></c:calendar-query>')
WRITES = {f"{DAV}{name}" for name in ("all", "write", "write-content", "bind")}


class Plain(ElementTree.TreeBuilder):
    """A tree of an answer that declares no document type, so nothing in it stands for more than it says."""

    def doctype(self, name, public, system):
        raise Problem("strange")


def _answers(method, address, account, password, body, depth):
    """(address it ended at, [(href, its properties)])."""
    at, _, raw = net.call(method, address, home=account["address"], follow=True, fine=(207,), auth=(account["user"], password), content=body.encode(),
                          headers={"Content-Type": "application/xml; charset=utf-8", "Depth": str(depth)})
    try:
        root = ElementTree.fromstring(raw, ElementTree.XMLParser(target=Plain()))
    except ElementTree.ParseError:
        raise Problem("strange") from None
    found = []
    for each in root.iter(f"{DAV}response"):
        good = {}
        for held in each.findall(f"{DAV}propstat"):
            if " 200" in (held.findtext(f"{DAV}status") or " 200"):
                good.update({child.tag: child for props in held.findall(f"{DAV}prop") for child in props})
        found.append((urljoin(at, (each.findtext(f"{DAV}href") or "").strip()), good))
    return at, found


def _named(props, tag):
    found = props.get(tag)
    href = found.find(f"{DAV}href") if found is not None else None
    return (href.text or "").strip() if href is not None else ""


def _principal(account, password):
    """Where the server keeps what belongs to him. The address he gave may be any of the server's."""
    failed = None
    for address in dict.fromkeys((account["address"], urljoin(account["address"], "/.well-known/caldav"), urljoin(account["address"], "/"))):
        try:
            at, found = _answers("PROPFIND", address, account, password, ASK.format("<d:current-user-principal/>"), 0)
        except Problem as problem:
            if problem.code in ("key", "slow", "strange"):
                raise
            failed = failed or problem
            continue
        for _, props in found:
            if href := _named(props, f"{DAV}current-user-principal"):
                return urljoin(at, href)
    raise Problem("no_calendar" if failed is None or failed.code in ("gone", "refused", "not_allowed", "moved") else failed.code)


def find(account, password):
    """(where his calendars are, his own addresses there)."""
    principal = _principal(account, password)
    at, found = _answers("PROPFIND", principal, account, password, ASK.format("<c:calendar-home-set/><c:calendar-user-address-set/>"), 0)
    for _, props in found:
        if home := _named(props, f"{CAL}calendar-home-set"):
            held = props.get(f"{CAL}calendar-user-address-set")
            mine = [re.sub(r"^mailto:", "", (each.text or "").strip(), flags=re.I) for each in held.iter(f"{DAV}href")] if held is not None else []
            return urljoin(at, home), sorted({each for each in (*mine, account["user"]) if "@" in each and "/" not in each})
    raise Problem("no_calendar")


def calendars(account):
    password = secret.of(account)
    home = find(account, password)[0]
    wanted = "<d:displayname/><d:resourcetype/><c:supported-calendar-component-set/><a:calendar-color/><d:current-user-privilege-set/>"
    listed = []
    for address, props in _answers("PROPFIND", home, account, password, ASK.format(wanted), 1)[1]:
        kind, holds, may = (props.get(tag) for tag in (f"{DAV}resourcetype", f"{CAL}supported-calendar-component-set", f"{DAV}current-user-privilege-set"))
        if kind is None or kind.find(f"{CAL}calendar") is None or holds is not None and "VEVENT" not in [each.get("name") for each in holds]:
            continue
        name = (props[f"{DAV}displayname"].text or "").strip() if f"{DAV}displayname" in props else ""
        color = (props[f"{APPLE}calendar-color"].text or "").strip()[:7] if f"{APPLE}calendar-color" in props else ""
        listed.append({"remote": address, "name": name or unquote(address.rstrip("/").rpartition("/")[2]), "color": color, "main": False,
                       "writes": may is None or any(each.tag in WRITES for each in may.iter())})
    return listed


def events(account, calendar, first, last):
    """What happens in a calendar, and whether all of it is there. An answer that keeps something back, an event or the rest of
    the list, is not whole, and one with nothing but that is no answer."""
    body = WINDOW.format(first - dt.timedelta(days=1), last + dt.timedelta(days=2))
    out, whole, given, room = [], True, 0, ics.Room()
    for address, props in _answers("REPORT", calendar["remote"], account, secret.of(account), body, 1)[1]:
        held = props.get(f"{CAL}calendar-data")
        if held is None:
            whole = False
            continue
        given += 1
        found, read = ics.expand(ics.parse(held.text), first, last, account["mine"], room)
        out += [dict(each, ref=address) for each in found]
        whole = whole and read
    if not whole and not given:
        raise Problem("away")
    return out, whole
