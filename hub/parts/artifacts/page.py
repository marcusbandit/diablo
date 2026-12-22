"""An artifact as one page that stands by itself: what the desktop draws in his central card (shown), and the look, the policy
and the body that a page online is made of too (hub/parts/publish/pages.py).

Nothing in it loads, sends or asks for anything, as in the web app (web/src/lib/sandbox.ts). The policy stands in front of
everything the artifact brings, so a page can only make it stricter.
"""

import csv
import io
import re
from html import escape

from ... import visuals
from . import artifacts, chart, media, tame

csv.field_size_limit(max(csv.field_size_limit(), artifacts.LIMIT))  # a forgotten quote makes one cell of all that follows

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
    "table": ("main{padding:0 4px 24px;font-size:15px;line-height:1.45}table{border-collapse:separate;border-spacing:0}th,td{padding:8px 16px;text-align:left;vertical-align:top;overflow-wrap:anywhere}"
              "th{position:sticky;top:0;background:var(--raised);white-space:nowrap}.number{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}"),
    "code": "pre{margin:0;padding:4px 4px 24px;font:14px/1.55 var(--font-mono);white-space:pre-wrap;overflow-wrap:anywhere;tab-size:4}",
}
STYLES["image"] = STYLES["video"] = "html,body{height:100%}body{display:flex}img,video{display:block;margin:auto;max-width:100%;max-height:100%}"
FITS = {"chart": "main{padding:12px 20px}main>svg{max-height:calc(100vh - 110px)}"}  # the card has one height, so a chart keeps its bottom labels in it
NUMBER = re.compile(r"[-+]?[\d.,\s]*\d\s?%?")


def _colours(values):
    return ":root{" + "".join(f"--{name}:{value};" for name, value in values.items()) + "}"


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


def _rows(content):
    """The rows of a CSV as the web app reads them (web/src/views/artifacts/content.ts csvRows): tabs or semicolons when the header has no comma."""
    text = content.removeprefix("\ufeff").replace("\r", "")
    header = text.split("\n", 1)[0]
    between = next((mark for mark in ",\t;" if mark in header), ",")
    return [row for row in csv.reader(io.StringIO(text), delimiter=between) if any(cell.strip() for cell in row)]


def _table(content):
    rows = _rows(content)
    if not rows:
        return ""
    numbers = {}
    for row in rows[1:]:
        for i, cell in enumerate(row):
            if cell.strip():
                numbers[i] = numbers.get(i, True) and bool(NUMBER.fullmatch(cell.strip()))

    def line(row, tag):
        return "<tr>" + "".join(f"<{tag}{' class=number' if numbers.get(i) else ''}>{escape(cell)}</{tag}>" for i, cell in enumerate(row)) + "</tr>"

    return f"<main><table><thead>{line(rows[0], 'th')}</thead><tbody>{''.join(line(row, 'td') for row in rows[1:])}</tbody></table></main>"


def _seen(kind, title, content):
    file = media.address(str(media.spec(content).get("media") or ""))
    if not file:
        return ""
    return f'<img src="{file}" alt="{escape(title)}">' if kind == "image" else f'<video src="{file}" controls></video>'


def head(kind, title, desk=False):
    policy = SCRIPTED if kind == "html" else f"{STILL}; media-src data:" if kind == "video" else STILL
    look = f"{_colours({**DARK, **visuals.THEME})}{BASE}:root{{color-scheme:dark}}" if desk else f"{_colours(DARK)}@media (prefers-color-scheme:light){{{_colours(LIGHT)}}}{BASE}"
    return ('<!doctype html><meta charset="utf-8">'
            f'<meta http-equiv="Content-Security-Policy" content="{policy}">'
            '<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow"><meta name="referrer" content="no-referrer">'
            f"<title>{escape(title)}</title><style>{look}</style>")


def shown(kind, title, content):
    """The whole page of an artifact for the central card on the desktop, or an empty text when there is nothing in it to show."""
    if kind == "table":
        inside = _table(content)
    elif kind == "code":
        inside = f"<pre>{escape(content)}</pre>" if content.strip() else ""
    elif kind in media.KINDS:
        inside = _seen(kind, title, content)
    else:
        inside = body(kind, title, content)
    if not inside.strip():
        return ""
    inside = tame.page(inside) if kind == "html" else tame.drawing(inside) if kind == "svg" else inside
    return f"{head(kind, title, desk=True)}<style>{STYLES[kind]}{FITS.get(kind, '')}</style>\n{inside}"
