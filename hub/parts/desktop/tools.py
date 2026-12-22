from ...part import Tool


def runs_nothing(arguments):
    """No command with an Execute button goes up while the screen is locked, to wait there for a click once it is not."""
    blocks = arguments.get("code")
    return not any(isinstance(block, dict) and block.get("run") for block in blocks) if isinstance(blocks, list) else not blocks


TOOLS = (
    Tool(name="start_task", run="...agent:start_task", label="start task", private=False, locked=False, loaded=0, brain="api", order=42),
    Tool(name="show_on_screen", run="...mcp_server:show_on_screen", label="show on screen", private=False, locked=runs_nothing, loaded=0,
         brain="session", order=860),
    Tool(name="open_settings", run="...mcp_server:open_settings", label="open settings", private=False, locked=True, loaded=0,
         brain="session", order=870),
    Tool(name="calendar_show", run="...mcp_server:calendar_show", label="his calendar", private=True, locked=False, loaded=0,
         brain="session", order=880),
    Tool(name="keep_sound_up", run="...mcp_server:keep_sound_up", label="keep sound up", private=False, locked=True, loaded=0,
         brain="session", order=890),
    Tool(name="focus_window", run="...mcp_server:window_tool", label="your desktop", private=False, locked=False, loaded=0, brain="session",
         order=920),
    Tool(name="desk_call", run="...mcp_server:desk_call", label="desk call", private=False, locked=False, loaded=0, brain="session",
         order=930),
    Tool(name="play_at_desk", run="...mcp_server:play_at_desk", label="play at desk", private=False, locked=False, loaded=0,
         brain="session", order=940),
    Tool(name="review_wake_clips", run="...mcp_server:review_wake_clips", label="review wake clips", private=False, locked=False, loaded=0,
         brain="session", order=950),
    Tool(name="stage_window", run="...mcp_server:window_tool", label="your desktop", private=False, locked=False, loaded=0, brain="session",
         order=960),
    Tool(name="desktop_front", run="...mcp_server:hands", label="desktop front", private=False, locked=False, loaded=0, brain="session",
         order=1070),
    Tool(name="read_window", run="...mcp_server:hands", label="read window", private=False, locked=False, loaded=0, brain="session",
         order=1080),
    Tool(name="find_on_screen", run="...mcp_server:hands", label="find on screen", private=False, locked=False, loaded=0, brain="session",
         order=1090),
    Tool(name="act_on_desktop", run="...mcp_server:hands", label="act on desktop", private=False, locked=False, loaded=0, brain="session",
         order=1100),
    Tool(name="computer_audit", run="...mcp_server:hands", label="computer audit", private=False, locked=False, loaded=0, brain="session",
         order=1110),
    Tool(name="point_on_screen", run="...mcp_server:point_on_screen", label="point on screen", private=False, locked=False, loaded=0,
         brain="session", order=1120),
    Tool(name="draw_diagram", run="...mcp_server:draw_diagram", label="draw diagram", private=False, locked=False, loaded=0,
         brain="session", order=1130),
    Tool(name="show_timeline", run="...mcp_server:show_timeline", label="show timeline", private=False, locked=False, loaded=0,
         brain="session", order=1140),
    Tool(name="on_screen", run="...mcp_server:on_screen", label="on screen", private=False, locked=True, loaded=0, brain="session",
         order=1150),
)
