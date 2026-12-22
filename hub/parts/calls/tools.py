from ...part import ACT, MONEY, READ, Tool


THEIRS = "a phone call"


def follow_does(arguments):
    return ACT if arguments.get("do") == "hang up" else READ


TOOLS = (
    Tool(name="call_make", run=".tool:make", label="a phone call", private=True, locked=False, loaded=0, busy="starting a phone call", does=MONEY, card=".asking:card", order=930),
    Tool(name="call_follow", run=".tool:follow", label="a phone call", private=True, locked=False, loaded=0, busy="looking at a phone call", does=follow_does, brings=THEIRS, order=931),
)
