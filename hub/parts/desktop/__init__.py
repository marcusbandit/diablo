from ...part import NUMBER, TIMES, Loop, Pack, Part, Row, role
from .settings import SETTINGS
from .tools import TOOLS

PART = Part(
    id="desktop",
    title="His desk",
    order=40,
    needs=(
        role("desktop"),
    ),
    tools=TOOLS,
    charter=".charter:CHARTER",
    packs=(
        Pack(
            name="screen",
            what="showing, drawing or pointing on his desktop, where your orb sits, working its windows, keeping other sound up while you talk",
            when="the line wants something shown, drawn or pointed at on his computer screen, a window or a drawing there moved or changed, or a video or music not turned down while he talks",
            tools=(
                "show_on_screen", "point_on_screen", "draw_diagram", "show_timeline", "on_screen", "open_settings",
                "keep_sound_up", "desktop_front", "read_window", "find_on_screen", "act_on_desktop", "computer_audit",
                "focus_window", "stage_window",
            ),
            text=".charter:SCREEN",
            order=70,
        ),
        "voice",
    ),
    hooks={
        "meal asks": "...checkins:meal_asks",
        "creatine answers": "...checkins:creatine_log",
        "question": "...choices:on_question",
        "asked aloud": "...waiting:asked_aloud",
        "still to ask": "...waiting:keeps",
        "thread let go": "...waiting:let_go",
        "only an offer": "...proactive:is_mine",
        "action proactive": "...proactive:answer",
        "persona asking": "...checkins:persona_of",
        "screen event": "...onscreen:observe",
        "drawing draw_diagram": "...diagram:page",
        "at desk": "...checkins:at_desk",
        "speaking up": "...proactive:config",
        "asking him": "...proactive:waiting_on_him",
    },
    offers={"checkins": "...checkins", "onscreen": "...onscreen"},
    loops=(Loop("proactive offers", "...proactive:run"), Loop("interviews", "...interview:run"), Loop("spoken check-ins", "...checkins:run")),
    settings=SETTINGS,
    doc="docs/presence.md",
    tables=".store:TABLES",
    routes=".routes:router",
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
