"""What the Skills page says when a skill may not be saved, by the code of hub/skillbook.py's refusal."""

REFUSED = {
    "name": "Give it a name with at least two letters.",
    "description": "Say when he should use it.",
    "description_long": "Say when he should use it in fewer words.",
    "steps": "Write what he should do.",
    "large": "That is too long. Keep it under 8 KB.",
    "secret": "That looks like a password or a key. Write where it is kept instead.",
    "rules": "A skill cannot change who he is or turn off a safety rule.",
    "runs": "A skill cannot run a command by itself. Write the command as a step.",
    "shipped": "He came with this skill, so it cannot be changed.",
    "taken": "There is already a skill with that name.",
    "missing": "That skill is gone.",
    "changed": "He changed this skill while you were editing. Open it again.",
}
