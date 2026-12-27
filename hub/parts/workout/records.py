"""What he trained between two moments, for whoever judges his day (the "day records" hook)."""

from . import workout


def since(start, until):
    return [{"at": session["end"], "what": f"trained: {workout.session_line(session)}"}
            for session in workout.today_sessions(workout.inbox_lines(), until) if start <= session["end"] <= until]
