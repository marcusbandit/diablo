"""The day's round: every move on the list once a day, in sessions that move around the body.

Everything is worked out from the log, so a restart carries on where the day was. A move has had
its turn today once a set of it has reps in it, from a card or logged by hand. One that was skipped,
swapped away or lost is still owed and comes back later the same day. When more moves are owed than
there are sessions left before day_ends, two or three of them from different areas share a session."""

import datetime as dt
import math

import catalog

REGION = {"push": "upper", "pull": "upper", "core": "core", "legs": "legs"}
PAIRS_WITH = {"push": "pull", "pull": "push", "core": "legs", "legs": "core"}
OFFERED = ("done", "skip", "pass", "lost", "manual")
FIRST = ("push-ups", "dips")
DAY_ROLL = 7
AT_DESK = 0.7
SESSION_TAKES = 8 * 60
SLACK = 3600
MOST_MOVES = 3


def group(name):
    return catalog.hurt_part(name) or "legs"


def region(name):
    return REGION[group(name)]


def session_key(entry):
    return entry.get("circuit") or entry.get("session_id") or entry.get("id") or entry["ts"]


def offers(entries, day, day_of):
    """What came up on a day, oldest first: (move, whether it got done, the session it was in, or
    None for a move he swapped away)."""
    out = []
    for e in entries:
        if e.get("result") not in OFFERED or day_of(e["ts"]) != day:
            continue
        did = catalog.did(e) > 0
        if e["result"] == "manual" and not did:
            continue
        out += [(name, False, None) for name in e.get("swapped") or () if not catalog.is_stretch(name)]
        if not catalog.is_stretch(catalog.exercise_of(e)):
            out.append((catalog.exercise_of(e), did, session_key(e)))
    return out


def done(entries, day, day_of):
    return {name for name, did, _ in offers(entries, day, day_of) if did}


def last_groups(had):
    key = next((k for _, _, k in reversed(had) if k is not None), None)
    return {group(name) for name, _, k in had if k is not None and k == key}


def last_days(entries, day, day_of):
    """The last day before this one each move got done."""
    out = {}
    for e in entries:
        if catalog.did(e) > 0:
            on = day_of(e["ts"])
            if on < day:
                out[catalog.exercise_of(e)] = on
    return out


def day_end(cfg, day):
    hour = int(cfg.get("day_ends", 3)) % 24
    after = day + dt.timedelta(days=1) if hour < DAY_ROLL else day
    return dt.datetime.combine(after, dt.time(hour)).timestamp()


def session_gap(cfg):
    pair = ("session_every_min", "session_every_max") if int(cfg.get("sets") or 1) > 1 else ("interval_min", "interval_max")
    return sum(float(cfg.get(key, default)) for key, default in zip(pair, (45, 60))) * 30


def sessions_left(cfg, now, day):
    """How many more sessions the day has room for: the time up to an hour before day_ends, less the
    share of it he is usually away from the desk."""
    left = day_end(cfg, day) - now
    return max(1, int(max(left - SLACK, 0) * AT_DESK // (session_gap(cfg) + SESSION_TAKES)))


class Round:
    def __init__(self, cfg, pool, entries, now, day_of, liking=None):
        self.pool = list(dict.fromkeys(pool))
        self.day = day_of(now)
        self.had = offers(entries, self.day, day_of)
        self.done = {name for name, did, _ in self.had if did}
        self.owed = [m for m in self.pool if m not in self.done]
        self.extra = not self.owed
        self.left = sessions_left(cfg, now, self.day)
        self.over = now >= day_end(cfg, self.day)
        self.last = last_groups(self.had)
        self.last_regions = {REGION[g] for g in self.last}
        self.seen = {name: i for i, (name, _, _) in enumerate(self.had)}
        self.seen_region = {region(name): i for i, (name, _, _) in enumerate(self.had)}
        self.waited = last_days(entries, self.day, day_of)
        self.first = [m for m in cfg.get("first", FIRST) if m in self.pool]
        self.liking = liking or (lambda name: 1)
        self.at = {name: i for i, name in enumerate(self.pool)}

    def clash(self, name):
        return 2 if group(name) in self.last else 1 if region(name) in self.last_regions else 0

    def turn(self, name):
        early = self.first.index(name) if name in self.first and name not in self.seen else len(self.first)
        return (early, self.seen_region.get(region(name), -1), self.seen.get(name, -1),
                self.waited.get(name, dt.date.min), -self.liking(name), self.at[name])

    def ranked(self, names):
        return sorted(names, key=lambda n: (self.clash(n), *self.turn(n)))

    def size(self):
        """How many moves the next session takes."""
        if self.extra or self.over:
            return 1
        return max(1, min(MOST_MOVES, math.ceil(len(self.owed) / self.left)))

    def partners(self, lead, without=()):
        """The moves that share the session with this lead, never one he swapped away to get to it: other areas, none from the last session
        unless the day would otherwise run out before the list does."""
        chosen = [lead]
        owed = [m for m in self.owed if m != lead and m not in without]
        while owed and len(chosen) < self.size():
            groups = {group(m) for m in chosen}
            best = min(owed, key=lambda m: (group(m) in groups, group(m) in self.last, group(m) != PAIRS_WITH[group(lead)],
                                            self.clash(m), *self.turn(m)))
            if (group(best) in groups or group(best) in self.last) and len(owed) <= 2 * (self.left - 1):
                break
            chosen.append(best)
            owed.remove(best)
        return chosen[1:]

    def order(self):
        """Every move in the order the card offers them: the lead, the others still owed, the ones
        that share the lead's session, then what is done already."""
        ranked = self.ranked(self.owed)
        late = self.partners(ranked[0]) if ranked else []
        return [m for m in ranked if m not in late] + late + self.ranked(m for m in self.pool if m in self.done)

    def session(self):
        order = self.order()
        return [order[0], *self.partners(order[0])] if order else []


def sets_each(sets, moves):
    """The sets a move gets in a session of several: three alone, two in a pair, one in a three."""
    return max(1, sets if moves <= 1 else (sets + 1) // moves)
