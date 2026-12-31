from ... import reading
from ...part import ACT, READ, Tool


def opens_addresses(card):
    """Whether the card has a page with a script or an address in it, or such markup in its words. A plain one only shows something."""
    return reading.reaches_out(card.get("html")) or reading.marked_up({**card, "html": "", "code": plain_code(card.get("code"))})


def plain_code(blocks):
    """The code blocks without the code itself, which is drawn letter by letter."""
    return [{**block, "code": ""} if isinstance(block, dict) and isinstance(block.get("code"), str) else block for block in blocks] if isinstance(blocks, list) \
        else "" if isinstance(blocks, str) else blocks


def drawn(arguments):
    return ACT if opens_addresses(arguments) else READ


def drawn_words(arguments):
    return ACT if reading.marked_up(arguments) else READ


def runs_nothing(arguments):
    """No command with an Execute button goes up while the screen is locked, to wait there for a click once it is not."""
    blocks = arguments.get("code")
    return not any(isinstance(block, dict) and block.get("run") for block in blocks) if isinstance(blocks, list) else not blocks


def put_up_again(arguments):
    """The card this call of on_screen draws: the new source of an edit, or the one kept under its number."""
    action = str(arguments.get("action") or "list")
    if action == "edit":
        source = arguments.get("source")
        return source if isinstance(source, dict) else {}
    if action != "show":
        return {}
    from . import onscreen

    return onscreen.kept_card(arguments.get("id"))


def redrawn(arguments):
    return ACT if opens_addresses(put_up_again(arguments)) else READ


def redraws_nothing_to_run(arguments):
    try:
        return runs_nothing(put_up_again(arguments))
    except Exception:
        return False


TOOLS = (
    Tool(name="start_task", does=ACT, run=".raphael:start_task", label="start task", private=False, locked=False, loaded=0, brain="api", order=42),
    Tool(name="show_on_screen", does=drawn, fetches=opens_addresses, run=".screentools:show_on_screen", label="show on screen", private=False, locked=runs_nothing, loaded=0,
         brain="session", desk=("overlay",), order=860),
    Tool(name="open_settings", does=READ, run=".screentools:open_settings", label="open settings", private=False, locked=True, loaded=0,
         brain="session", desk=("overlay",), order=870),
    Tool(name="calendar_show", does=READ, run=".screentools:calendar_show", label="his calendar", private=True, locked=False, loaded=0,
         brain="session", desk=("overlay",), order=880),
    Tool(name="keep_sound_up", does=ACT, run=".screentools:keep_sound_up", label="keep sound up", private=False, locked=True, loaded=0,
         brain="session", desk=("mixer",), order=890),
    Tool(name="focus_window", does=ACT, calm=True, run=".desktools:window_tool", label="your desktop", private=False, locked=False, loaded=0, brain="session",
         desk=("windows", "input"), order=920),
    Tool(name="desk_call", does=ACT, run=".desktools:desk_call", label="desk call", private=False, locked=False, loaded=0, brain="session",
         desk=("audio",), order=930),
    Tool(name="play_at_desk", does=READ, run=".desktools:play_at_desk", label="play at desk", private=False, locked=False, loaded=0,
         brain="session", desk=("audio",), order=940),
    Tool(name="review_wake_clips", does=ACT, run=".desktools:review_wake_clips", label="review wake clips", private=False, locked=False, loaded=0,
         brain="session", desk=("audio",), order=950),
    Tool(name="stage_window", does=ACT, run=".desktools:window_tool", label="your desktop", private=False, locked=False, loaded=0, brain="session",
         desk=("windows", "input"), order=960),
    Tool(name="desktop_front", does=READ, run=".desktools:hands", label="desktop front", private=False, locked=False, loaded=0, brain="session",
         desk=("windows",), order=1070),
    Tool(name="read_window", does=READ, brings="a window on your desk", run=".desktools:hands", label="read window", private=False, locked=False, loaded=0, brain="session",
         desk=("windows",), order=1080),
    Tool(name="find_on_screen", does=READ, run=".desktools:hands", label="find on screen", private=False, locked=False, loaded=0, brain="session",
         desk=("capture", "ocr"), order=1090),
    Tool(name="act_on_desktop", does=ACT, job="steps", run=".desktools:hands", label="act on desktop", private=False, locked=False, loaded=0, brain="session",
         desk=("windows", "input"), order=1100),
    Tool(name="computer_audit", does=READ, run=".desktools:hands", label="computer audit", private=False, locked=False, loaded=0, brain="session",
         desk=("input",), order=1110),
    Tool(name="point_on_screen", does=drawn_words, fetches=reading.marked_up, run=".screentools:point_on_screen", label="point on screen", private=False, locked=False, loaded=0,
         brain="session", desk=("overlay",), order=1120),
    Tool(name="draw_diagram", does=drawn_words, fetches=reading.marked_up, run=".screentools:draw_diagram", label="draw diagram", private=False, locked=False, loaded=0,
         brain="session", desk=("overlay",), order=1130),
    Tool(name="show_timeline", does=drawn_words, fetches=reading.marked_up, run=".screentools:show_timeline", label="show timeline", private=False, locked=False, loaded=0,
         brain="session", desk=("overlay",), order=1140),
    Tool(name="on_screen", does=redrawn, fetches=lambda arguments: opens_addresses(put_up_again(arguments)), run=".screentools:on_screen",
         label="on screen", private=False, locked=redraws_nothing_to_run, loaded=0, brain="session",
         desk=("overlay",), order=1150),
)
