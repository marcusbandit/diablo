from ...part import READ, Tool

TOOLS = (
    Tool(name="browser_open", run=".reading:open_page", label="a web page", private=True, locked=False, loaded=0, busy="the web page", does=READ, order=910),
    Tool(name="browser_read", run=".reading:read_page", label="a web page", private=True, locked=False, loaded=0, busy="the web page", does=READ, order=911),
    Tool(name="browser_look", run=".reading:look_at_page", label="a web page", private=True, locked=False, loaded=0, busy="the web page", does=READ, order=912),
)
