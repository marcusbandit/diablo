"""browser_open: the way to a page. An address that does something by itself waits for his yes, as a step on a page does."""

from ... import events, owner
from ..connections import keyring
from . import acting, handing, link, store
from .calls import through_hub, turn_of
from .link import Problem
from .reading import told
from .words import said

TOOLS = owner.fill_all([
    {
        "name": "browser_open",
        "description": (
            "Opens a web page in your own browser, an ordinary Chrome with its own logins, and reads it: the words in order, and each "
            "link, button and field with a mark such as [e12]. For a page {owner} names, one that needs a login, or one WebFetch cannot "
            "read. It only opens public pages, never his home network. Opening a page never changes anything for him."
        ),
        "inputSchema": {"type": "object", "properties": {"address": {"type": "string", "description": "the page, such as https://example.com/menu"}}, "required": ["address"]},
    },
])


def open_page(arguments, ctx):
    address = str(arguments.get("address") or arguments.get("url") or "").strip()
    if keyring.leaks([address]):
        return "Not opened: the address holds a key of the hub, and a key goes to no site."
    if ctx.brain == "session":
        return through_hub("/v1/browser/open", {"address": address}, ctx, 180)
    return opened(address, turn_of(ctx))


def opened(address, turn):
    """Opens an address in the hub. What the brain hears."""
    handing.back(turn.conv)
    if acting.over_time(turn.key):
        return f"Not opened. {said('time', detail=link.minutes())}"
    try:
        found, _, asked = acting.open_address(address, turn)
    except Problem as problem:
        return f"Not opened. {problem}"
    if asked:
        return f"Not opened yet, since opening it does something by itself. {asked}"
    store.opened(turn.conv, found["address"], found["title"])
    events.publish({"kind": "browser"})
    return told(found)
