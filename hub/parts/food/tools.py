from ... import reading
from ...part import ACT, READ, Tool


def sized(arguments):
    url = str(arguments.get("image_url") or "").strip()
    return READ if not url or reading.address(url) else ACT


TOOLS = (
    Tool(name="food_delivery_options", does=READ, run=".food:call", label="Uber Eats", private=False, locked=True, loaded=0, order=350),
    Tool(name="pizza_size", does=sized, fetches=lambda arguments: sized(arguments) == ACT, run=".food:call", label="Uber Eats", private=False, locked=True, loaded=0, order=360),
)
