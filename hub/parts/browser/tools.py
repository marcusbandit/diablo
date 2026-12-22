from ...part import ACT, READ, SIGN_IN, Tool

TOOLS = (
    Tool(name="browser_open", run=".opening:open_page", label="a web page", private=True, locked=False, loaded=0, busy="the web page", does=READ, order=910),
    Tool(name="browser_read", run=".reading:read_page", label="a web page", private=True, locked=False, loaded=0, busy="the web page", does=READ, order=911),
    Tool(name="browser_look", run=".reading:look_at_page", label="a web page", private=True, locked=False, loaded=0, busy="the web page", does=READ, order=912),
    Tool(name="browser_act", run=".acting:act_on_page", label="a web page", private=True, locked=False, loaded=0, busy="the web page", does=ACT, asks=True, order=913),
    Tool(name="browser_hand_over", run=".handing:hand_over_page", label="a web page", private=True, locked=False, loaded=0, busy="the web page", does=ACT, order=914),
    Tool(name="browser_fill_login", run=".signing:fill_login", label="signing in", private=True, locked=False, loaded=0, busy="the web page", does=SIGN_IN, to="site", order=915),
)
