"""What stands around a page that has scripts or was drawn by somebody else, so the page online stays the page he saw.

No policy stops a page from sending its own tab to another address. So the file that goes online is a page of the hub's own
with nothing in it but a frame, and the artifact is in that frame. A frame may only go where the policy around it says,
which is nowhere, and the sandbox keeps it from the tab around it. It is how the web app shows the same page
(web/src/lib/sandbox.ts); web/test/online.py proves it in Chrome and Firefox.
"""

import re
from html import escape

SANDBOX = "allow-scripts allow-forms allow-popups allow-popups-to-escape-sandbox"
STYLE = "html,body{height:100%;margin:0;background:var(--bg)}iframe{display:block;width:100%;height:100vh;height:100dvh;border:0}"
# A page's own policy, reload or base address: the first two are the hub's to say, the last has no use here.
SAYS = re.compile(r"<(?:meta|base)(?![\w-])[^<>]*>", re.I)
# A frame of the page's own would show what neither the card nor the web app does, and a shadow root hides its text from both.
FRAMES = re.compile(r"<(/?)(iframe|frame|object|embed|portal|fencedframe)(?![\w-])", re.I)
HIDES = re.compile(r"shadowrootmode", re.I)
# In a drawing no script runs, so none can look for these and renaming them loses nothing.
STRANGE = re.compile(r"<(/?)(meta|link|base|iframe|frame|object|embed|portal|fencedframe)(?![\w-])", re.I)
LINK = re.compile(r"\bhref(?=\s{0,20}=)(?!\s{0,20}=\s{0,20}[\"']?\s{0,20}(?:#|data:))", re.I)
MOVES = re.compile(r"\battributeName(?=\s{0,20}=)(?!\s{0,20}=\s{0,20}([\"']?)\s{0,20}(?![\w-]{0,40}:?href\b)[\w-]{1,60}(?::[\w-]{1,60})?\s{0,20}(?:\1[\s/>]))", re.I)
# A storage that forgets, since a page in a sandbox has none and many break without it, and links: the frame goes
# nowhere, so one inside the page moves within it and any other opens a tab of its own when somebody clicks it. What no policy
# stops goes: WebRTC, and moving the tab through its history. A frame its script makes brings WebRTC back: docs/publish.md says so.
PRELUDE = """<script>(() => {
for (const name of ["localStorage", "sessionStorage"]) {
  const kept = new Map(), own = (key) => typeof key === "string" && kept.has(key);
  const does = { getItem: (key) => kept.get(String(key)) ?? null, setItem: (key, value) => { kept.set(String(key), String(value)); }, removeItem: (key) => { kept.delete(String(key)); }, clear: () => kept.clear(), key: (at) => [...kept.keys()][at] ?? null };
  const store = new Proxy({}, {
    get: (_, key) => Object.hasOwn(does, key) ? does[key] : key === "length" ? kept.size : own(key) ? kept.get(key) : undefined,
    set: (_, key, value) => { does.setItem(key, value); return true; }, has: (_, key) => own(key), deleteProperty: (_, key) => { does.removeItem(key); return true; },
    ownKeys: () => [...kept.keys()], getOwnPropertyDescriptor: (_, key) => own(key) ? { value: kept.get(key), writable: true, enumerable: true, configurable: true } : undefined });
  Object.defineProperty(window, name, { value: store, configurable: true });
}
for (const name of ["RTCPeerConnection", "webkitRTCPeerConnection", "mozRTCPeerConnection"]) if (name in window) Object.defineProperty(window, name, { value: undefined });
for (const name of ["go", "back", "forward"]) Object.defineProperty(History.prototype, name, { value() {} });
window.addEventListener("click", (e) => {
  if (e.defaultPrevented) return;
  const link = e.composedPath().find((on) => /^(a|area)$/i.test(on.localName ?? ""));
  const to = link && (link.getAttribute("href") ?? link.getAttribute("xlink:href"));
  if (typeof to !== "string") return;
  e.preventDefault();
  if (to.startsWith("#")) location.replace("about:srcdoc" + to);
  else if (/^(https?|mailto|tel):/i.test(to)) window.open(to, "_blank", "noopener");
});
document.currentScript.remove();
})()</script>""".replace("\n", " ")


def drawing(content):
    """A drawing without what could send it, or whoever clicks in it, somewhere."""
    return MOVES.sub("data-attributeName", LINK.sub("data-href", STRANGE.sub(r"<\1x-\2", content)))


def page(content):
    kept = SAYS.sub(lambda tag: tag[0] if tag[0][1] in "mM" and "http-equiv" not in tag[0].lower() else " ", content)
    return PRELUDE + HIDES.sub("data-shadowroot", FRAMES.sub(r"<\1x-\2", kept))


def around(head, title, inside, scripts):
    """The page of the hub's own, with the artifact's whole page in its frame."""
    allow = SANDBOX if scripts else ""
    # The keys go to the page at once. With autofocus instead, or beside it, they get lost in Chrome.
    keys = ' onload="this.focus()"' if scripts else ""
    return f'{head}<style>{STYLE}</style><iframe{keys} sandbox="{allow}" title="{escape(title)}" srcdoc="{escape(inside)}"></iframe>'
