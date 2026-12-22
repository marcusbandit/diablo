"""A CalDAV server that is not one: it speaks enough of RFC 4791 for the hub to sign in, list, read and write."""

import base64
import re
from urllib.parse import urlsplit
from xml.etree import ElementTree
from xml.sax.saxutils import escape

import httpx

DAV, CAL = "{DAV:}", "{urn:ietf:params:xml:ns:caldav}"
HEAD = '<?xml version="1.0"?><d:multistatus xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav" xmlns:a="http://apple.com/ns/ical/">{}</d:multistatus>'
ONE = "<d:response><d:href>{}</d:href><d:propstat><d:prop>{}</d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat>{}</d:response>"
MISSING = "<d:propstat><d:prop><d:quota/></d:prop><d:status>HTTP/1.1 404 Not Found</d:status></d:propstat>"


def ics(*events, head=()):
    lines = ["BEGIN:VCALENDAR", *head]
    for event in events:
        lines += ["BEGIN:VEVENT", *event, "END:VEVENT"]
    return "\r\n".join(lines + ["END:VCALENDAR", ""])


class Caldav:
    """calendars is {path: {name, color, writes, files: {path: iCalendar text}}}. down answers nothing at all."""

    def __init__(self, user="alex@example.com", password="caldav-key-123", home="https://p01-caldav.example.com", mine=("alex@example.com",)):
        self.user, self.password, self.home, self.mine = user, password, home, mine
        self.calendars, self.asked, self.down, self.status, self.tags = {}, [], False, None, {}

    def add(self, name, *events, color="", writes=True, holds="VEVENT", head=()):
        path = f"/8/calendars/{name.lower()}/"
        self.calendars[path] = {"name": name, "color": color, "writes": writes, "holds": holds,
                                "files": {f"{path}{at}.ics": ics(event, head=head) if isinstance(event, list) else event for at, event in enumerate(events)}}
        return path

    def __call__(self, request):
        self.asked.append((request.method, str(request.url), request.headers.get("authorization", "")))
        if self.down:
            raise httpx.ConnectError("no route")
        if self.status:
            return httpx.Response(self.status)
        if request.headers.get("authorization") != "Basic " + base64.b64encode(f"{self.user}:{self.password}".encode()).decode():
            return httpx.Response(401)
        path = request.url.path
        if path == "/.well-known/caldav":
            return httpx.Response(301, headers={"location": "/"})
        body = request.content.decode()
        if request.method == "PROPFIND" and path == "/":
            return self.many(ONE.format("/", "<d:current-user-principal><d:href>/8/principal/</d:href></d:current-user-principal>", MISSING))
        if request.method == "PROPFIND" and path == "/8/principal/":
            mine = "".join(f"<d:href>mailto:{each}</d:href>" for each in self.mine)
            return self.many(ONE.format(path, f"<c:calendar-home-set><d:href>{self.home}/8/calendars/</d:href></c:calendar-home-set><c:calendar-user-address-set>{mine}</c:calendar-user-address-set>", ""))
        if request.method == "PROPFIND" and path == "/8/calendars/":
            return self.many(ONE.format(path, "<d:resourcetype><d:collection/></d:resourcetype>", MISSING), *(self.listed(at, each) for at, each in self.calendars.items()))
        if request.method == "REPORT" and path in self.calendars:
            asked = ElementTree.fromstring(body)
            assert asked.tag == f"{CAL}calendar-query" and re.fullmatch(r"\d{8}T\d{6}Z", next(asked.iter(f"{CAL}time-range")).get("start"))
            return self.many(*(ONE.format(at, f'<d:getetag>"1"</d:getetag><c:calendar-data>{escape(text)}</c:calendar-data>', "") for at, text in self.calendars[path]["files"].items()))
        folder = f"{path.rpartition('/')[0]}/"
        if folder in self.calendars and path.endswith(".ics"):
            return self.file(request, self.calendars[folder]["files"], path)
        return httpx.Response(404)

    def file(self, request, files, path):
        tag = f'"{self.tags.get(path, 1)}"'
        if request.method == "PUT" and request.headers.get("if-none-match") == "*" and path not in files:
            files[path] = request.content.decode()
            return httpx.Response(201)
        if path not in files:
            return httpx.Response(404)
        if request.method == "GET":
            return httpx.Response(200, text=files[path], headers={"etag": tag})
        if request.headers.get("if-match", tag) != tag:
            return httpx.Response(412)
        if request.method == "DELETE":
            del files[path]
        else:
            files[path], self.tags[path] = request.content.decode(), self.tags.get(path, 1) + 1
        return httpx.Response(204)

    def listed(self, path, each):
        color = f"<a:calendar-color>{each['color']}</a:calendar-color>" if each["color"] else ""
        may = "<d:privilege><d:read/></d:privilege>" + ("<d:privilege><d:write/></d:privilege>" if each["writes"] else "")
        return ONE.format(path, f"<d:displayname>{escape(each['name'])}</d:displayname><d:resourcetype><d:collection/><c:calendar/></d:resourcetype>"
                                f'<c:supported-calendar-component-set><c:comp name="{each["holds"]}"/></c:supported-calendar-component-set>{color}'
                                f"<d:current-user-privilege-set>{may}</d:current-user-privilege-set>", MISSING)

    def many(self, *answers):
        return httpx.Response(207, text=HEAD.format("".join(answers)))


class Services:
    """Every host the hub may call in a test. One nobody made does not answer."""

    def __init__(self, **hosts):
        self.hosts = hosts

    def __call__(self, request):
        host = urlsplit(str(request.url)).hostname
        found = next((answer for name, answer in self.hosts.items() if host == name or host.endswith(f"-{name}")), None)
        if found is None:
            raise httpx.ConnectError("no such host")
        return found(request)
