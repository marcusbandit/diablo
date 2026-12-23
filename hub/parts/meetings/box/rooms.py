"""What differs between the services: which links they take, and what stands on their pages.

A page is read as assistive software sees it (Playwright's snapshot), so a thing is known by its role and its visible name, and
all of those stand in SIGNS. When a service renames a button, one line there is the fix. A sign is the roles it can have, or
nothing for any words on the page, and what its name looks like, in English and Danish.

Nothing here gets around a waiting room, a sign-in or a captcha: they are only told apart.
"""

import os
import re
from difflib import SequenceMatcher
from typing import NamedTuple
from urllib.parse import parse_qs, quote, urlsplit

EXAMPLE = "DIABLO_MEETING_EXAMPLE"
LINK_CHARS = 2000


class Sign(NamedTuple):
    roles: tuple
    name: re.Pattern


def sign(roles, name):
    return Sign(tuple(roles.split()), re.compile(name, re.I))


CAPTCHA = sign("", r"\b(i'?m|i am) not a robot|verify (that )?you('re| are) (a )?human|type the characters you see|enter the characters|jeg er ikke en robot|bekræft, at du er et menneske|skriv de tegn")
ITEMS = ("listitem", "treeitem", "row", "article", "option")

SIGNS = {
    "meet": {
        "name": sign("textbox", r"^(your name|dit navn|hvad hedder du)"),
        "join": sign("button", r"^(ask to join|join now|anmod om at deltage|deltag nu)"),
        "dismiss": sign("button", r"^(got it|dismiss|ok|forstået|luk)$"),
        "camera_off": sign("button", r"^(turn off camera|slå kamera(et)? fra)"),
        "microphone_on": sign("button", r"^(turn on microphone|slå mikrofon(en)? til)"),
        "in": sign("button", r"^(leave call|forlad opkald(et)?)"),
        "leave": sign("button", r"^(leave call|forlad opkald(et)?)"),
        "leave_sure": sign("button", r"^(leave meeting|just leave the call|forlad mødet|forlad kun opkaldet)"),
        "waiting": sign("", r"^asking to (be let in|join)|wait until a meeting host|you'll join the call when someone lets you in|anmoder om at (deltage|blive lukket ind)|vent, indtil en mødevært"),
        "refused": sign("", r"you can'?t join this (video )?(call|meeting)|denied your request|no one responded to your request|check your meeting code|du kan ikke deltage i (dette|denne)|afviste din anmodning|ingen (har )?svare(t|de) på din anmodning"),
        "removed": sign("", r"you('ve| have) been removed from the (meeting|call)|du er blevet fjernet fra"),
        "ended": sign("", r"^(you left the meeting|the (call|meeting) (has )?ended|your meeting has ended|du har forladt mødet|(mødet|opkaldet) er (slut|afsluttet))"),
        "sign_in": sign("", r"^(sign in to join|you need to sign in|log ind for at deltage|du skal (være logget|logge) ind)"),
        "chat_open": sign("button", r"^(chat with everyone|chat med alle)"),
        "chat_field": sign("textbox", r"^(send a message|send en besked)"),
        "chat_send": sign("button", r"^(send a message|send message|send en besked|send besked)"),
        "chat_list": sign("list log region", r"(chat|in-call) messages|beskeder"),
        "people_open": sign("button", r"^(people|show everyone|personer|deltagere)"),
        "people_list": sign("list", r"^(participants|in call|deltagere|i opkaldet)"),
        "speaking": sign("listitem group region", r"^(?P<who>.+?),? (is speaking|taler)$"),
    },
    "zoom": {
        "browser": sign("link button", r"^(join from (your )?browser|deltag (via|fra) (din )?browser(en)?)"),
        "launch": sign("button link", r"^(launch meeting|start møde(t)?)$"),
        "name": sign("textbox", r"^(your name|dit navn)"),
        "join": sign("button", r"^(join|deltag)$"),
        "dismiss": sign("button", r"^(got it|ok|reject all|decline cookies|forstået|afvis alle)$"),
        "audio": sign("button", r"^(join audio by computer|join audio|deltag i lyd via computer|deltag med computerlyd)"),
        "camera_off": sign("button", r"^(stop (my )?video|stop video)"),
        "microphone_on": sign("button", r"^(unmute( my microphone)?|slå (min )?(mikrofon|lyd)(en)? til)"),
        "in": sign("button", r"^(leave|forlad)$|^(open|close) the (chat|participants)|^(open|close) the manage participants"),
        "leave": sign("button", r"^(leave|forlad)$"),
        "leave_sure": sign("button menuitem", r"^(leave meeting|forlad møde(t)?)$"),
        "waiting": sign("", r"(host|vært)(?=.{0,90}(let you in|lukker dig ind))|please wait.{0,40}(host|meeting)|waiting for the host|venter på,? at værten"),
        "refused": sign("", r"this meeting (link|id) is (invalid|not valid)|invalid meeting id|meeting passcode (is )?(wrong|incorrect)|you (have been|were) denied|unable to join this meeting|mødelinket er ugyldigt"),
        "removed": sign("", r"you have been removed|removed (you|by the host)|du er blevet fjernet"),
        "ended": sign("", r"this meeting has (been )?ended|meeting has been ended|the host has ended|mødet er (blevet )?afsluttet"),
        "sign_in": sign("", r"sign in to join|authorized attendees only|requires? (you to )?(sign|log) ?in|this meeting requires authentication|log ind for at deltage"),
        "chat_open": sign("button", r"^(open the chat|chat|åbn chat)"),
        "chat_field": sign("textbox", r"^(type message here|type a message|message|skriv (en )?(besked|meddelelse))"),
        "chat_send": sign("button", r"^send"),
        "chat_list": sign("list log grid", r"chat (message )?list|chat messages|beskeder"),
        "people_open": sign("button", r"^(open the (manage )?participants|participants|åbn deltagere|deltagere)"),
        "people_list": sign("list listbox grid", r"participants? list|participants|deltagere"),
        "speaking": sign("listitem group region", r"^(?P<who>.+?),? (is (speaking|talking)|active speaker|taler)$"),
    },
    "teams": {
        "browser": sign("button link", r"^(continue on this browser|join on this browser|fortsæt i denne browser|deltag i denne browser)"),
        "name": sign("textbox", r"^(type your name|enter your name|your name|skriv dit navn|indtast dit navn|angiv dit navn)"),
        "join": sign("button", r"^(join now|deltag nu)"),
        "dismiss": sign("button", r"^(got it|dismiss|not now|reject|forstået|ikke nu|afvis|luk)$"),
        "camera_off": sign("button switch checkbox", r"^(turn camera off|turn off camera|slå kamera(et)? fra)"),
        "microphone_on": sign("button switch checkbox", r"^(unmute( mic)?|turn mic on|slå (lyden|mikrofonen) til)"),
        "in": sign("button menuitem", r"^(leave|forlad)\b"),
        "leave": sign("button menuitem", r"^(leave|forlad)\b"),
        "leave_sure": sign("button menuitem", r"^(leave meeting|forlad møde(t)?)$"),
        "waiting": sign("", r"(someone|people) (will|should|in the meeting should) let you in|let(ting)? people know you're waiting|when the meeting starts|waiting for someone to let you in|nogen lukker dig (snart )?ind|du lukkes snart ind"),
        "refused": sign("", r"denied access to (the|this) meeting|your request to join was declined|no one (let you in|responded)|couldn'?t join the meeting|du har fået afslag|adgang til mødet blev nægtet"),
        "removed": sign("", r"(you've|you have|you were) (been )?removed from (the|this) meeting|du er blevet fjernet fra"),
        "ended": sign("", r"^(you left the meeting|the meeting (has )?ended|this meeting has ended|du har forladt mødet|mødet er (slut|afsluttet))"),
        "sign_in": sign("", r"sign in to (join|continue)|only people with (an account|access)|enter your email|we need to verify (you|your)|log på for at deltage|angiv din mailadresse"),
        "chat_open": sign("button", r"^(chat|show conversation|vis samtale)"),
        "chat_field": sign("textbox", r"^(type a (new )?message|skriv en (ny )?(besked|meddelelse))"),
        "chat_send": sign("button", r"^send"),
        "chat_list": sign("list log region", r"chat messages|message list|chat content|beskeder|meddelelser"),
        "people_open": sign("button", r"^(people|show participants|personer|vis deltagere)"),
        "people_list": sign("tree list", r"participants|attendees|in (this|the) meeting|deltagere|i mødet"),
        "speaking": sign("listitem group menuitem", r"^(?P<who>.+?),? (is speaking|taler)\b"),
    },
}
SIGNS["example"] = SIGNS["meet"]


def words(text):
    return " ".join(str(text or "").split())


def walk(tree):
    """Every node of a page that has a role, from the top."""
    for node in tree if isinstance(tree, list) else [tree]:
        if isinstance(node, dict):
            yield node
            yield from walk(node.get("children") or [])


def said(node):
    """The words in a node, each piece on its own."""
    if isinstance(node, str):
        return [words(node)] if words(node) else []
    children = node.get("children") or []
    found = [words(node.get("text"))] if words(node.get("text")) else []
    for child in children:
        found += said(child)
    return found or ([words(node["name"])] if words(node.get("name")) else [])


def without(tree, *lists):
    """The page without what other people wrote on it, so that nobody can type his way to an end of the meeting."""
    if isinstance(tree, list):
        return [without(each, *lists) for each in tree if not (isinstance(each, dict) and any(fits(each, sign) for sign in lists))]
    if isinstance(tree, dict) and tree.get("children"):
        return {**tree, "children": without(tree["children"], *lists)}
    return tree


def fits(node, sign):
    return sign is not None and node.get("role") in sign.roles and bool(sign.name.search(words(node.get("name"))))


def written(tree, sign):
    """Whether these words stand anywhere on the page."""
    if sign is None:
        return False
    return any(sign.name.search(each) for node in tree if isinstance(node, dict) or node for each in [*said(node), *(words(held.get("name")) for held in walk(node))])


class Room:
    """One service. `withholds` says whether its pictures are kept from being decoded (pictures.js)."""

    id, hosts, signs_in, withholds = "", (), (), True

    @property
    def signs(self):
        return SIGNS[self.id]

    def takes(self, link):
        """The address to open for this link, or nothing when it is not a link to one of its meetings."""
        try:
            found = urlsplit(link)
            port = found.port
        except ValueError:
            return ""
        if found.scheme != "https" or port or found.username is not None or found.password is not None or not self.ours(found.hostname):
            return ""
        return self.address(found.hostname, found.path.rstrip("/"), {key: each[0] for key, each in parse_qs(found.query).items()})

    def address(self, host, path, asked):
        raise NotImplementedError

    def ours(self, host):
        return any(host == each or each.startswith(".") and (host or "").endswith(each) for each in self.hosts)

    def goes(self, address):
        """Where the page wants to go: nothing when it stays with the service, else `sign_in` or `away`."""
        found = urlsplit(address)
        if found.scheme != "https":
            return "" if address in ("about:blank", "about:srcdoc") else "away"
        host = found.hostname or ""
        if any(host == each or host.endswith(f".{each}") for each in self.signs_in):
            return "sign_in"
        if not self.ours(host):
            return "away"
        return "sign_in" if re.match(r"/(web/)?(signin|sign_in|login|saml|sso|oauth2?)\b", found.path, re.I) else ""

    def find(self, tree, key):
        """The thing on the page that this sign stands for."""
        sign = self.signs.get(key)
        return next((node for node in walk(tree) if node.get("ref") and fits(node, sign)), None) if sign else None

    def state(self, tree, been=False):
        """What the page says about where he is, or nothing when it says nothing. `been` once he was in the meeting."""
        tree = without(tree, self.signs.get("chat_list"), self.signs.get("people_list"))
        inside = self.find(tree, "in") is not None
        if been and inside:
            return "in"
        if written(tree, CAPTCHA):
            return "captcha"
        for state in ("removed", "ended", "refused", "waiting"):
            if written(tree, self.signs.get(state)):
                return state
        if inside and not self.find(tree, "join"):
            return "in"
        return "sign_in" if written(tree, self.signs.get("sign_in")) and not self.find(tree, "name") else ""

    def step(self, tree, name, done=()):
        """The next thing to do on the way in: what for, the mark of the thing, and what to write in it. Nothing when there is none."""
        for key in ("dismiss", "browser", "launch"):
            node = self.find(tree, key)
            if node and key not in done:
                return key, node["ref"], None
        field = self.find(tree, "name")
        if field and words(field.get("text")) != words(name):
            return "name", field["ref"], name
        for key in ("camera_off", "microphone_on", "join"):
            node = self.find(tree, key)
            if node and key not in done and not node.get("disabled"):
                return key, node["ref"], None
        return None

    def people(self, tree):
        """The names of who is there, he himself last, or nothing when the page shows no list."""
        held = next((node for node in walk(tree) if fits(node, self.signs.get("people_list"))), None)
        if held is None:
            return None
        found = []
        for node in walk(held.get("children") or []):
            if node.get("role") in ITEMS:
                name = words(node.get("name")) or next(iter(said(node)), "")
                if name and name not in found:
                    found.append(name)
        return found

    def speaker(self, tree):
        """Who speaks now, by the name the page shows."""
        sign = self.signs.get("speaking")
        for node in walk(tree):
            if sign and node.get("role") in sign.roles and (found := sign.name.search(words(node.get("name")))):
                return found["who"]
        return ""

    def chat(self, tree):
        """What stands in the chat as (who, text), or nothing when the page does not show it."""
        held = next((node for node in walk(tree) if fits(node, self.signs.get("chat_list"))), None)
        if held is None:
            return None
        found = []
        for node in walk(held.get("children") or []):
            if node.get("role") in ITEMS and not any(each is not node and each.get("role") in ITEMS for each in walk(node)):
                lines = [each for each in said(node) if not re.fullmatch(r"(kl\. ?)?\d{1,2}[:.]\d{2}( ?[ap]\.?m\.?)?|now|just now|nu", each, re.I)]
                if len(lines) > 1:
                    found.append((lines[0], " ".join(lines[1:])))
        return found


class Meet(Room):
    id, hosts, signs_in = "meet", ("meet.google.com",), ("accounts.google.com",)

    def address(self, host, path, asked):
        return f"https://{host}{path}?hl=en" if re.fullmatch(r"/[a-z]{3}-[a-z]{4}-[a-z]{3}", path) else ""


class Zoom(Room):
    """A link opens the page of the meeting, and there he takes `Join from your browser`. Where the host has switched that off the page
    does not show it, and he does not get in another way."""

    id, hosts = "zoom", ("zoom.us", ".zoom.us")

    def address(self, host, path, asked):
        if not re.fullmatch(r"/(j|wc/join)/\d{9,12}|/wc/\d{9,12}/join", path):
            return ""
        return f"https://{host}{path}" + (f"?pwd={quote(asked['pwd'], safe='.')}" if asked.get("pwd") else "")


class Teams(Room):
    id, hosts = "teams", ("teams.microsoft.com", "teams.live.com", "teams.cloud.microsoft")
    signs_in = ("login.microsoftonline.com", "login.live.com", "login.microsoft.com")

    def address(self, host, path, asked):
        if re.fullmatch(r"/meet/\d{9,16}", path):
            return f"https://{host}{path}" + (f"?p={quote(asked['p'])}" if asked.get("p") else "")
        if re.fullmatch(r"/l/meetup-join/19(:|%3a)[\w%.@-]+/\d+", path, re.I):
            return f"https://{host}{path}" + (f"?context={quote(asked['context'])}" if asked.get("context") else "")
        return ""


class Example(Room):
    """The page of the tests (tests/fakemeeting.py)."""

    id, hosts, signs_in = "example", ("meet.example.com",), ("accounts.example.com",)

    def address(self, host, path, asked):
        return f"https://{host}{path}" if re.fullmatch(r"/room/[a-z]+", path) else ""


def rooms():
    return [Meet(), Zoom(), Teams(), *([Example()] if os.environ.get(EXAMPLE) else [])]


def room_for(link):
    """(the service a link belongs to, the address to open), or nothing for a link that none of them takes."""
    link = str(link or "").strip()
    if not link or len(link) > LINK_CHARS or not link.isprintable() or "\\" in link:
        return None
    return next(((room, address) for room in rooms() if (address := room.takes(link))), None)


def fresh(before, now):
    """What came in the chat since it was last read. A page may show only the end of it, and lines in it may be deleted or edited, so only what
    stands after the last line that was known is new."""
    whole = next((size for size in range(min(len(before), len(now)), 0, -1) if before[-size:] == now[:size]), 0)
    same = [each for each in SequenceMatcher(None, before, now, autojunk=False).get_matching_blocks() if each.size]
    if sum(each.size for each in same) > whole:
        return now[same[-1].b + same[-1].size:]
    return now[whole:]
