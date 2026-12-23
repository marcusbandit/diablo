from ...part import ACT, READ, WORDS, Tool


def not_a_task(arguments):
    """A reminder may be set while the screen is locked, but not one that runs as a task: that turn starts later with no lock on it."""
    return not arguments.get("task")


TOOLS = (
    Tool(name="add_reminder", does=ACT, run=".reminders:call", label="reminders", private=False, locked=not_a_task, loaded=7,
         busy="setting a reminder", refreshes="reminders", guests=WORDS, order=670),
    Tool(name="list_reminders", does=READ, looks=True, run=".reminders:call", label="reminders", private=True, locked=True, loaded=8,
         busy="checking reminders", order=680),
    Tool(name="update_reminder", does=ACT, run=".reminders:call", label="reminders", private=False, locked=False, loaded=0,
         busy="changing a reminder", refreshes="reminders", order=690),
    Tool(name="cancel_reminder", does=ACT, run=".reminders:call", label="reminders", private=False, locked=False, loaded=0,
         busy="cancelling a reminder", refreshes="reminders", order=700),
    Tool(name="schedule_work", does=ACT, asks=True, run=".scheduling:tool", label="schedules", private=False, locked=False, loaded=0,
         busy="scheduling", order=701),
    Tool(name="list_schedules", does=READ, looks=True, run=".scheduling:tool", label="schedules", private=True, locked=True, loaded=0,
         busy="checking schedules", order=702),
    Tool(name="change_schedule", does=ACT, run=".scheduling:tool", label="schedules", private=False, locked=False, loaded=0,
         busy="changing a schedule", order=703),
)
