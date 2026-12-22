"""The usage log summed per day, so a report over months reads only today's calls (#916).

A day that is over does not change, so its sums are kept in memory once worked out, one row per service
and model. A call logged late, by this process or another, has a new id and an old time: its day is
summed again. Nothing is stored, and forget() starts over after rows were taken out or the file changed.
"""

import datetime
import threading

FIELDS = ("calls", "units", "tokens_in", "tokens_out", "cost", "priced", "failed", "units_ok", "unpriced", "unpriced_at")
SUMS = (
    "COUNT(*), SUM(units), SUM(tokens_in), SUM(tokens_out), SUM(cost), COUNT(cost), SUM(1 - ok), SUM(units * ok),"
    " SUM(ok = 1 AND cost IS NULL), MAX(CASE WHEN ok = 1 AND cost IS NULL THEN ts END)"
)

_guard = threading.Lock()
_days = {}
_seen = None
_first = None


def forget():
    global _seen, _first
    with _guard:
        _days.clear()
        _seen = _first = None


def rows(conn, since, until=None):
    """(day, service, model, *FIELDS) of the calls from since up to until, for every day that has any."""
    with _guard:
        first, last = conn.execute(
            "SELECT (SELECT MIN(ts) FROM usage_calls), (SELECT MAX(ts) FROM usage_calls)").fetchone()
        if first is None:
            return []
        _drop_changed(conn, first)
        at = max(first, since)
        end = last if until is None else min(last, until)
        today = _midnight(datetime.date.today())
        found = []
        while at is not None and at <= end:
            day = datetime.date.fromtimestamp(at)
            begin, after = _midnight(day), _midnight(day + datetime.timedelta(days=1))
            whole = begin >= since and (until is None or after <= until) and after <= today
            if not whole:
                part = _sums(conn, max(begin, since), after if until is None else min(after, until))
            elif day in _days:
                part = _days[day]
            else:
                part = _days[day] = _sums(conn, begin, after)
            found += [(day.isoformat(), *row) for row in part]
            at = after if part else conn.execute("SELECT MIN(ts) FROM usage_calls WHERE ts >= ?", (after,)).fetchone()[0]
    return found


def merged(found, key):
    """The rows added up by key(row), as {key: {field: value}} in the order of the keys, which are tuples."""
    out = {}
    for row in found:
        name, values = key(row), row[3:]
        out[name] = tuple(map(_add, out[name][:-1], values)) + (_most(out[name][-1], values[-1]),) if name in out else values
    return {name: dict(zip(FIELDS, out[name])) for name in sorted(out, key=lambda name: [each or "" for each in name])}


def _add(one, other):
    return other if one is None else one if other is None else one + other


def _most(one, other):
    return other if one is None else one if other is None else max(one, other)


def _midnight(day):
    return datetime.datetime(day.year, day.month, day.day).timestamp()


def _sums(conn, start, end):
    return [tuple(row) for row in conn.execute(
        f"SELECT service, model, {SUMS} FROM usage_calls WHERE ts >= ? AND ts < ? GROUP BY 1, 2", (start, end))]


def _drop_changed(conn, first):
    """Forgets the days that calls logged since the last look belong to, and all of them once old calls are gone."""
    global _seen, _first
    newest = conn.execute("SELECT MAX(id) FROM usage_calls").fetchone()[0]
    if _seen is not None and (newest < _seen or first > _first):
        _days.clear()
    elif _seen is not None:
        for (ts,) in conn.execute("SELECT ts FROM usage_calls WHERE id > ?", (_seen,)):
            _days.pop(datetime.date.fromtimestamp(ts), None)
    _seen, _first = newest, first
