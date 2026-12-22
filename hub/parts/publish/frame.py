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
SAYS = re.compile(r"<(?:meta\b[^>]{0,2000}http-equiv|base\b)[^>]{0,2000}>", re.I)
# In a drawing no script runs, so none can look for these and renaming them loses nothing.
STRANGE = re.compile(r"<(/?)(meta|link|base|iframe|frame|object|embed|portal|fencedframe)(?![\w-])", re.I)
LINK = re.compile(r"\bhref(?=\s{0,20}=)(?!\s{0,20}=\s{0,20}[\"']?\s{0,20}(?:#|data:))", re.I)
MOVES = re.compile(r"\battributeName(?=\s{0,20}=)(?!\s{0,20}=\s{0,20}([\"']?)\s{0,20}(?![\w-]{0,40}:?href\b)[\w-]{1,60}(?::[\w-]{1,60})?\s{0,20}(?:\1[\s/>]))", re.I)
# A storage that forgets, since a page in a sandbox has none and many break without it, and links: the frame goes
# nowhere, so one inside the page moves within it and any other opens a tab of its own when somebody clicks it.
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
    return PRELUDE + SAYS.sub("", content)


def around(head, title, inside, scripts):
    """The page of the hub's own, with the artifact's whole page in its frame."""
    allow = SANDBOX if scripts else ""
    return f'{head}<style>{STYLE}</style><iframe sandbox="{allow}" title="{escape(title)}" srcdoc="{escape(inside)}"></iframe>'
