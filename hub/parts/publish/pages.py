"""An artifact as the one file that goes online, and the headers it goes with.

The file stands by itself: no script of the hub, no address of it, nothing it would have to load. The policy is the one
its page has in the web app (web/src/lib/sandbox.ts), so what works there works here and nothing else does: it cannot
load, send or ask for anything. A web page and a drawing stand in a frame, so they cannot go anywhere either (frame.py).
"""

import re
from html import escape
from html.parser import HTMLParser

from . import chart, frame

KINDS = ("html", "markdown", "svg", "chart")
STILL = "default-src 'none'; img-src data: blob:; style-src 'unsafe-inline'; font-src data:; form-action 'none'; base-uri 'none'"
SCRIPTED = STILL + "; script-src 'unsafe-inline'; media-src data: blob:; connect-src 'none'; frame-src 'none'; worker-src 'none'"
DARK = {"bg": "#131416", "raised": "#191a1d", "sunken": "#191a1d", "ink": "#ececee", "muted": "#b4b8be", "faint": "#868b92", "line": "#2a2c30", "accent": "#ececee",
        "ok": "#6fc49a", "warn": "#e8975f", "fail": "#ec6a6a",
        "art-1": "#338ced", "art-2": "#d28e05", "art-3": "#9887ef", "art-4": "#e0609a", "art-5": "#8a9a2e", "art-6": "#4fb3c8", "art-7": "#c0552b", "art-8": "#00a888"}
LIGHT = {"bg": "#fafafa", "raised": "#f2f2f4", "sunken": "#f2f2f4", "ink": "#18191b", "muted": "#4d5157", "faint": "#6b7077", "line": "#dedfe3", "accent": "#18191b",
         "ok": "#1f7a52", "warn": "#96511a", "fail": "#b91c1c",
         "art-1": "#2a78cc", "art-2": "#b07503", "art-3": "#7e6cd8", "art-4": "#c84a83", "art-5": "#74821f", "art-6": "#2f8fa5", "art-7": "#a8451e", "art-8": "#008a6f"}
BASE = ("html,body{margin:0;background:var(--bg);color:var(--ink);font-family:var(--font-sans)}"
        ":root{--font-sans:\"Source Sans 3\",system-ui,sans-serif;--font-mono:ui-monospace,monospace;color-scheme:light dark}")
STYLES = {
    "html": "",
    "svg": "html,body{height:100%}body{display:flex}a[data-href]{text-decoration:underline}svg{display:block;margin:auto;max-width:100%;max-height:100%}",
    "markdown": ("main{max-width:720px;margin:0 auto;padding:32px 20px 72px;font-size:16px;line-height:1.6;overflow-wrap:break-word}main>:first-child{margin-top:0}"
                 "h1,h2,h3,h4{line-height:1.25;margin:1.6em 0 .5em}h1{font-size:1.75em}h2{font-size:1.35em}h3{font-size:1.12em}a{color:inherit}"
                 "blockquote{margin:1em 0;padding-left:16px;border-left:3px solid var(--line);color:var(--muted)}hr{border:0;border-top:1px solid var(--line);margin:2em 0}"
                 "code{font-family:var(--font-mono);font-size:.9em;background:var(--raised);padding:.15em .35em;border-radius:6px}"
                 "pre{overflow-x:auto;background:var(--raised);padding:14px 16px;border-radius:14px}pre code{padding:0;background:none}img{max-width:100%}"
                 ".wide{overflow-x:auto}table{border-collapse:collapse}th,td{padding:8px 14px 8px 0;text-align:left;border-bottom:1px solid var(--line)}"),
    "chart": ("main{max-width:1060px;margin:0 auto;padding:32px 20px 48px}h1{font-size:22px;font-weight:600;margin:0 0 20px}svg{display:block;width:100%;height:auto}"
              "text{fill:var(--muted);font-size:12px;font-family:var(--font-sans)}.grid{stroke:var(--line)}.base{stroke:var(--faint)}"
              ".key{display:flex;flex-wrap:wrap;gap:6px 18px;margin-bottom:14px;font-size:14px}i{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:8px}"
              ".pie{display:flex;flex-wrap:wrap;gap:28px;align-items:center}.pie svg{flex:0 1 300px}.pie .total{fill:var(--ink);font-size:22px}.pie ul{flex:1 1 260px;margin:0;padding:0;list-style:none}"
              ".pie li{display:flex;align-items:center;padding:8px 0;border-bottom:1px solid var(--line)}.pie li span{flex:1;min-width:0}.pie b{font-weight:500}.pie em{width:64px;text-align:right;font-style:normal;color:var(--muted)}"),
}


def _colours(values):
    return ":root{" + "".join(f"--{name}:{value};" for name, value in values.items()) + "}"


def headers(kind):
    """What the host sends with the file. The policy is in the file too, for the day it stands somewhere that sends none."""
    return {
        "Content-Security-Policy": (SCRIPTED if kind == "html" else STILL) + "; frame-ancestors 'none'",
        "X-Robots-Tag": "noindex, nofollow",
        "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    }


def _anchor(text, taken):
    """The name of a heading that a link in the document goes to, as the web app names it."""
    name = re.sub(r"[^\w\- ]", "", text.strip().lower()).replace(" ", "-")
    seen = taken[name] = taken.get(name, -1) + 1
    return f"{name}-{seen}" if seen else name


def _document(content):
    from markdown_it import MarkdownIt

    made = MarkdownIt("commonmark", {"html": False}).enable(["table", "strikethrough"])
    tokens, taken = made.parse(content), {}
    for token, inside in zip(tokens, tokens[1:]):
        if token.type == "heading_open":
            token.attrSet("id", _anchor("".join(each.content for each in inside.children or ()), taken))
    return made.renderer.render(tokens, made.options, {}).replace("<table>", '<div class="wide"><table>').replace("</table>", "</table></div>")


def body(kind, title, content):
    if kind == "markdown":
        return f"<main>{_document(content)}</main>"
    if kind == "chart":
        drawn = chart.drawn(content)
        return f"<main><h1>{escape(title)}</h1>{drawn}</main>" if drawn else ""
    return content


def _head(kind, title):
    return ('<!doctype html><meta charset="utf-8">'
            f'<meta http-equiv="Content-Security-Policy" content="{SCRIPTED if kind == "html" else STILL}">'
            '<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow"><meta name="referrer" content="no-referrer">'
            f"<title>{escape(title)}</title><style>{_colours(DARK)}@media (prefers-color-scheme:light){{{_colours(LIGHT)}}}{BASE}</style>")


def shown(kind, title, content):
    """The page people see, or an empty text when there is nothing to show."""
    inside = body(kind, title, content)
    if not inside.strip():
        return ""
    inside = frame.page(inside) if kind == "html" else frame.drawing(inside) if kind == "svg" else inside
    return f"{_head(kind, title)}<style>{STYLES[kind]}</style>\n{inside}"


def whole(kind, title, page):
    """The file that goes online, from the page of shown()."""
    return frame.around(_head(kind, title), title, page, kind == "html") if kind in ("html", "svg") else page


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
