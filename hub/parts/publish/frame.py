"""What stands around a page that has scripts or was drawn by somebody else, so the page online stays the page he saw.

No policy stops a page from sending its own tab to another address. So the file that goes online is a page of the hub's own
with nothing in it but a frame, and the artifact is in that frame. A frame may only go where the policy around it says,
which is nowhere, and the sandbox keeps it from the tab around it. It is how the web app shows the same page
(web/src/lib/sandbox.ts); web/test/online.py proves it in Chrome and Firefox.
"""

from html import escape

SANDBOX = "allow-scripts allow-forms allow-popups allow-popups-to-escape-sandbox"
STYLE = "html,body{height:100%;margin:0;background:var(--bg)}iframe{display:block;width:100%;height:100vh;height:100dvh;border:0}"
# The frame goes nowhere, so a link inside the page moves within it and any other opens a tab of its own when somebody clicks it.
LINKS = """window.addEventListener("click", (e) => {
  if (e.defaultPrevented) return;
  const link = e.composedPath().find((on) => /^(a|area)$/i.test(on.localName ?? ""));
  const to = link && (link.getAttribute("href") ?? link.getAttribute("xlink:href"));
  if (typeof to !== "string") return;
  e.preventDefault();
  if (to.startsWith("#")) location.replace("about:srcdoc" + to);
  else if (/^(https?|mailto|tel):/i.test(to)) window.open(to, "_blank", "noopener");
});"""


def around(head, title, inside, scripts):
    """The page of the hub's own, with the artifact's whole page in its frame."""
    allow = SANDBOX if scripts else ""
    # The keys go to the page at once. With autofocus instead, or beside it, they get lost in Chrome.
    keys = ' onload="this.focus()"' if scripts else ""
    return f'{head}<style>{STYLE}</style><iframe{keys} sandbox="{allow}" title="{escape(title)}" srcdoc="{escape(inside)}"></iframe>'
