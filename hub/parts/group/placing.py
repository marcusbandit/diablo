"""Who answers a line of his that names nobody: the one best placed for it."""

from ... import jev, personas

SURE = 0.45
WAIT_S = 2.5


def best(text, members, last=""):
    """Jev picks by what each is good at. Without him the kind of line decides, then who answered last, then the first."""
    ids = {f"m{number}": member for number, member in enumerate(members)}
    asked = {"who": {"type": "choice", "instructions": "Which assistant is best placed to answer the new line",
                     "criteria": {key: f"{member.name}: {member.good_at}"[:300] for key, member in ids.items()}}}
    before = next((each.name for each in members if each.id == last), "")
    state = (f"The assistant who answered last: {before}\n" if before else "") + f"New line: {text[:1500]}"
    picked = jev.sure(jev.choose(state, asked, timeout=WAIT_S, origin="group"), "who", SURE)
    if picked in ids:
        return ids[picked]
    return next((each for wanted in (personas.kind(text), last) for each in members if wanted and each.id == wanted), members[0])
