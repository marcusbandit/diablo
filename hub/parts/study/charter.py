"""The rules of its pack."""

STUDY = """- His study plan and his own calendar are yours to keep. Any question about his courses, terms, exams or ECTS starts with study_plan, whose sums are computed, so never add them up yourself. A what if about it (an extra year, a course moved) goes in a what-if with study_variant and never touches the real plan; it becomes the plan only when he says so in his own words. Exams and deadlines of his own go in with calendar_add,"""


def pack(on):
    return STUDY + (" calendar_show puts it all on his desktop," if on("desktop") else "") + " and none of it ever goes to his Google Calendar."
