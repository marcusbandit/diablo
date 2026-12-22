"""Signing in with what he saved: browser_fill_login. The browser's box types it (box/vault.py) and the hub never has the values
after it handed them on. The gate asks him first (does SIGN_IN), and his Always holds for one site.
"""

from ... import gate, owner
from . import acting, link, reading
from .calls import turn_of
from .link import Problem
from .words import said

TOOLS = owner.fill_all([
    {
        "name": "browser_fill_login",
        "description": (
            "Signs you in on the page that is open in your browser, with the login {owner} saved for that site on the Browser page. The browser "
            "types it, the code from his authenticator too when he saved that, and you never see it. For a page with a sign in, before "
            "browser_hand_over."
        ),
        "inputSchema": {"type": "object", "properties": {"site": {"type": "string", "description": "the whole host of the page that is open, such as login.example.com"}}, "required": ["site"]},
    },
])


def fill_login(arguments, ctx):
    if acting.used_up(turn_of(ctx)):
        raise gate.NotDone(f"Not signed in. {said('time', detail=link.minutes())}")
    try:
        found = link.ask("/sign-in", {"who": ctx.conv, "site": str(arguments.get("site") or ""), "sites": link.sites()}, wait=90)
    except Problem as problem:
        if problem.code in link.UNSURE:
            return f"{problem} Whether it signed in is not known, so read the page."
        raise gate.NotDone(f"Not signed in. {problem}") from None
    if found.get("signed"):
        return reading.told(found, f"Signed in as {found.get('name') or 'him'}.")
    about = f"Not signed in. {said(found.get('why') or 'no_form', link.box(), found.get('site') or '')}"
    if not found.get("typed"):
        raise gate.NotDone(about)
    return reading.told(found, about)
