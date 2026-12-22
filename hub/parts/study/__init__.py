from ...part import Module, Pack, Part, Room
from .tools import TOOLS

PART = Part(
    id="study",
    title="Study plan and calendar",
    order=320,
    modules=(Module("calendar", ".calendar", order=70),),
    tools=TOOLS,
    packs=(
        Pack(
            name="study",
            what="his courses, ECTS and exams, the Diablo calendar",
            when="the line is about his studies: a course, a term, an exam, a grade, ECTS, what his degree still needs or taking an extra year, or names the Diablo calendar; plans for a day alone do not count",
            tools=("study_*", "calendar_add", "calendar_list", "calendar_remove", "calendar_show"),
            text=".charter:pack",
            order=60,
        ),
    ),
    rooms=(
        Room(
            id="calendar", name="Calendar", icon="calendar", accent="#7fb3d4", panels=("calendar",), position=10,
            brief=(
                "His own plans over time, first of all his study plan: read it with study_plan, change it with study_course,"
                " study_term and study_degree, keep every what if in a what-if of its own with study_variant, and put exams"
                " and deadlines in with calendar_add. Never his Google Calendar."
            ),
        ),
    ),
    used=("calendar_entries", "study_plans"),
    hooks={"calendar": ".store:calendar_entries", "calendar card": ".calendar:screen"},
    tables=".store:TABLES",
)
