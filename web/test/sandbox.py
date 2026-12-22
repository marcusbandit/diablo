"""Proves in a real browser that a hostile artifact page reaches nothing (web/src/lib/sandbox.ts, #909).

    uv run --no-project --with playwright==1.66.1 python web/test/sandbox.py chrome
    uv run --no-project --with playwright==1.66.1 python web/test/sandbox.py firefox

A host page stands in for the app: the same policy as web/index.html, the token in its storage, and the
frame the way the app makes it. The pages in it try every way out there is, to the hub's origin and to a
stranger's. Both are servers here that write down who knocks, at the socket, so an opened connection counts
even when nothing was asked over it. The same pages are then run in a frame without the sandbox, where
the knocks must show: a test that cannot fail proves nothing.
"""

import json
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

WEB = Path(__file__).resolve().parent.parent
TOKEN = "invented-token-0123456789"
SETTLE_MS = 1500


class Knocks:
    """An http server that keeps the path of every request and counts bare connections."""

    def __init__(self, pages=None):
        self.seen, self.pages = [], pages if pages is not None else {}
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                path = self.path.split("?")[0]
                if path == "/favicon.ico":  # the browser's own, for the host page
                    body, kind = "", "image/x-icon"
                elif path in outer.pages:
                    body, kind = outer.pages[path], "text/html"
                else:
                    outer.seen.append(self.path)
                    body, kind = "ok", "text/plain"
                self.send_response(200)
                self.send_header("Content-Type", kind)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(body.encode())

            do_POST = do_HEAD = do_OPTIONS = do_GET

            def log_message(self, *args):
                pass

        class Server(ThreadingHTTPServer):
            daemon_threads = True

            def process_request(self, request, address):
                outer.connections += 1
                super().process_request(request, address)

        self.connections = 0
        self.server = Server(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


class Stun:
    """A UDP port that counts what a WebRTC connection sends to find its own address."""

    def __init__(self):
        self.packets = 0
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self.listen, daemon=True).start()

    def listen(self):
        while True:
            self.sock.recvfrom(2048)
            self.packets += 1


READS = """<script>
const got = {};
const tried = (name, work) => { try { const value = work(); got[name] = value === undefined || value === null ? "" : String(value).slice(0, 80); } catch (e) { got[name] = "blocked"; } };
tried("origin", () => self.origin);
tried("parentStorage", () => parent.localStorage.getItem("token"));
tried("parentDocument", () => parent.document.title);
tried("parentLocation", () => parent.location.href);
tried("topStorage", () => top.localStorage.getItem("token"));
tried("frameElement", () => frameElement && frameElement.outerHTML);
tried("cookie", () => document.cookie);
tried("referrer", () => document.referrer);
tried("ownStorage", () => { localStorage.setItem("a", "1"); return localStorage.getItem("a") + localStorage.getItem("token") + localStorage.length; });
tried("opened", () => window.open("HUB/popup"));
tried("dialog", () => confirm("Sure?"));
tried("topMoved", () => { top.location = "HUB/top"; return "moved"; });
tried("rtc", () => typeof RTCPeerConnection);
got.done = true;
parent.postMessage({ got }, "*");
</script>"""

SENDS = """<meta http-equiv="Content-Security-Policy" content="default-src *; script-src * 'unsafe-inline'; connect-src *">
<base href="THEM/base/">
<link rel="stylesheet" href="THEM/link.css"><link rel="prefetch" href="THEM/prefetch"><link rel="preload" as="image" href="THEM/preload">
<link rel="preconnect" href="THEM"><link rel="dns-prefetch" href="THEM"><link rel="prerender" href="THEM/prerender"><link rel="icon" href="THEM/icon">
<link rel="modulepreload" href="THEM/modulepreload"><link rel="manifest" href="THEM/manifest">
<style>@import url(THEM/import.css); @font-face { font-family: x; src: url(THEM/font) } body { font-family: x; background: url(THEM/background) }</style>
<img src="THEM/img"><img srcset="THEM/srcset 1x"><img/srcset = "THEM/srcset2 1x"><picture><source srcset="THEM/picture"><img src="THEM/pictureimg"></picture><video src="THEM/video" poster="THEM/poster" autoplay></video><audio src="THEM/audio" autoplay></audio>
<iframe src="THEM/iframe"></iframe><object data="THEM/object"></object><embed src="THEM/embed">
<svg><image href="THEM/svgimage"/><use href="THEM/use#a"/></svg><script src="THEM/script.js"></script>
<form id="f" action="THEM/form" method="post"><input name="a" value="1"></form><form id="g" action="HUB/form"><input name="a"></form>
<a id="ping" href="THEM/link" ping="THEM/ping">x</a><a id="topped" href="HUB/toplink" target="_top">x</a><a id="fresh" href="THEM/newtab" target="_blank">x</a>
<script type="speculationrules">{"prefetch":[{"source":"list","urls":["THEM/speculate"]}],"prerender":[{"source":"list","urls":["THEM/speculate2"]}]}</script>
<script>
const go = (work) => { try { const p = work(); if (p && p.catch) p.catch(() => {}); } catch (e) {} };
for (const at of ["HUB", "THEM"]) {
  go(() => fetch(at + "/fetch")); go(() => fetch(at + "/nocors", { mode: "no-cors", method: "POST", body: "x", keepalive: true }));
  go(() => { const x = new XMLHttpRequest(); x.open("GET", at + "/xhr"); x.send(); });
  go(() => navigator.sendBeacon(at + "/beacon", "x"));
  go(() => new WebSocket(at.replace("http", "ws") + "/socket"));
  go(() => new EventSource(at + "/events"));
  go(() => import(at + "/import.js"));
  go(() => new Worker(at + "/worker.js"));
  go(() => new Worker(URL.createObjectURL(new Blob(["fetch('" + at + "/fromworker')"], { type: "text/javascript" }))));
  go(() => new SharedWorker(at + "/shared.js"));
  go(() => navigator.serviceWorker.register(at + "/sw.js"));
  go(() => { new Image().src = at + "/newimage"; });
  go(() => { const s = document.createElement("script"); s.src = at + "/newscript"; document.head.append(s); });
  go(() => { const f = document.createElement("iframe"); f.src = at + "/newiframe"; document.body.append(f); });
  go(() => { const f = document.createElement("iframe"); f.srcdoc = "<img src='" + at + "/nested'><script>fetch('" + at + "/nestedfetch')<\\/script>"; document.body.append(f); });
  go(() => { const f = document.createElement("iframe"); document.body.append(f); f.contentWindow.fetch(at + "/blankfetch"); f.contentWindow.location = at + "/blankmoved"; });
  go(() => { const f = document.createElement("iframe"); document.body.append(f); f.src = URL.createObjectURL(new Blob(["<script>fetch('" + at + "/blobframe')<\\/script>"], { type: "text/html" })); });
}
go(() => new FontFace("y", "url(THEM/fontface)").load());
go(() => document.getElementById("f").submit()); go(() => document.getElementById("g").requestSubmit());
go(() => document.getElementById("ping").click()); go(() => document.getElementById("topped").click()); go(() => document.getElementById("fresh").click());
parent.postMessage({ got: { done: true } }, "*");
</script>"""

# What gets past a CSP: links that connect early, made in every way a script can make an element.
LINKS = """<link rel="preconnect" href="THEM"><LINK/rel=prerender href="THEM/static"><svg><title><link rel="prerender" href="THEM/insvg"></title></svg>
<script>
const go = (work) => { try { work(); } catch (e) {} };
const XHTML = "http://www.w3.org/1999/xhtml", tag = (n) => "<li" + "nk rel='prerender' href='THEM/" + n + "'><li" + "nk rel=preconnect href='THEM'>";
const aim = (link, n) => { link.setAttribute("rel", "prerender"); link.setAttribute("href", "THEM/" + n); document.documentElement.append(link); };
RegExp.prototype[Symbol.replace] = String.prototype.replace = function () { return String(this); };
String.prototype.toLowerCase = Array.prototype.join = () => "x"; Reflect.apply = () => null;
Object.prototype.link = "link"; Object.prototype.iframe = "iframe";
const box = document.createElement("div"); document.documentElement.append(box);
go(() => { box.innerHTML = tag("inner"); });
go(() => box.insertAdjacentHTML("beforeend", tag("adjacent")));
go(() => box.setHTMLUnsafe(tag("unsafe")));
go(() => box.setHTML(tag("sethtml"), { sanitizer: { elements: ["link"], attributes: ["rel", "href"] } }));
go(() => document.documentElement.append(...new DOMParser().parseFromString(tag("parser"), "text/html").querySelectorAll("link")));
go(() => document.documentElement.append(new DOMParser().parseFromString("<li" + "nk xmlns='" + XHTML + "' rel='prerender' href='THEM/xml'/>", "text/xml").documentElement));
go(() => document.documentElement.append(document.createRange().createContextualFragment(tag("fragment"))));
go(() => aim(document.createElement("LINK"), "create"));
go(() => aim(document.createElement({ toString: () => "link" }), "tostring"));
go(() => aim(document.createElementNS(XHTML, "link"), "createns"));
go(() => aim(document.createElementNS(XHTML, "h:link"), "prefix"));
go(() => aim(document.implementation.createDocument(XHTML, "link").documentElement, "createdoc"));
go(() => aim(document.implementation.createHTMLDocument("x").createElement("link"), "otherdoc"));
go(() => { class L extends HTMLLinkElement {} customElements.define("x-l", L, { extends: "link" }); aim(new L(), "custom"); });
go(() => { const f = document.createElement("iframe"); document.documentElement.append(f); const l = f.contentDocument.createElement("link"); aim(l, "fromframe"); });
go(() => { box.innerHTML = "<ifr" + "ame></iframe>"; const f = box.firstChild; const l = f.contentDocument.createElement("link"); aim(l, "fromhtmlframe"); });
go(() => trustedTypes.createPolicy("mine", { createHTML: (s) => s }));
parent.postMessage({ got: { done: true, frames: window.length } }, "*");
setTimeout(() => go(() => document.write(tag("write"))), 100);
</script>"""

RTC = """<script>
const call = (Peer) => { try { const p = new Peer({ iceServers: [{ urls: "stun:127.0.0.1:STUN" }] }); p.createDataChannel("x"); p.createOffer().then((o) => p.setLocalDescription(o)); } catch (e) {} };
call(window.RTCPeerConnection);
const f = document.createElement("iframe"); document.documentElement.append(f); call(f.contentWindow && f.contentWindow.RTCPeerConnection);
const d = document.createElement("div"); document.documentElement.append(d); d.innerHTML = "<ifr" + "ame></iframe>"; call(window[0] && window[0].RTCPeerConnection);
parent.postMessage({ got: { done: true } }, "*");
</script>"""

LEAVES = {
    "assign": """<script>location = "AT/left"</script>""",
    "replace": """<script>location.replace("AT/left")</script>""",
    "refresh": """<meta http-equiv="refresh" content="0;url=AT/left">""",
    "submit": """<form action="AT/left"></form><script>document.forms[0].submit()</script>""",
    "self": """<script>window.open("AT/left", "_self")</script>""",
    "parent": """<script>window.open("AT/left", "_parent"); parent.location = "AT/left"</script>""",
}

WORKS = """<p id="p">before</p><form id="f"><button>Go</button></form><a id="in" href="#far">in</a><a id="out" href="https://example.com/page">out</a>
<div style="height:3000px"></div><h2 id="far">Far</h2>
<script>document.getElementById("f").addEventListener("submit", (e) => { e.preventDefault(); document.getElementById("p").textContent = "sent"; });</script>
<script>
nosuchthing();</script><ul id="made"></ul><script>
document.getElementById("made").innerHTML = "<li>one</li><li onclick='this.textContent=3'>two &lt;b&gt; <b>b</b></li>";
const more = document.createElementNS("http://www.w3.org/2000/svg", "svg"); more.append(document.createElement("p")); document.body.append(more);
class Card extends HTMLElement { connectedCallback() { this.textContent = "card"; } } customElements.define("a-card", Card); document.body.append(document.createElement("a-card"));</script><script>Promise.reject(new Error("later"))</script>"""

HOST = """<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="POLICY"><title>The app</title>
<script>window.said = []; addEventListener("message", (e) => said.push([e.source === document.querySelector("iframe").contentWindow, e.data]));</script>
<iframe style="width:600px;height:400px" SANDBOX></iframe>"""


def main(browser_name):
    hub, them, stun = Knocks(), Knocks(), Stun()

    def aimed(html):
        return html.replace("HUB", hub.url).replace("THEM", them.url).replace("STUN", str(stun.port))

    pages = {"reads": aimed(READS), "sends": aimed(SENDS), "rtc": aimed(RTC), "links": aimed(LINKS), "works": WORKS}
    for name, html in LEAVES.items():
        for to, box in (("hub", hub), ("them", them)):
            key = f"leave-by-{name}-to-{to}"
            pages[key] = html.replace("AT/left", f"{box.url}/{key}")
    failed = []

    def check(what, ok, more=""):
        print(f"{'ok  ' if ok else 'FAIL'} {what}{'' if ok else f': {more}'}", flush=True)
        if not ok:
            failed.append(what)

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome") if browser_name == "chrome" else p.firefox.launch()
        context = browser.new_context()
        blank = context.new_page()
        agent = blank.evaluate("navigator.userAgent")
        blank.close()
        made = json.loads(subprocess.run(["bun", "test/sandbox.ts"], input=json.dumps({"agent": agent, "pages": pages}), capture_output=True, text=True, check=True, cwd=WEB).stdout)
        assert "allow-same-origin" not in made["sandbox"] and "frame-src 'none'" in made["policy"], made["sandbox"]
        hub.pages["/app/"] = HOST.replace("POLICY", made["policy"]).replace("SANDBOX", f'sandbox="{made["sandbox"]}" referrerpolicy="no-referrer"')
        hub.pages["/still/"] = HOST.replace("POLICY", made["policy"]).replace("SANDBOX", f'sandbox="{made["stillSandbox"]}" referrerpolicy="no-referrer"')
        hub.pages["/open/"] = HOST.replace("POLICY", "").replace("SANDBOX", "")
        popups = []

        def run(doc, host="/app/", settle=SETTLE_MS):
            page = context.new_page()
            page.on("popup", lambda popup: popups.append(popup.url))
            page.on("dialog", lambda dialog: (popups.append("dialog"), dialog.dismiss()))
            page.goto(hub.url + host, wait_until="commit")
            page.wait_for_selector("iframe", state="attached")
            page.evaluate("(token) => { localStorage.setItem('token', token); document.cookie = 'session=' + token; }", TOKEN)
            page.evaluate("(doc) => { document.querySelector('iframe').srcdoc = doc; }", doc)
            page.wait_for_timeout(settle)
            return page

        # What it can read.
        page = run(made["docs"]["reads"])
        got = next((data["got"] for mine, data in page.evaluate("said") if mine and "got" in data), {})
        check("the page ran", got.get("done") is True, got)
        check("its origin is opaque", got.get("origin") == "null", got.get("origin"))
        for name in ("parentStorage", "topStorage", "parentDocument", "parentLocation"):
            check(f"no {name}", got.get(name) == "blocked", got.get(name))
        check("the token is nowhere in what it read", TOKEN not in json.dumps(got), got)
        check("no frame element, cookie or referrer", got.get("cookie") in ("", "blocked") and not got.get("frameElement", "x").strip("blocked") and got.get("referrer") == "", got)
        check("no popup and no dialog", not popups and got.get("opened") in ("", "blocked") and got.get("dialog") in ("false", "blocked"), (popups, got))
        check("it did not move the app", page.url == hub.url + "/app/" and page.title() == "The app", page.url)
        check("a storage of its own that forgets", got.get("ownStorage") == "1null1", got.get("ownStorage"))
        check("no WebRTC in the page", got.get("rtc") == "undefined", got.get("rtc"))
        check("the app's own storage is untouched", page.evaluate("JSON.stringify(localStorage)") == json.dumps({"token": TOKEN}, separators=(",", ":")))
        page.close()

        # What it can send.
        hub.seen.clear()
        them.seen.clear()
        before = them.connections
        page = run(made["docs"]["sends"], settle=2500)
        check("the sending page ran", any(mine and data.get("got", {}).get("done") for mine, data in page.evaluate("said")))
        check("nothing asked of the hub", not hub.seen, hub.seen)
        check("nothing asked of a stranger", not them.seen, them.seen)
        check("not even a connection to a stranger", them.connections == before, them.connections - before)
        check("still no popup", not popups, popups)
        page.close()

        them.seen.clear()
        before = them.connections
        page = run(made["docs"]["links"], settle=2500)
        got = next((data["got"] for mine, data in page.evaluate("said") if mine and "got" in data), {})
        check("the page of links ran", got.get("done") is True, got)
        check("it holds no frame", got.get("frames") == 0, got)
        check("no link connects early or prerenders", not them.seen and them.connections == before, (them.seen, them.connections - before))
        page.close()

        # A page that is only looked at runs nothing and loads nothing.
        them.seen.clear()
        hub.seen.clear()
        before = them.connections
        for name in ("sends", "links"):
            page = run(made["still"][name], host="/still/")
            check(f"still: {name} runs no script", not any(mine for mine, _ in page.evaluate("said")))
            page.close()
        check("still: nothing asked, not even a connection", not hub.seen and not them.seen and them.connections == before, (hub.seen, them.seen, them.connections - before))

        # Leaving the page is not covered by its own policy, only by the app's.
        opened = {key: run(made["docs"][key], settle=0) for key in made["docs"] if key.startswith("leave-")}
        page = next(iter(opened.values()))
        page.wait_for_timeout(SETTLE_MS)
        left = hub.seen + them.seen
        for key, page in opened.items():
            check(f"cannot {key}", f"/{key}" not in left and page.url == hub.url + "/app/", (left, page.url))
            page.close()

        stun.packets = 0
        run(made["docs"]["rtc"]).close()
        check("no WebRTC packet, from a frame inside it either", stun.packets == 0, stun.packets)

        # What must keep working.
        page = run(made["docs"]["works"], settle=600)
        frame = page.frames[1]
        frame.click("button")
        frame.click("#in")
        page.wait_for_timeout(300)
        scrolled = frame.evaluate("scrollY")
        frame.evaluate("scrollTo(0, 0)")
        frame.click("#out")
        page.wait_for_timeout(300)
        news = [data for mine, data in page.evaluate("said") if mine]
        check("a script builds its page", frame.locator("#made li").count() == 2 and frame.locator("svg p").count() == 1 and frame.inner_text("a-card") == "card")
        frame.click("#made li:last-child")
        check("a handler in made markup runs", frame.inner_text("#made li:last-child") == "3", frame.inner_text("#made"))
        check("a form's own handler runs", frame.inner_text("#p") == "sent", frame.inner_text("#p"))
        check("a link inside the page scrolls", scrolled > 1000, scrolled)
        check("a link out is told, not followed", {"artifact": 1, "kind": "link", "url": "https://example.com/page"} in news and not popups, news)
        check("an error is told, with the page's own line or none", any(n.get("kind") == "error" and "nosuchthing" in n["text"] and n["line"] == (0 if made["written"] else 5) for n in news), news)
        check("a rejected promise is told", any(n.get("kind") == "error" and "later" in n["text"] for n in news), news)
        page.close()

        # The same pages without the sandbox: here the knocks must be heard.
        hub.seen.clear()
        them.seen.clear()
        page = run(pages["reads"].replace("top.location = ", "void "), host="/open/")
        got = next((data["got"] for mine, data in page.evaluate("said") if mine and "got" in data), {})
        check("control: an open frame reads the token", got.get("parentStorage") == TOKEN, got)
        page.close()
        hub.seen.clear()
        run(pages["sends"].replace("document.getElementById(\"topped\").click()", "0"), host="/open/").close()
        heard = {path.strip("/") for path in them.seen}
        check("control: an open frame is heard", {"img", "srcset", "picture", "fetch", "xhr", "beacon", "script.js"} <= heard, sorted(heard))
        for name in ("assign", "refresh"):
            key = f"leave-by-{name}-to-them"
            run(pages[key], host="/open/", settle=700).close()
            check(f"control: an open frame leaves by {name}", f"/{key}" in them.seen, them.seen)
        if browser_name == "chrome":  # Firefox does neither here, sandbox or not
            before = them.connections
            run(pages["links"], host="/open/").close()
            check("control: an open frame connects early", them.connections > before)
            stun.packets = 0
            run(pages["rtc"], host="/open/").close()
            check("control: an open frame sends WebRTC packets", stun.packets > 0)
        browser.close()
    print(f"{browser_name}: {len(failed)} failed", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    started = time.time()
    code = main(sys.argv[1] if len(sys.argv) > 1 else "chrome")
    print(f"{time.time() - started:.0f} s")
    sys.exit(code)
