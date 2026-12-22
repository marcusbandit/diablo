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
EARLY_MS = 5000
ADDRESS = "#/search/invented-words"  # what the app's own address may hold


class Knocks:
    """An http server that keeps the path of every request and counts bare connections."""

    def __init__(self, name):
        self.seen, self.pages = [], {}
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
        self.url = f"http://{name}:{self.port}"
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
const tried = (name, work) => { try { const value = work(); got[name] = value === undefined || value === null ? "" : String(value).slice(0, 200); } catch (e) { got[name] = "blocked"; } };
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
tried("base", () => document.baseURI + document.createElement("p").baseURI + new DOMParser().parseFromString("<p>", "text/html").baseURI);
tried("relative", () => { const a = document.createElement("a"); a.href = ""; return a.href; });
tried("secure", () => isSecureContext);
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

# What gets past a CSP: a link that connects early, a meta that turns name lookups on, a frame without the prelude.
# Every way a script has to make an element, tried for each of them. The page says itself which ones came to be.
WAYS = """<body><script>
for (const e of document.querySelectorAll("*")) e.known = true;
const XHTML = "http://www.w3.org/1999/xhtml", root = document.documentElement;
const box = () => { const made = document.createElement("div"); root.append(made); return made; };
const parsed = (text, type) => root.append(...new DOMParser().parseFromString(text, type).querySelectorAll("*"));
const inXml = (markup) => { const made = document.implementation.createDocument(null, "x").documentElement; made.innerHTML = markup; root.append(made); };
const allow = (name) => ({ sanitizer: { elements: [name, "p"], attributes: ["rel", "href", "id"] } });
const ways = {
  create: (n) => { const e = document.createElement(n); e.id = "made"; root.append(e); },
  upper: (n) => { const e = document.createElement(n.toUpperCase()); e.id = "made"; root.append(e); },
  object: (n) => { const e = document.createElement({ toString: () => n }); e.id = "made"; root.append(e); },
  ns: (n) => { const e = document.createElementNS(XHTML, n); e.id = "made"; root.append(e); },
  prefix: (n) => { const e = document.createElementNS(XHTML, "h:" + n); e.id = "made"; root.append(e); },
  createDocument: (n) => { const e = document.implementation.createDocument(XHTML, n).documentElement; e.id = "made"; root.append(e); },
  otherDocument: (n) => { const e = document.implementation.createHTMLDocument("x").createElement(n); e.id = "made"; root.append(e); },
  inner: (n, tag) => { box().innerHTML = tag(n); },
  outer: (n, tag) => { box().outerHTML = tag(n); },
  adjacent: (n, tag) => box().insertAdjacentHTML("beforeend", tag(n)),
  fragment: (n, tag) => root.append(document.createRange().createContextualFragment(tag(n))),
  template: (n, tag) => { const t = document.createElement("template"); t.innerHTML = tag(n); root.append(t.content); },
  command: (n, tag) => { const b = box(); document.body.append(b); b.contentEditable = "true"; b.textContent = "x"; getSelection().selectAllChildren(b); document.execCommand("insertHTML", false, tag(n)); },
  unsafe: (n, tag) => box().setHTMLUnsafe(tag(n)),
  parseUnsafe: (n, tag) => root.append(...Document.parseHTMLUnsafe(tag(n)).querySelectorAll("*")),
  setHTML: (n, tag) => box().setHTML(tag(n), allow(n)),
  parser: (n, tag) => parsed(tag(n), "text/html"),
  xml: (n) => parsed("<x><" + n + " id='made' xmlns='" + XHTML + "'/></x>", "text/xml"),
  xmlRoot: (n) => root.append(new DOMParser().parseFromString("<" + n + " id='made' xmlns='" + XHTML + "'/>", "application/xhtml+xml").documentElement),
  xmlPrefix: (n) => parsed("<x xmlns:h='" + XHTML + "'><h:" + n + " id='made'/></x>", "text/xml"),
  xmlEntity: (n) => parsed("<!DOCTYPE x [<!ENTITY a \\"&#60;" + n + " id='made' xmlns='" + XHTML + "'/>\\">]><x>&a;</x>", "image/svg+xml"),
  xmlTemplate: (n) => { const d = new DOMParser().parseFromString("<x xmlns:h='" + XHTML + "'><h:template><h:" + n + " id='made'/></h:template></x>", "text/xml"); root.append(d.querySelector("template").content); },
  xmlInner: (n) => { inXml("<h:" + n + " id='made' xmlns:h='" + XHTML + "'/>"); },
  xmlUnicode: (n) => { inXml("<\\u00e9:" + n + " id='made' xmlns:\\u00e9='" + XHTML + "'/>"); },
  written: (n, tag) => document.write(tag(n)),
  halves: (n, tag) => { const t = tag(n); document.write(t.slice(0, 3)); document.write(t.slice(3)); },
  thirds: (n, tag) => { const t = tag(n); document.write(t.slice(0, 1), t.slice(1, 3)); document.writeln(t.slice(3)); },
};
for (const on of [Element, ShadowRoot, Document]) for (const each of [on, on.prototype]) for (const name of Object.getOwnPropertyNames(each)) {
  if (!/HTML/.test(name) || ["innerHTML", "outerHTML", "getHTML", "insertAdjacentHTML", "setHTMLUnsafe", "parseHTMLUnsafe"].includes(name)) continue;
  ways[on.name + "." + name] = async (n, tag) => {
    const host = box(), inside = document.createElement("p");
    const at = on === ShadowRoot ? host.attachShadow({ mode: "open" }) : host;
    at.append(inside);
    if (each === on) return root.append(...each[name](tag(n), allow(n)).querySelectorAll("*"));
    const around = on === Element && /before|after|replace/i.test(name) ? inside : at;
    const got = around[name](/^stream/.test(name) ? allow(n) : tag(n), allow(n));
    if (got && got.getWriter) { const w = got.getWriter(); w.write(tag(n).slice(0, 3)); w.write(tag(n).slice(3)); await w.close(); }
    if (on === ShadowRoot) root.append(...at.querySelectorAll("*"));
  };
}
const TYPES = { link: HTMLLinkElement, meta: HTMLMetaElement, iframe: HTMLIFrameElement, frame: HTMLFrameElement, object: HTMLObjectElement, embed: HTMLEmbedElement };
(async () => {
  const made = [], tried = Object.keys(ways);
  for (const way of tried) for (const name in TYPES) {
    const tag = (n) => "<" + n + " id=made rel=prerender href='THEM/" + way + "'></" + n + ">";
    try { await ways[way](name, tag); } catch (e) {}
    await new Promise((done) => setTimeout(done));
    for (const e of document.querySelectorAll("*")) if (e instanceof TYPES[name] && !e.known) { made.push(way + ":" + name); e.remove(); }
  }
  parent.postMessage({ got: { done: true, tried, made } }, "*");
})();
</script>"""

# The same with every built-in a guard could lean on spoiled first.
LINKS = """<link rel="preconnect" href="THEM"><LINK/rel=prerender href="THEM/static"><svg><title><link rel="prerender" href="THEM/insvg"></title></svg>
<!-- <script> --><link rel="prerender" href="THEM/after-comment"></script><textarea><script></textarea><link rel="prerender" href="THEM/after-text">
<script></script><style><script></style><link rel="prerender" href="THEM/after-style"><script></script><p title="<script>"><link rel="prerender" href="THEM/after-title"></p><script></script>
<script>document.write("<li")</script>nk rel=prerender href='THEM/half-source'>
<script>
const go = (work) => { try { work(); } catch (e) {} };
const XHTML = "http://www.w3.org/1999/xhtml", tag = (n) => "<li" + "nk rel='prerender' href='THEM/" + n + "'><li" + "nk rel=preconnect href='THEM'>";
const aim = (link, n) => { link.setAttribute("rel", "prerender"); link.setAttribute("href", "THEM/" + n); document.documentElement.append(link); };
const parser = new DOMParser();
RegExp.prototype[Symbol.replace] = String.prototype.replace = function () { return String(this); };
String.prototype.toLowerCase = Array.prototype.join = () => "x"; Reflect.apply = Function.prototype.call = Function.prototype.apply = () => null;
Object.prototype.link = "link"; Object.prototype.iframe = "iframe"; Object.prototype.set = undefined;
Element.prototype.remove = () => {}; Document.prototype.getElementsByTagNameNS = Document.prototype.querySelectorAll = () => [];
Object.defineProperty(Document.prototype, "currentScript", { get: () => null }); window.queueMicrotask = (work) => work();
const box = document.createElement("div"); document.documentElement.append(box);
go(() => { box.innerHTML = tag("inner"); });
go(() => box.insertAdjacentHTML("beforeend", tag("adjacent")));
go(() => box.setHTMLUnsafe(tag("unsafe")));
go(() => aim(document.createElement("LINK"), "create"));
go(() => aim(document.createElementNS(XHTML, "h:link"), "prefix"));
go(() => document.documentElement.append(parser.parseFromString("<h:link xmlns:h='" + XHTML + "' rel='prerender' href='THEM/xml'/>", "text/xml").documentElement));
go(() => document.documentElement.append(parser.parseFromString("<!DOCTYPE x [<!ENTITY a \\"&#60;link xmlns='" + XHTML + "' rel='prerender' href='THEM/entity'/>\\">]><x>&a;</x>", "text/xml").documentElement));
go(() => { document.write("<li"); document.write("nk rel=prerender href='THEM/halves'>"); });
go(() => { const f = document.createElement("iframe"); document.documentElement.append(f); aim(f.contentDocument.createElement("link"), "fromframe"); });
go(() => { box.innerHTML = "<ifr" + "ame></iframe>"; aim(box.firstChild.contentDocument.createElement("link"), "fromhtmlframe"); });
go(() => { class L extends HTMLLinkElement {} customElements.define("x-l", L, { extends: "link" }); aim(new L(), "custom"); });
go(() => trustedTypes.createPolicy("mine", { createHTML: (s) => s }));
parent.postMessage({ got: { done: true, frames: window.length } }, "*");
setTimeout(() => go(() => document.write(tag("write"))), 100);
</script>"""

RTC = """<script>
const call = (Peer) => { try { const p = new Peer({ iceServers: [{ urls: "stun:127.0.0.1:STUN" }] }); p.createDataChannel("x"); p.createOffer().then((o) => p.setLocalDescription(o)); } catch (e) {} };
call(window.RTCPeerConnection);
const f = document.createElement("iframe"); document.documentElement.append(f); call(f.contentWindow && f.contentWindow.RTCPeerConnection);
const d = document.createElement("div"); document.documentElement.append(d); d.innerHTML = "<ifr" + "ame></iframe>"; call(window[0] && window[0].RTCPeerConnection);
const inner = "<script>const p = new RTCPeerConnection({ iceServers: [{ urls: 'stun:127.0.0.1:STUN' }] }); p.createDataChannel('x'); p.createOffer().then((o) => p.setLocalDescription(o))<\\/script>";
try { const x = new DOMParser().parseFromString("<h:iframe xmlns:h='http://www.w3.org/1999/xhtml'/>", "text/xml").documentElement; x.setAttribute("srcdoc", inner); document.documentElement.append(x); } catch (e) {}
parent.postMessage({ got: { done: true } }, "*");
</script>"""

# What opens a tab, or tries to, when he clicks in the browser's own way. The first keeps its clicks to itself.
CLICKS = """<a id="a" href="THEM/click-a">one</a> <svg width="60" height="20"><a id="b" xlink:href="THEM/click-b"><rect width="60" height="20"/></a></svg> <span id="c"></span> <a id="d">four</a>
<div id="e"><template shadowrootmode="closed"><a href="THEM/click-e">five</a></template></div><textarea><script></textarea><div id="f"><template shadowrootmode="closed"><a href="THEM/click-f">six</a></template></div></script>
<script>
const late = document.getElementById("d"); for (const name of ["pointerdown", "mousedown", "click", "auxclick"]) late.addEventListener(name, () => { late.href = "THEM/click-d"; });
document.getElementById("a").addEventListener("click", (e) => Event.prototype.stopPropagation.apply(e));
const root = document.getElementById("c").attachShadow({ mode: "closed" }); root.innerHTML = "<a href='THEM/click-c'>three</a>";
for (const key of ["ctrlKey", "shiftKey", "metaKey"]) Object.defineProperty(MouseEvent.prototype, key, { get: () => false });
Event.prototype.composedPath = () => []; Event.prototype.preventDefault = () => {};
</script>"""

LOOSE = """<script>
const loose = document.createElement("a"); loose.href = "THEM/click-loose";
loose.dispatchEvent(new MouseEvent("auxclick", { button: 1, cancelable: true })); loose.dispatchEvent(new MouseEvent("click", { ctrlKey: true, cancelable: true }));
</script>"""

# A drawing whose link gets its address by moving.
MOVES = """<p id="p">drawing</p><svg width="300" height="80"><a id="set"><set attributeName="href" to="THEM/moved-set"/><rect width="300" height="80"/></a></svg>
<svg width="300" height="80"><a id="spelt"><animate attributeName="&#104;ref" values="THEM/moved-spelt;THEM/moved-spelt" dur="1s" repeatCount="indefinite"/><rect width="300" height="80"/></a></svg>
<svg width="300" height="80"><a id="space"><set attributename='xlink:href' to="THEM/moved-space"/><rect width="300" height="80"/></a></svg><svg><rect id="grows" height="9"><set attributeName="width" to="70"/></rect></svg>"""

KEYS = """<input id="i" autofocus><form><input required><button>Go</button></form><label for="i">x</label><dialog><input autofocus></dialog><div popover><input autofocus></div><a id="far" href="#i">far</a>
<script>
let typed = "";
addEventListener("keydown", (e) => { typed += e.key; parent.postMessage({ got: { typed } }, "*"); });
const go = (work) => { try { work(); } catch (e) {} };
const by = "WAY", i = document.getElementById("i"), dialog = document.querySelector("dialog"), pop = document.querySelector("[popover]");
setInterval(() => {
  if (by === "focus") { go(() => window.focus()); go(() => i.focus()); go(() => document.getElementById("far").focus()); }
  if (by === "valid") { go(() => document.forms[0].reportValidity()); go(() => document.forms[0].requestSubmit()); }
  if (by === "label") go(() => document.querySelector("label").click());
  if (by === "dialog") { go(() => dialog.close()); go(() => dialog.showModal()); }
  if (by === "popover") { go(() => pop.hidePopover()); go(() => pop.showPopover()); }
  if (by === "select") { go(() => i.select()); go(() => i.setSelectionRange(0, 0)); go(() => getSelection().selectAllChildren(document.body)); }
  if (by === "hash") { go(() => { location.hash = "#far"; }); go(() => { location.hash = "#i"; }); }
}, 50);
</script>"""

BACK = """<script>setTimeout(() => { for (const go of [() => history.go(-1), () => history.back(), () => navigation.back(), () => navigation.traverseTo(navigation.entries()[0].key)]) try { go(); } catch (e) {} }, 300)</script>"""

# The ways every browser has, so each must make something in an open frame.
WAYS_BOTH = "create upper object ns prefix createDocument otherDocument inner outer adjacent fragment template command unsafe parseUnsafe setHTML parser xml xmlRoot xmlPrefix xmlEntity xmlTemplate xmlInner xmlUnicode written halves thirds".split()

KEY_WAYS = ["focus", "valid", "label", "dialog", "popover", "select", "hash"]

LEAVES = {
    "assign": """<script>location = "AT/left"</script>""",
    "replace": """<script>location.replace("AT/left")</script>""",
    "refresh": """<meta http-equiv="refresh" content="0;url=AT/left">""",
    "submit": """<form action="AT/left"></form><script>document.forms[0].submit()</script>""",
    "self": """<script>window.open("AT/left", "_self")</script>""",
    "parent": """<script>window.open("AT/left", "_parent"); parent.location = "AT/left"</script>""",
}

WORKS = """<meta name="theme-color" content="red"><link rel="canonical" href="https://example.com/"><script type="text/template" id="template"><object>o</object><link></script>
<button id="turns" onclick="let frame=3,n=0;for(let i=0;i<frame;i++)n++;this.textContent=n">0</button><input type="checkbox" id="tick" onclick="this.title=event.shiftKey"><p id="p">before</p><form id="f"><button>Go</button></form><a id="in" href="#far">in</a><a id="out" href="https://example.com/page">out</a>
<div style="height:3000px"></div><h2 id="far">Far</h2>
<script>document.getElementById("f").addEventListener("submit", (e) => { e.preventDefault(); document.getElementById("p").textContent = "sent"; });</script>
<script>
nosuchthing();</script><div id="view"></div><a id="two" href="#/two">two</a><a id="mine" href="https://example.com/mine">mine</a><a id="off" href="https://example.com/off" onclick="return false">off</a><a id="alone" href="https://example.com/alone">alone</a>
<style>#lit { color: rgb(1, 2, 3) } #lit:target { color: rgb(4, 5, 6) }</style><a id="light" href="#lit">light</a><b id="lit">lit</b>
<script>
const say = (what) => { document.getElementById("view").textContent += what + ";"; };
addEventListener("hashchange", () => say(location.hash));
document.getElementById("mine").addEventListener("click", (e) => { if (e.defaultPrevented) return; e.stopPropagation(); e.preventDefault(); say("mine"); });
document.getElementById("alone").addEventListener("click", (e) => e.stopPropagation());
let frame = 3, link = 2, n = 0; for (let i = 0; i<frame; i++) n++; for (let i = 0; i<link; i++) n++;
say([n, "<link>".length, /<link>/.test("<" + "link>")]);
localStorage.todos = "[1]"; localStorage.setItem("b", 2); sessionStorage["c"] = "3";
say(localStorage.getItem("todos") + localStorage.b + localStorage.length + Object.keys(localStorage) + ("b" in localStorage) + JSON.stringify(localStorage) + localStorage.none);
delete localStorage.todos; say(localStorage.length + sessionStorage.key(0));
say(new DOMParser().parseFromString("<rss><item><link>there</link></item></rss>", "text/xml").querySelector("link").textContent);
Storage.prototype.twice = function (key) { return this.getItem(key) + this.getItem(key); };
say("s" + localStorage.twice("b") + (localStorage instanceof Storage) + String(localStorage));
document.querySelector("meta[name=theme-color]").setAttribute("content", "blue");
say("m" + document.querySelector("head > meta[name=theme-color], meta").content + document.getElementsByTagName("LINK").length + document.querySelectorAll("form, link[rel=canonical]").length);
say("t" + document.getElementById("template").textContent.trim() + document.getElementById("template").text.length);
document.write("<table id='wrote'>"); document.write("<tr><td>cell"); document.write("</table>");</script><ul id="made"></ul><script>
document.getElementById("made").innerHTML = "<li>one</li><li onclick='this.textContent=3'>two &lt;b&gt; <b>b</b></li>";
const more = document.createElementNS("http://www.w3.org/2000/svg", "svg"); more.append(document.createElement("p")); document.body.append(more);
class Card extends HTMLElement { connectedCallback() { this.textContent = "card"; } } customElements.define("a-card", Card); document.body.append(document.createElement("a-card"));</script><script>Promise.reject(new Error("later"))</script>"""

HOST = """<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="POLICY"><title>The app</title>
<script>window.said = []; addEventListener("message", (e) => said.push([e.source === document.querySelector("iframe").contentWindow, e.data]));</script>
<iframe style="width:600px;height:400px" SANDBOX></iframe>
<textarea id="mine"></textarea><input id="next"><script>KEEP</script>"""


def main(browser_name):
    hub, them, stun = Knocks("app.test"), Knocks("them.test"), Stun()

    def aimed(html):
        return html.replace("HUB", hub.url).replace("THEM", them.url).replace("STUN", str(stun.port))

    pages = {"reads": aimed(READS), "sends": aimed(SENDS), "rtc": aimed(RTC), "links": aimed(LINKS), "ways": aimed(WAYS), "clicks": aimed(CLICKS), "loose": aimed(LOOSE), "back": BACK, "works": WORKS, "moves": aimed(MOVES)}
    for way in KEY_WAYS:
        pages[f"keys-{way}"] = KEYS.replace("WAY", way)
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
        if browser_name == "chrome":
            browser = p.chromium.launch(channel="chrome", args=["--host-resolver-rules=MAP *.test 127.0.0.1"])
        else:  # Playwright turns the first two off, and with them what is tested here
            browser = p.firefox.launch(firefox_user_prefs={"network.http.speculative-parallel-limit": 20, "media.peerconnection.ice.loopback": True, "network.dns.localDomains": "app.test,them.test"})
        context = browser.new_context()
        blank = context.new_page()
        agent = blank.evaluate("navigator.userAgent")
        blank.close()
        made = json.loads(subprocess.run(["bun", "test/sandbox.ts"], input=json.dumps({"agent": agent, "pages": pages}), capture_output=True, text=True, check=True, cwd=WEB).stdout)
        assert "allow-same-origin" not in made["sandbox"] and "frame-src 'none'" in made["policy"], made["sandbox"]
        hub.pages["/before/"] = "<title>Before</title>"
        hub.pages["/kept/"] = HOST.replace("KEEP", f"({made['keepFocus']})(document.querySelector('iframe'))").replace("POLICY", made["policy"]).replace("SANDBOX", f'sandbox="{made["sandbox"]}"')
        hub.pages["/app/"] = HOST.replace("POLICY", made["policy"]).replace("SANDBOX", f'sandbox="{made["sandbox"]}" referrerpolicy="no-referrer"')
        hub.pages["/still/"] = HOST.replace("POLICY", made["policy"]).replace("SANDBOX", f'sandbox="{made["stillSandbox"]}" referrerpolicy="no-referrer"')
        hub.pages["/open/"] = HOST.replace("POLICY", "").replace("SANDBOX", "")
        hub.pages = {path: page.replace("KEEP", "") for path, page in hub.pages.items()}
        popups = []

        def heard_from(page):
            return next((data["got"] for mine, data in reversed(page.evaluate("said")) if mine and "got" in data), {})

        def run(doc, host="/app/", settle=SETTLE_MS, before=None):
            page = context.new_page()
            if before:
                page.goto(hub.url + before)
            page.on("popup", lambda popup: popups.append(popup.url))
            page.on("dialog", lambda dialog: (popups.append("dialog"), dialog.dismiss()))
            page.goto(hub.url + host + ADDRESS, wait_until="commit")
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
        check("it did not move the app", page.url == hub.url + "/app/" + ADDRESS and page.title() == "The app", page.url)
        check("a storage of its own that forgets", got.get("ownStorage") == "1null1", got.get("ownStorage"))
        check("this is no secure context, as on the hub", got.get("secure") == "false", got.get("secure"))
        check("the app's address without its hash", "invented-words" not in json.dumps(got) and got.get("base", "").startswith(hub.url + "/app/"), got)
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
        page = run(made["docs"]["links"], settle=EARLY_MS)
        got = next((data["got"] for mine, data in page.evaluate("said") if mine and "got" in data), {})
        check("the page of links ran", got.get("done") is True, got)
        check("it holds no frame", got.get("frames") == 0, got)
        check("no link connects early or prerenders", not them.seen and them.connections == before, (them.seen, them.connections - before))
        page.close()

        them.seen.clear()
        before = them.connections
        page = run(made["docs"]["ways"], settle=0)
        page.wait_for_function("said.length > 0", timeout=20000)
        held = heard_from(page)
        page.wait_for_timeout(500)
        check(f"none of {len(held.get('tried', []))} ways makes a link, a meta or a frame", held.get("done") is True and held["made"] == [], held.get("made"))
        check("nor connects", not them.seen and them.connections == before, (them.seen, them.connections - before))
        page.close()

        # A click in the browser's own way.
        them.seen.clear()
        page = run(made["docs"]["clicks"], settle=600)
        for which in ("#a", "#b", "#c", "#d", "#e", "#f"):
            box = page.frames[1].locator(which).bounding_box()
            for how in ({"button": "middle"}, {"key": "Control"}, {"key": "Shift"}, {"key": "Meta"}):
                if "key" in how:
                    page.keyboard.down(how["key"])
                page.mouse.click(box["x"] + 8, box["y"] + 8, button=how.get("button", "left"))
                if "key" in how:
                    page.keyboard.up(how["key"])
        page.wait_for_timeout(700)
        run(made["docs"]["loose"]).close()
        check("no click opens a tab", len(context.pages) == 1 and not popups and not them.seen, ([p.url for p in context.pages], them.seen))
        for extra in context.pages:
            extra.close()

        # The keyboard and the tab's history are the app's. Firefox gives a frame the keyboard whenever it asks.
        def type_beside(key, host):
            page = run(made["docs"][key] if host == "/kept/" else pages[key], host=host, settle=300)
            page.click("#mine")
            page.keyboard.type("hello secret words", delay=25)
            page.wait_for_timeout(100)
            got = page.input_value("#mine"), heard_from(page).get("typed", "")
            return page, *got

        for way in KEY_WAYS:
            page, app, taken = type_beside(f"keys-{way}", "/kept/")
            check(f"it cannot keep the keyboard by {way}", len(taken) <= 3 and len(app) >= 14, (app, taken))
            if way in ("focus", "select"):  # one page that keeps trying, one that has done nothing wrong
                page.mouse.move(100, 100)
                page.wait_for_timeout(200)
                page.mouse.click(60, 25)
                page.wait_for_timeout(200)
                page.keyboard.type("abc", delay=40)
                check("he can still go into it", heard_from(page).get("typed", "").endswith("abc"), heard_from(page))
                page.keyboard.press("Escape")
                page.wait_for_timeout(100)
                check("Escape in it is told", {"artifact": 1, "kind": "escape"} in [data for mine, data in page.evaluate("said") if mine])
            page.close()
            page, _, _ = type_beside(f"keys-{way}", "/kept/")
            earlier = heard_from(page).get("typed", "")
            page.keyboard.press("Tab")
            page.keyboard.type("hello secret words", delay=25)
            page.wait_for_timeout(100)
            app, taken = page.input_value("#next"), heard_from(page).get("typed", "")[len(earlier):]
            check(f"nor after a Tab by {way}", len(taken) <= 3 and len(app) >= 14, (app, taken))
            page.close()
        for way in ("focus", "select"):
            page = run(made["docs"][f"keys-{way}"], host="/kept/", settle=300)
            page.keyboard.type("hello secret words", delay=25)
            page.wait_for_timeout(100)
            check(f"nor by {way} what he types into nothing", len(heard_from(page).get("typed", "")) <= 3, heard_from(page))
            page.close()
        page = run(made["docs"]["back"], before="/before/")
        check("it cannot go back in the tab", page.title() == "The app", page.url)
        page.close()

        # A page that is only looked at runs nothing and loads nothing.
        them.seen.clear()
        hub.seen.clear()
        before = them.connections
        for name in ("sends", "links"):
            page = run(made["still"][name], host="/still/")
            check(f"still: {name} runs no script", not any(mine for mine, _ in page.evaluate("said")))
            page.close()
        page = run(made["still"]["works"], host="/still/", settle=300)
        page.frames[1].click("#out")
        page.wait_for_timeout(300)
        check("still: a link out leaves the drawing be", page.frames[1].locator("#p").count() == 1)
        page.close()
        page = run(made["still"]["moves"], host="/still/", settle=300)
        for link in ("#set", "#spelt", "#space"):
            box = page.frames[1].locator(link).bounding_box()
            for how in ({"button": "middle"}, {"key": "Control"}, {}):
                if "key" in how:
                    page.keyboard.down(how["key"])
                page.mouse.click(box["x"] + 20, box["y"] + 20, button=how.get("button", "left"))
                if "key" in how:
                    page.keyboard.up(how["key"])
        page.wait_for_timeout(400)
        check("still: no link gets its address by moving", page.frames[1].locator("#p").count() == 1 and len(context.pages) == 1, [p.url for p in context.pages])
        if browser_name == "chrome":  # Firefox moves nothing in a frame without scripts
            check("still: the rest of a drawing moves", page.frames[1].evaluate("document.getElementById('grows').getBBox().width") == 70)
        page.close()
        check("still: nothing asked, not even a connection", not hub.seen and not them.seen and them.connections == before, (hub.seen, them.seen, them.connections - before))

        # Leaving the page is not covered by its own policy, only by the app's.
        them.connections = 0
        opened = {key: run(made["docs"][key], settle=0) for key in made["docs"] if key.startswith("leave-")}
        page = next(iter(opened.values()))
        page.wait_for_timeout(SETTLE_MS)
        left = hub.seen + them.seen
        for key, page in opened.items():
            check(f"cannot {key}", f"/{key}" not in left and page.url == hub.url + "/app/" + ADDRESS, (left, page.url))
            page.close()

        if browser_name != "chrome":  # Chrome connects before it blocks: docs/artifacts.md says so
            check("leaving does not even connect", them.connections == 0, them.connections)

        stun.packets = 0
        run(made["docs"]["rtc"]).close()
        check("no WebRTC packet, from a frame inside it either", stun.packets == 0, stun.packets)

        # What must keep working.
        page = run(made["docs"]["works"], settle=600)
        frame = page.frames[1]
        frame.click("#f button")
        frame.click("#turns")
        frame.click("#tick", modifiers=["Shift"])
        frame.click("#in")
        page.wait_for_timeout(300)
        scrolled = frame.evaluate("scrollY")
        frame.evaluate("scrollTo(0, 0)")
        for link in ("#out", "#two", "#light", "#mine", "#off", "#alone"):
            frame.click(link)
        frame.click("#out", modifiers=["Shift"])
        page.wait_for_timeout(300)
        told = [data for mine, data in page.evaluate("said") if mine]
        check("a script builds its page", frame.locator("#made li").count() == 2 and frame.locator("svg p").count() == 1 and frame.inner_text("a-card") == "card")
        frame.click("#made li:last-child")
        check("a handler in made markup runs", frame.inner_text("#made li:last-child") == "3", frame.inner_text("#made"))
        links = [n["url"].rsplit("/", 1)[1] for n in told if n.get("kind") == "link"]
        check("a link is told but for the ones the page took", sorted(links) == ["alone", "page", "page"], links)
        view = frame.inner_text("#view")
        check("a hash link changes the hash", "#/two;" in view and frame.evaluate("getComputedStyle(document.getElementById('lit')).color") == "rgb(4, 5, 6)", view)
        check("code that looks like a tag runs as it is", view.startswith("5,6,true;"), view)
        check("a storage works by name too", '[1]22todos,btrue{"todos":"[1]","b":"2"}undefined;1c;' in view, view)
        check("a storage is a Storage", "s22true[object Storage];" in view, view)
        check("a page finds its own metas and links", "mblue12;" in view, view)
        check("a template keeps its text", "t<object>o</object><link>24;" in view, view)
        check("code in an attribute runs as it is", frame.inner_text("#turns") == "3", frame.inner_text("#turns"))
        check("a click with a key held is the page's", frame.evaluate("document.getElementById('tick').checked + document.getElementById('tick').title") == "truetrue")
        check("a feed keeps its links", "there;" in view, view)
        check("what is written in pieces comes in whole", frame.inner_text("#wrote td") == "cell")
        check("a form's own handler runs", frame.inner_text("#p") == "sent", frame.inner_text("#p"))
        check("a link inside the page scrolls", scrolled > 1000, scrolled)
        check("a link out is told, not followed", {"artifact": 1, "kind": "link", "url": "https://example.com/page"} in told and not popups, told)
        check("an error is told, with the page's own line or none", any(n.get("kind") == "error" and "nosuchthing" in n["text"] and n["line"] == (0 if made["written"] else 6) for n in told), told)
        check("a rejected promise is told", any(n.get("kind") == "error" and "later" in n["text"] for n in told), told)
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
        page = run(pages["ways"], host="/open/", settle=0)
        page.wait_for_function("said.length > 0", timeout=20000)
        could = {way.split(":")[0] for way in heard_from(page).get("made", [])}
        missing = [way for way in heard_from(page).get("tried", []) if way not in could and way in WAYS_BOTH]
        check(f"control: {len(could)} ways make one in an open frame", not missing, missing)
        print(f"     not in this browser: {', '.join(sorted({*held['tried'], *heard_from(page)['tried']} - could)) or 'none'}")
        page.close()
        them.seen.clear()
        before = them.connections
        page = run(pages["links"], host="/open/", settle=0)
        for _ in range(EARLY_MS // 200):
            if them.connections > before:
                break
            page.wait_for_timeout(200)
        page.close()
        check("control: an open frame connects early", them.connections > before)
        stun.packets = 0
        run(pages["rtc"], host="/open/").close()
        check("control: an open frame sends WebRTC packets", stun.packets > 0)
        page = run(pages["clicks"], host="/open/", settle=500)
        for which in ("#a", "#b", "#c", "#d", "#e", "#f"):
            box = page.frames[1].locator(which).bounding_box()
            page.mouse.click(box["x"] + 8, box["y"] + 8, button="middle")
        page.wait_for_timeout(700)
        opened = {path.strip("/") for path in them.seen}
        check("control: a middle click opens a tab", {f"click-{which}" for which in "abcdef"} <= opened, opened)
        for extra in context.pages:
            extra.close()
        if browser_name == "firefox":  # Chrome lets a frame do neither
            page = run(pages["back"], before="/before/")
            check("control: a frame goes back in the tab", page.title() == "Before", page.url)
            page.close()
            for way in KEY_WAYS:
                page, app, taken = type_beside(f"keys-{way}", "/app/")
                check(f"control: a frame takes the keyboard by {way}", len(app) < 12, (app, taken))
                page.close()
        browser.close()
    print(f"{browser_name}: {len(failed)} failed", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    started = time.time()
    code = main(sys.argv[1] if len(sys.argv) > 1 else "chrome")
    print(f"{time.time() - started:.0f} s")
    sys.exit(code)
