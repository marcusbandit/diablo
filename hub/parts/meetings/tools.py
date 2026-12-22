from ...part import ACT, READ, SPEAK, Tool

THEIRS = "an online meeting"


def follow_does(arguments):
    return ACT if arguments.get("do") in ("leave", "call off") else READ


TOOLS = (
    Tool(name="meeting_join", run=".tool:join", label="an online meeting", private=True, locked=False, loaded=0, busy="joining an online meeting", does=SPEAK, card=".asking:card", order=932),
    Tool(name="meeting_follow", run=".tool:follow", label="an online meeting", private=True, locked=False, loaded=0, busy="looking at an online meeting", does=follow_does, brings=THEIRS, order=933),
)
