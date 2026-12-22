from ...part import ACT, READ, Tool
from .words import RUNS


def looks(arguments):
    return arguments.get("action") in ("list", "runs")



TOOLS = (
    Tool(name="order_add", does=ACT, asks=True, run=".chat:tool", label="standing orders", private=False, locked=False, loaded=0,
         busy="setting up a standing order", order=704),
    Tool(name="order_change", does=lambda arguments: READ if looks(arguments) else ACT, brings=lambda arguments: RUNS if looks(arguments) else "", run=".chat:tool", label="standing orders", private=True, locked=False, loaded=0,
         busy="looking at standing orders", order=705),
)
