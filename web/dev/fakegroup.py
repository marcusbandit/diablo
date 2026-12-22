"""The assistants of the group room in the fake hub. Each has a canned answer, and Diablo asks Milim when dinner comes up."""

import asyncio
import time
import types

SAID = {
    "diablo": "Your Sunday is free. The garden club opens at 10, and the train back leaves at 16:12.",
    "milim": "I would go to the lake and bring sandwiches!",
}


def ready(pace=1.0):
    from hub import brains, personas, questions
    from hub.parts.group import turns

    async def side(conv, text, images, on_step, persona=None, key=None, **more):
        who, line = personas.of(persona), text.rsplit("\n", 1)[-1].lower()
        await asyncio.sleep(0.8 * pace)
        await on_step("reminders_list" if who == "milim" else "calendar_list")
        await asyncio.sleep(1.6 * pace)
        if "which one do you mean" in line or line.startswith("desk lamp"):
            return brains.Turn(text="The desk lamp is on.", backend="claude")
        if "lamp" in line:
            questions.ask(conv, {"header": "Lamp", "question": "Which one do you mean?", "options": ["Desk lamp", "Shelf strip"]}, turn=key, persona=who)
            return brains.Turn(text="There are two.", backend="claude")
        if line.startswith("[answer to question"):
            return brains.Turn(text="Done.", backend="claude")
        if "dinner" in line:
            said = "Pasta with spinach. The spinach has to go today." if who == "milim" else "@Milim, what is there for dinner?"
            return brains.Turn(text=said, backend="claude")
        return brains.Turn(text=SAID[who], backend="claude")

    def ask(system, prompt, *more):
        time.sleep(1.5 * pace)
        return {"reply": "The 9:04 gets you there before it opens. Take a **raincoat**, and leave the big bag at home."}

    brains.run_side = side
    turns.think = types.SimpleNamespace(ask=ask)
