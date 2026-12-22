"""The source of a web page or a drawing without what its policy cannot stop, wherever it is shown outside the web app: on the
desktop (page.py) and online (hub/parts/publish/frame.py). The web app has its own (web/src/lib/sandbox.ts)."""

import re

# A page's own policy, reload or base address: the first two are the hub's to say, the last has no use here.
SAYS = re.compile(r"<(?:meta|base)(?![\w-])[^<>]*>", re.I)
# A frame of the page's own would show what neither the card nor the web app does, and a shadow root hides its text from both.
FRAMES = re.compile(r"<(/?)(iframe|frame|object|embed|portal|fencedframe)(?![\w-])", re.I)
HIDES = re.compile(r"shadowrootmode", re.I)
SCRIPT = re.compile(r"(<script(?![\w-])[^<>]*>)(.*?)(?=</script|\Z)", re.I | re.S)
OTHER = re.compile(r"\stype\s{0,9}=\s{0,9}[\"']?\s{0,9}(?!module|(?:text|application)/(?:javascript|ecmascript|json|ld\+json)|importmap|[\"'])\w", re.I)
# In a drawing no script runs, so none can look for these and renaming them loses nothing.
STRANGE = re.compile(r"<(/?)(meta|link|base|iframe|frame|object|embed|portal|fencedframe)(?![\w-])", re.I)
LINK = re.compile(r"\bhref(?=\s{0,20}=)(?!\s{0,20}=\s{0,20}[\"']?\s{0,20}(?:#|data:))", re.I)
MOVES = re.compile(r"\battributeName(?=\s{0,20}=)(?!\s{0,20}=\s{0,20}([\"']?)\s{0,20}(?![\w-]{0,40}:?href\b)[\w-]{1,60}(?::[\w-]{1,60})?\s{0,20}(?:\1[\s/>]))", re.I)
# A storage that forgets, since a page in a sandbox has none and many break without it. What no policy stops goes: WebRTC, and
# moving the tab through its history. A frame its script makes brings WebRTC back: docs/publish.md says so.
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
/*more*/
document.currentScript.remove();
})()</script>"""


def drawing(content):
    """A drawing without what could send it, or whoever clicks in it, somewhere."""
    return MOVES.sub("data-attributeName", LINK.sub("data-href", STRANGE.sub(r"<\1x-\2", content)))


def _apart(tag):
    """The tag of a frame as one that means nothing. These two have no end, so what follows would land inside."""
    return "<wbr hidden " if not tag[1] and tag[2].lower() in ("embed", "frame") else f"<{tag[1]}x-{tag[2]}"


def _markup(text):
    kept = SAYS.sub(lambda tag: tag[0] if tag[0][1] in "mM" and "http-equiv" not in tag[0].lower() else " ", text)
    return HIDES.sub("data-shadowroot", FRAMES.sub(_apart, kept))


def _spelt(name):
    return f"\\u{ord(name[0]):04x}{name[1:]}"


def _script(found):
    """In code `i<frame` is no tag, and the same name with its first letter spelled out means the same there and in a text.
    Where this takes markup for a script, a browser finds no tag in it either."""
    head, code = _markup(found[1]), found[2]
    if OTHER.search(found[1]):
        return head + _markup(code)
    return head + HIDES.sub(lambda name: _spelt(name[0]), FRAMES.sub(lambda tag: f"<{tag[1]}{_spelt(tag[2])}", code))


def page(content, more=""):
    """A page without what a policy does not stop. `more` is script of the hub's own that runs before the page's."""
    out, at = [], 0
    for found in SCRIPT.finditer(content):
        out += _markup(content[at:found.start()]), _script(found)
        at = found.end()
    return PRELUDE.replace("/*more*/", more).replace("\n", " ") + "".join(out) + _markup(content[at:])
