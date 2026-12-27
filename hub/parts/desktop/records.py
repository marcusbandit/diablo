"""What his desk knows of his day: when he got up, and what he answered to a check-in (the "day records" hook)."""

from . import checkins

TAKEN = "said that he had taken his creatine today"


def since(start, until):
    state = checkins.load()
    woke = checkins.woke_at(state.get("active"), checkins.config(), until)
    out = [{"at": woke, "what": "got up"}] if woke else []
    out += [{"at": at, "what": "said he had eaten"} for at in (state.get("meal") or {}).get("yeses") or ()]
    out += [{"at": each["at"], "what": TAKEN} for each in checkins.creatine_log((until - start) / 86400 + 1, until)
            if each.get("answer") == "yes" and each.get("source") != "meal"]
    return [each for each in out if start <= float(each["at"]) <= until]
