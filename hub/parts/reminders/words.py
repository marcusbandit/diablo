"""What he reads about scheduled work: the card in chat, the ideas, and why a run did not happen."""

HISTORY = "History only"
WHY = {
    "overtaken": "a later run took its place",
    "still_going": "the run before it was still going",
    "cut_off": "the hub stopped before it was done",
    "unreached": "the model could not be reached",
    "too_late": "it was too late",
    "paused": "the schedule was paused",
    "deleted": "the schedule was deleted",
    "off": "standing orders are switched off",
    "no_answer": "Diablo gave no answer",
}
CARD = {
    "header": "Schedule",
    "question_new": "Shall I put \"{title}\" on the schedule?",
    "question_change": "Shall I change \"{title}\" on the schedule?",
    "yes_new": "Yes, put it on the schedule",
    "yes_change": "Yes, change the schedule",
    "no": "No, leave the schedule as it is",
    "field_task": "Task",
    "field_message": "Message",
    "field_remind": "Reminder",
    "field_when": "When",
    "field_next": "First run",
    "field_model": "Model",
    "field_answer": "Answer",
    "field_notify": "Phone",
    "notify": "Notify my phone",
    "whole": "All of it",
    "done_new": "I have put it on the schedule: {title}, {when}.",
    "done_change": "I have changed the schedule: {title}, {when}.",
    "changed_since": "This schedule has changed since, so I have left it as it is.",
    "left": "Very well, I will leave it as it is.",
}
IDEAS = {
    "brief": {"title": "Morning brief",
        "text": "Look over my calendar, reminders and open tasks for today. Give me a short summary of what is coming up and anything that needs my attention first."},
    "mail": {"title": "Mail round-up",
        "text": "Go through the mail that arrived since yesterday. List the messages that need a reply from me and flag anything urgent."},
    "workout": {"title": "Workout check",
        "text": "Check my workouts this week against my plan. Tell me which sessions are left and which days fit my calendar."},
    "groceries": {"title": "Shopping list",
        "text": "Compare my shopping list with what I ate this week. Suggest anything missing that I should buy."},
    "week": {"title": "Week ahead",
        "text": "Look at next week in my calendar and reminders. List what is coming up and flag anything I need to prepare in advance."},
}
