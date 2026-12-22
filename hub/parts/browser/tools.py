from ... import reading
from ...part import ACT, READ, Tool

PAGE = "a web page"


def visits(arguments):
    """An address that is long or holds a key could carry away what the turn has read, so opening it is no plain look."""
    return READ if reading.address(arguments.get("address") or arguments.get("url")) else ACT


TOOLS = (
    Tool(name="browser_open", run=".reading:open_page", label="a web page", private=True, locked=False, loaded=0, busy="the web page", does=visits, brings=PAGE, order=910),
    Tool(name="browser_read", run=".reading:read_page", label="a web page", private=True, locked=False, loaded=0, busy="the web page", does=READ, brings=PAGE, order=911),
    Tool(name="browser_look", run=".reading:look_at_page", label="a web page", private=True, locked=False, loaded=0, busy="the web page", does=READ, brings=PAGE, order=912),
)
