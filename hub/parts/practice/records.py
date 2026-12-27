"""When he practised between two moments, for whoever judges his day (the "day records" hook)."""

from . import language, store

LATELY = 10


def since(start, until):
    return [{"at": row["ended"], "what": f"finished a practice session, {language.active().name}"}
            for row in store.coach_sessions(LATELY) if row["ended"] and start <= row["ended"] <= until]
