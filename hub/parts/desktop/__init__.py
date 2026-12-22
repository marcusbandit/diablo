from ...part import Loop, Part, role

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
)
