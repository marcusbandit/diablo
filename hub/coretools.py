"""The tools of the core itself (hub/tools.py)."""

from .part import ACT, READ, WORDS, Tool
from .parts import PARTS

PRIVATE_OBJECTS = {"places", "place", "map", "flight"} | {card.kind for part in PARTS for card in part.cards if card.private}


def shown(arguments):
    """A card changes nothing, but a picture from an address is fetched by his app, and the address could carry away what the
    turn has read."""
    return ACT if arguments.get("kind") == "image" and arguments.get("url") else READ


def looked_up(arguments):
    from . import looking

    return looking.brings(arguments)


def personal(arguments):
    """The kinds of object that show where he goes, what he booked or who writes to him."""
    return str(arguments.get("kind") or "") in PRIVATE_OBJECTS


TOOLS = (
    Tool(name="save_fact", does=ACT, unasked=True, run=".memory:call", label="memory", private=False, locked=False, loaded=2, busy="remembering",
         guests=WORDS, order=10),
    Tool(name="recall_facts", does=READ, looks=True, run=".memory:call", label="memory", private=True, locked=True, loaded=1, busy="remembering", order=20),
    Tool(name="forget_fact", does=ACT, run=".memory:call", label="memory", private=False, locked=False, loaded=3, order=30),
    Tool(name="confirm_fact", does=ACT, run=".memory:call", label="memory", private=False, locked=False, loaded=0, order=40),
    Tool(name="run_shell", does=ACT, run=".agent:run_shell", label="the shell", private=True, locked=False, loaded=0, busy="running a command",
         brain="api", shell="here", order=41),
    Tool(name="set_speech_rate", does=ACT, run=".agent:set_speech_rate", label="set speech rate", private=False, locked=False, loaded=0, brain="api",
         order=43),
    Tool(name="set_voice", does=ACT, run=".agent:set_voice", label="set voice", private=False, locked=False, loaded=0, brain="api", order=81),
    Tool(name="emit_object", does=shown, run=".agent:emit_object", label="a card", private=personal, locked=True, loaded=0, busy="making a card",
         order=100),
    Tool(name="workspace_todo", does=ACT, run=".agent:workspace_todo", label="workspace todo", private=False, locked=False, loaded=0, order=110),
    Tool(name="frontend_read", does=READ, run=".agent:frontend_read", label="frontend read", private=False, locked=False, loaded=0, brain="api",
         order=111),
    Tool(name="frontend_edit", does=ACT, run=".agent:frontend_edit", label="frontend edit", private=False, locked=False, loaded=0, brain="api",
         order=112),
    Tool(name="now", does=READ, looks=True, run=".clock:tool", label="the clock", private=False, locked=True, loaded=15, order=180),
    Tool(name="plan_said", does=ACT, run=".planwords:call", label="his plans", private=False, locked=True, loaded=0, busy="noting that", order=185),
    Tool(name="update_task", does=ACT, run=".tasks:update_tool", label="a task card", private=False, locked=True, loaded=0, busy="updating a task",
         order=190),
    Tool(name="list_tasks", does=READ, looks=True, run=".tasks:list_tool", label="list tasks", private=False, locked=False, loaded=13, order=210),
    Tool(name="usage_summary", does=READ, run=".modules.usage:call", label="usage summary", private=False, locked=False, loaded=0, order=810),
    Tool(name="usage_set_left", does=ACT, run=".modules.usage:call", label="usage set left", private=False, locked=False, loaded=0, refreshes="usage",
         order=820),
    Tool(name="hub_look", does=READ, looks=True, run=".looking:tool", brings=looked_up, label="the hub's records", private=True, locked=False, loaded=0, busy="looking it up", order=830),
    Tool(name="ask_user", does=READ, run=".questions:ask_tool", label="ask user", private=False, locked=True, loaded=6, busy="asking you", order=840),
    Tool(name="cancel_question", does=READ, run=".questions:ask_tool", label="cancel question", private=False, locked=True, loaded=0, order=850),
    Tool(name="plain_question", does=READ, run=".gate:words_tool", label="the words he is asked in", private=False, locked=True, loaded=0, order=860),
    Tool(name="guests", does=ACT, run=".character:guests_tool", label="guests", private=False, locked=True, loaded=14, order=900),
    Tool(name="streamer_mode", does=ACT, run=".streamer:mode_tool", label="streamer mode", private=False, locked=True, loaded=0, order=910),
    Tool(name="notify", does=READ, run=".mcp_server:notify_tool", label="your app", private=False, locked=False, loaded=0, busy="messaging you",
         brain="session", order=970),
    Tool(name="pair_device", does=ACT, run=".devices:pair_tool", label="devices", private=False, locked=False, loaded=0, brain="session", order=990),
    Tool(name="list_devices", does=READ, run=".devices:list_tool", label="devices", private=False, locked=True, loaded=0, brain="session", order=1000),
    Tool(name="revoke_device", does=ACT, run=".devices:revoke_tool", label="devices", private=False, locked=False, loaded=0, brain="session",
         order=1010),
    Tool(name="restart_self", does=ACT, run=".mcp_server:restart", label="restart self", private=False, locked=False, loaded=0, brain="session",
         order=1040),
    Tool(name="thread_history", does=READ, looks=True, run=".threads:history_tool", label="thread history", private=True, locked=False, loaded=12, brain="session",
         order=1060),
    Tool(name="load_pack", does=READ, looks=True, run=".packs:tool", label="load pack", private=False, locked=True, loaded=18, brain="session", order=1160),
    Tool(name="talk_to_milim", does=ACT, run=".mcp_server:talk_to", label="talk to milim", private=False, locked=True, loaded=0, brain="session",
         persona="diablo", order=1170),
    Tool(name="talk_to_diablo", does=ACT, run=".mcp_server:talk_to", label="talk to diablo", private=False, locked=True, loaded=0, brain="session",
         persona="milim", order=1180),
    Tool(name="save_skill", does=ACT, unasked=True, run=".skillbook:call", label="his skills", private=False, locked=False, loaded=0, brain="session", order=1190),
    Tool(name="forget_skill", does=ACT, run=".skillbook:call", label="his skills", private=False, locked=False, loaded=0, brain="session",
         order=1200),
    Tool(name="list_skills", does=READ, looks=True, run=".skillbook:call", label="his skills", private=False, locked=False, loaded=0, brain="session", order=1210),
)
