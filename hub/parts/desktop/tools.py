import re

from ...part import ACT, READ, Tool

REACHES_OUT = re.compile(r"//|\\|&(?!(?:amp|lt|gt|quot|nbsp|middot|times|deg|hellip|euro|pound|copy);|\s)|<\s*/?(?!(?:html|head|body|style|title|div|span|p|h[1-6]|ul|ol|li|dl|dt|dd|table|thead|tbody|tfoot|tr|td|th|caption"
                         r"|b|i|em|strong|small|mark|s|u|sub|sup|br|hr|pre|code|kbd|section|article|header|footer|main|figure|figcaption|time|blockquote|svg|g|path|circle|ellipse|rect|line|polyline|polygon|text|tspan|defs"
                         r"|lineargradient|radialgradient|stop)[\s/>])[a-z!?]|\b(?:src|srcset|href|poster|background|action|formaction|data|ping|content|http-equiv)\s*=|\bon[a-z]+\s*=|script:|https?:|ftp:|wss?:"
                         r"|@import|url|image-set|image\(|cross-fade|\bsrc\(", re.I)


def drawn(arguments):
    """A page with a script or an address in it could send away what the turn has read. A plain one only shows something."""
    return ACT if REACHES_OUT.search(str(arguments.get("html") or "")) else READ


def runs_nothing(arguments):
    """No command with an Execute button goes up while the screen is locked, to wait there for a click once it is not."""
    blocks = arguments.get("code")
    return not any(isinstance(block, dict) and block.get("run") for block in blocks) if isinstance(blocks, list) else not blocks


TOOLS = (
    Tool(name="start_task", does=ACT, run=".raphael:start_task", label="start task", private=False, locked=False, loaded=0, brain="api", order=42),
    Tool(name="show_on_screen", does=drawn, run=".screentools:show_on_screen", label="show on screen", private=False, locked=runs_nothing, loaded=0,
         brain="session", desk=("overlay",), order=860),
    Tool(name="open_settings", does=READ, run=".screentools:open_settings", label="open settings", private=False, locked=True, loaded=0,
         brain="session", desk=("overlay",), order=870),
    Tool(name="calendar_show", does=READ, run=".screentools:calendar_show", label="his calendar", private=True, locked=False, loaded=0,
         brain="session", desk=("overlay",), order=880),
    Tool(name="keep_sound_up", does=ACT, run=".screentools:keep_sound_up", label="keep sound up", private=False, locked=True, loaded=0,
         brain="session", desk=("mixer",), order=890),
    Tool(name="focus_window", does=ACT, run=".desktools:window_tool", label="your desktop", private=False, locked=False, loaded=0, brain="session",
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
    Tool(name="act_on_desktop", does=ACT, run=".desktools:hands", label="act on desktop", private=False, locked=False, loaded=0, brain="session",
         desk=("windows", "input"), order=1100),
    Tool(name="computer_audit", does=READ, run=".desktools:hands", label="computer audit", private=False, locked=False, loaded=0, brain="session",
         desk=("input",), order=1110),
    Tool(name="point_on_screen", does=READ, run=".screentools:point_on_screen", label="point on screen", private=False, locked=False, loaded=0,
         brain="session", desk=("overlay",), order=1120),
    Tool(name="draw_diagram", does=READ, run=".screentools:draw_diagram", label="draw diagram", private=False, locked=False, loaded=0,
         brain="session", desk=("overlay",), order=1130),
    Tool(name="show_timeline", does=READ, run=".screentools:show_timeline", label="show timeline", private=False, locked=False, loaded=0,
         brain="session", desk=("overlay",), order=1140),
    Tool(name="on_screen", does=READ, run=".screentools:on_screen", label="on screen", private=False, locked=True, loaded=0, brain="session",
         desk=("overlay",), order=1150),
)
