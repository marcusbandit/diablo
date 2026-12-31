from ... import reading
from ...part import ACT, READ, SIGN_IN, Tool

PAGE = "a web page"


def visits(arguments):
    """An address that is long or holds a key could carry away what the turn has read, so opening it is no plain look."""
    return READ if reading.address(arguments.get("address") or arguments.get("url")) else ACT


MOVES = {"click", "choose", "key", "scroll", "back"}


def does_there(arguments):
    """What a step sends or signs waits for his yes in the browser itself. Words it writes could carry away what the turn has read;
    a click, a choice, a key or a way back carries nothing."""
    steps = arguments.get("steps")
    return READ if isinstance(steps, list) and all(isinstance(step, dict) and step.get("do") in MOVES for step in steps) else ACT


TOOLS = (
    Tool(name="browser_open", job="opens", run=".opening:open_page", label="a web page", private=True, locked=False, loaded=0, busy="the web page", does=visits, brings=PAGE, order=910),
    Tool(name="browser_read", run=".reading:read_page", label="a web page", private=True, locked=False, loaded=0, busy="the web page", does=READ, brings=PAGE, order=911),
    Tool(name="browser_look", run=".reading:look_at_page", label="a web page", private=True, locked=False, loaded=0, busy="the web page", does=READ, brings=PAGE, order=912),
    Tool(name="browser_act", run=".acting:act_on_page", label="a web page", private=True, locked=False, loaded=0, busy="the web page", does=does_there, brings=PAGE, asks=True, rooms=True, order=913),
    Tool(name="browser_hand_over", run=".handing:hand_over_page", label="a web page", private=True, locked=False, loaded=0, busy="the web page", does=READ, asks=True, order=914),
    Tool(name="browser_fill_login", run=".signing:fill_login", label="signing in", private=True, locked=False, loaded=0, busy="the web page", does=SIGN_IN, brings=PAGE, to="site", order=915),
)
