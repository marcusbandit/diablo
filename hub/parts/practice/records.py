"""When he practised between two moments, for whoever judges his day (the "day records" hook)."""

from . import daily, language, store

DAYS = 3


def since(start, until):
    name = language.active().name
    out = [{"at": row["ended"], "what": f"finished a practice session, {name}"} for row in store.coach_ended_since(start, until) if daily.finished(row)]
    return out + [{"at": row["at"], "what": f"said that he had practised {name} today"} for row in store.practice_days(DAYS)
                  if row["source"] != daily.SESSION and start <= row["at"] <= until]
