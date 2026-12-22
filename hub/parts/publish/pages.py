"""An artifact as the one file that goes online, and the headers it goes with.

The file stands by itself: no script of the hub, no address of it, nothing it would have to load. The policy is the one
its page has in the web app (web/src/lib/sandbox.ts), so what works there works here and nothing else does: it cannot
load, send or ask for anything. A web page and a drawing stand in a frame, so they cannot go anywhere either (frame.py).
"""

from html.parser import HTMLParser

from ..artifacts.page import SCRIPTED, STILL, STYLES, body, head
from ..artifacts.tame import drawing, page as tamed
from . import frame

KINDS = ("html", "markdown", "svg", "chart")


def headers(kind):
    """What the host sends with the file. The policy is in the file too, for the day it stands somewhere that sends none."""
    return {
        "Content-Security-Policy": (SCRIPTED if kind == "html" else STILL) + "; frame-ancestors 'none'",
        "X-Robots-Tag": "noindex, nofollow",
        "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    }


def shown(kind, title, content):
    """The page people see, or an empty text when there is nothing to show."""
    inside = body(kind, title, content)
    if not inside.strip():
        return ""
    inside = tamed(inside, frame.LINKS) if kind == "html" else drawing(inside) if kind == "svg" else inside
    return f"{head(kind, title)}<style>{STYLES[kind]}</style>\n{inside}"


def whole(kind, title, page):
    """The file that goes online, from the page of shown()."""
    return frame.around(head(kind, title), title, page, kind == "html") if kind in ("html", "svg") else page


class _Words(HTMLParser):
    BLOCKS = {"p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "br", "section", "article", "header", "footer", "main", "table", "ul", "ol", "pre", "blockquote",
              "title", "text", "label", "button", "option", "td", "th", "dt", "dd"}
    QUIET = {"script", "style"}
    TOLD = ("alt", "title", "placeholder", "aria-label", "value")

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.quiet = [], 0

    def handle_starttag(self, tag, attrs):
        self.quiet += tag in self.QUIET
        if tag in self.BLOCKS:
            self.parts.append("\n")
        self.parts += [f" {value} " for name, value in attrs if name in self.TOLD and value and tag != "meta" and (name != "value" or tag in ("input", "button"))]

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.quiet -= tag in self.QUIET

    def handle_endtag(self, tag):
        self.quiet = max(0, self.quiet - (tag in self.QUIET))
        if tag in self.BLOCKS:
            self.parts.append("\n")

    def parse_comment(self, i, report=1):
        """A browser takes these two for whole comments, the parser reads on to the next end of one."""
        whole = next((each for each in ("<!-->", "<!--->") if self.rawdata.startswith(each, i)), "")
        return i + len(whole) if whole else super().parse_comment(i, report)

    def parse_html_declaration(self, i):
        """A browser ends `<![` at the next sign that closes a tag. In a drawing it reads CDATA as text, so all of that counts."""
        if not self.rawdata.startswith("<![", i):
            return super().parse_html_declaration(i)
        return i + 9 if self.rawdata.startswith("<![CDATA[", i) else self.rawdata.find(">", i) + 1 or -1

    def handle_data(self, data):
        if not self.quiet:
            self.parts.append(data)


def words(page):
    """The text people read on the page before any script of it ran."""
    found = _Words()
    found.feed(page)
    found.close()
    lines = (" ".join(line.split()) for line in "".join(found.parts).splitlines())
    return "\n".join(line for line in lines if line)
