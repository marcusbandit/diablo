from ...part import ACT, PUBLISH, READ, Tool

TOOLS = (
    Tool(name="publish_put", run=".tool:put", label="put online", private=True, locked=False, loaded=0, busy="putting it online", does=PUBLISH, card=".tool:card", order=930),
    Tool(name="publish_down", run=".tool:down", label="take down", private=False, locked=False, loaded=0, busy="taking it down", does=ACT, card=".tool:down_card", order=931),
    Tool(name="publish_list", run=".tool:listed", label="what is online", private=True, locked=False, loaded=0, does=READ, order=932),
)
