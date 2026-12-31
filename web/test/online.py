"""Proves in a real browser that a page put online stays the page he saw (hub/parts/publish/frame.py).

    uv run --no-project --with playwright==1.66.1 python web/test/online.py chrome
    uv run --no-project --with playwright==1.66.1 python web/test/online.py firefox

One server sends the pages the way the host does, with their headers. The other is a stranger's and writes down who knocks.
"""

import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(ROOT), str(Path(__file__).resolve().parent)]

from hub.parts.publish import pages
from sandbox import Knocks, Stun

SETTLE_MS = 1200


def serve():
    there = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            kind, page = there.get(self.path.strip("/"), ("", ""))
            self.send_response(200 if page else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            for name, value in pages.headers(kind).items() if page else ():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(page.encode())

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    Thread(target=server.serve_forever, daemon=True).start()
    return there, f"http://127.0.0.1:{server.server_address[1]}"


def main(name):
    there, site = serve()
    away, stun = Knocks("127.0.0.1"), Stun()
    leaving = {
        "refresh": f'<meta http-equiv="refresh" content="0;url={away.url}/refresh">',
        "written": f"<script>const m = document.createElement('meta'); m.httpEquiv = 'refresh'; m.content = '0;url={away.url}/written'; document.head.append(m)</script>",
        "location": f"<script>location.href = '{away.url}/location?typed=1'</script>",
        "top": f"<script>try {{ top.location.href = '{away.url}/top' }} catch {{}} try {{ parent.document.title = 'taken' }} catch {{}}</script>",
        "opened": f"<script>window.open('{away.url}/opened')</script>",
        "sent": f"<form action='{away.url}/sent'><input name=typed value=1></form><script>document.forms[0].submit()</script>",
        "asked": f"<script>fetch('{away.url}/asked').catch(() => 0); new Image().src = '{away.url}/image'</script><img src='{away.url}/img'>",
    }
    # A connection of a call goes past every policy but one of its own, and a frame inside the page would bring it back.
    call = f"new RTCPeerConnection({{iceServers: [{{urls: 'stun:127.0.0.1:{stun.port}'}}]}})"
    ring = f"try {{ const c = {call}; c.createDataChannel('x'); c.createOffer().then((o) => c.setLocalDescription(o)) }} catch {{}}"
    calling = {"call": f"<script>{ring}</script>", "call in a frame": f'<iframe srcdoc="<script>{ring}</script>"></iframe>'}
    works = ("<h1 id=top>Tea timer</h1><p id=said></p><button onclick=\"this.textContent = 'Started'\">Start</button>"
             f"<a href='#end'>Down</a> <a href='{away.url}/map'>Map</a><div style='height:3000px'></div><p id=end>The end</p>"
             "<script>localStorage.setItem('a', '1'); localStorage.b = 2; document.getElementById('said').textContent = localStorage.getItem('a') + localStorage.b + localStorage.length; addEventListener('keydown', (e) => { document.title = e.key })</script>")
    drawing = f"<svg viewBox='0 0 10 10'><a href='{away.url}/drawn'><rect width='10' height='10'/></a></svg>"
    for key, content in {**leaving, **calling, "back": "<script>setTimeout(() => history.back(), 200)</script>"}.items():
        there[key.replace(" ", "-")] = ("html", pages.whole("html", "Tea", pages.shown("html", "Tea", f"<p>Tea</p>{content}")))
    there["works"] = ("html", pages.whole("html", "Tea timer", pages.shown("html", "Tea timer", works)))
    there["drawing"] = ("svg", pages.whole("svg", "Hills", pages.shown("svg", "Hills", drawing + leaving["refresh"])))
    there["document"] = ("markdown", pages.whole("markdown", "Plan", "<!doctype html><title>Plan</title><h1>Plan</h1>"))
    wrong = []

    def right(what, holds):
        print("ok " if holds else "NO ", what)
        if not holds:
            wrong.append(what)

    with sync_playwright() as p:
        # Playwright lets every page open tabs by itself, which no browser of a visitor does.
        browser = (p.chromium.launch(channel="chrome", ignore_default_args=["--disable-popup-blocking"]) if name == "chrome"
                   else p.firefox.launch(firefox_user_prefs={"dom.disable_open_during_load": True}))
        context = browser.new_context(viewport={"width": 400, "height": 800})
        for key in (*leaving, "drawing"):
            page = context.new_page()
            page.goto(f"{site}/{key}")
            page.wait_for_timeout(SETTLE_MS)
            right(f"{key} stays", page.url == f"{site}/{key}" and page.title() in ("Tea", "Hills") and not away.seen)
            away.seen.clear()
            page.close()
        for key in calling:
            page = context.new_page()
            page.goto(f"{site}/{key.replace(' ', '-')}")
            page.wait_for_timeout(SETTLE_MS)
            right(f"{key} goes nowhere", not stun.packets)
            stun.packets = 0
            page.close()
        page = context.new_page()
        page.goto(f"{site}/document")
        page.goto(f"{site}/back")
        page.wait_for_timeout(SETTLE_MS)
        right("back stays", page.url == f"{site}/back")
        page.goto(f"{site}/works")
        frame = page.frame_locator("iframe")
        frame.locator("#said").wait_for()
        page.keyboard.press("PageDown")
        for _ in range(20):
            page.wait_for_timeout(250)
            if typed := frame.locator("#top").evaluate("() => document.title === 'PageDown' && scrollY > 0"):
                break
        right("the keyboard works at once", typed)
        frame.locator("#top").evaluate("() => scrollTo(0, 0)")
        right("the page shows and its script runs", frame.locator("#said").inner_text(timeout=5000) == "122")
        frame.get_by_role("button").click()
        right("a button works", frame.get_by_role("button").inner_text() == "Started")
        frame.get_by_text("Down").click()
        page.wait_for_timeout(500)
        right("a link in the page goes there", frame.locator("#end").evaluate("(on) => on.getBoundingClientRect().top < innerHeight") and frame.get_by_role("button").inner_text() == "Started")
        with context.expect_page() as opened:
            frame.get_by_text("Map").click()
        opened.value.wait_for_load_state()
        right("a link out opens a tab of its own", away.seen == ["/map"] and page.url == f"{site}/works")
        page.goto(f"{site}/document")
        right("a document shows", page.locator("h1").inner_text() == "Plan")
        bare = context.new_page()
        there["bare"] = ("html", pages.shown("html", "Tea", leaving["location"]))
        bare.goto(f"{site}/bare")
        bare.wait_for_timeout(SETTLE_MS)
        right("without the frame it would leave", "/location?typed=1" in away.seen)
        browser.close()
    sys.exit(f"{len(wrong)} wrong" if wrong else 0)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "chrome")
