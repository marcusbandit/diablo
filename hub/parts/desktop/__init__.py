from ...part import NUMBER, TIMES, Loop, Part, Row, role

PART = Part(
    id="desktop",
    title="His desk",
    order=40,
    needs=(
        role("desktop"),
    ),
    tools=(
        "show_on_screen", "open_settings", "calendar_show", "keep_sound_up", "focus_window", "stage_window", "desk_call",
        "play_at_desk", "review_wake_clips", "desktop_front", "read_window", "find_on_screen", "act_on_desktop",
        "computer_audit", "point_on_screen", "draw_diagram", "show_timeline", "on_screen", "start_task",
    ),
    packs=("screen", "voice"),
    loops=(Loop("proactive offers"), Loop("interviews"), Loop("spoken check-ins")),
    doc="docs/presence.md",
    page=(
        Row("voice.intro", "voice", "Opening line before a long answer"),
        Row("ears.barge", "voice", "Interrupt him by talking"),
        Row("ears.silence_s", "voice", "Pause before he answers", NUMBER, low=0.5, high=10, step=0.5, unit="s"),
        Row("proactive.enabled", "speaks", "Offers help when you look stuck"),
        Row("proactive.daily_cap", "speaks", "Max help offers a day", NUMBER, low=0, high=20, step=1),
        Row("proactive.night", "speaks", "Quiet hours", TIMES),
        Row("asks.desk", "speaks", "Asks unanswered questions aloud"),
        Row("checkins.meal", "speaks", "Asks about meals"),
        Row("checkins.github", "speaks", "Tells you about GitHub"),
    ),
    keys=("lock", "asks", "origin", "proactive"),
)
