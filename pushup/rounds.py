"""The day's moves: one from each family on the list, the variant he did least recently.

Push-ups, dips, rows, legs and core have their turn every day, and which move of the family it is
rotates. The other families come about every other day. Everything is worked out from the log, so a
restart carries on where the day was and a missed day skips nothing. A family has had its turn once a
set of it has reps in it, from a card or logged by hand, but a move off the list only counts when its name
says which family it is; one that was skipped, swapped away or lost is
still owed and comes back later the same day."""

import datetime as dt
import math
import re

import catalog

REGION = {"push": "upper", "pull": "upper", "core": "core", "legs": "legs"}
DAILY = {
    "push-ups": ("push-ups", "wide push-ups", "diamond push-ups", "incline push-ups", "decline push-ups", "pike push-ups",
                 "pseudo planche push-ups", "knee push-ups", "archer push-ups", "handstand push-ups", "bench press",
                 "dumbbell bench press", "incline bench press", "overhead press", "dumbbell shoulder press"),
    "dips": ("dips", "chair dips", "assisted dips"),
    "rows": ("inverted rows", "wide inverted rows", "scapular rows", "pull-ups", "chin-ups", "assisted pull-ups",
             "negative pull-ups", "scapular pull-ups", "dead hang", "dumbbell rows", "barbell rows", "seated cable rows",
             "lat pulldowns"),
    "legs": ("squats", "lunges", "reverse lunges", "walking lunges", "bulgarian split squats", "step-ups", "glute bridges",
             "wall sit", "cossack squats", "squat jumps", "pistol squats", "goblet squats", "back squats", "front squats",
             "deadlifts", "romanian deadlifts", "hip thrusts", "leg press", "leg extensions", "leg curls", "nordic curls",
             "box jumps", "kettlebell swings"),
    "core": ("dip bar knee raises", "plank", "hollow hold", "reverse crunches", "sit-ups", "crunches", "side plank", "dead bugs", "flutter kicks",
             "hollow rocks", "v-ups", "supermen", "bird dogs", "bicycle crunches", "russian twists", "compression hold",
             "L-sit", "seated pike ups", "hanging knee raises", "hanging leg raises", "ab wheel rollouts",
             "dragon flag negatives", "lying leg raises"),
}
SOMETIMES = {
    "calves": ("calf raises", "pogo hops"),
    "planche": ("planche lean", "frog stand", "tuck planche", "handstand hold"),
    "lever": ("tuck front lever",),
    "arms": ("biceps curls", "hammer curls", "triceps extensions", "triceps pushdowns", "skull crushers", "lateral raises",
             "front raises", "face pulls", "chest flyes", "shrugs"),
    "cardio": ("jumping jacks", "burpees", "mountain climbers", "high knees", "jump rope"),
}
FAMILY = {name: key for key, names in {**DAILY, **SOMETIMES}.items() for name in names}
SOUNDS_LIKE = (("planche", r"planche|handstand|frog"), ("lever", r"lever"), ("dips", r"\bdips?\b"), ("calves", r"cal(f|ves)"),
               ("legs", r"squat|lunge|deadlift|step-?up|bridge|\b(leg|hamstring|nordic) curl"),
               ("rows", r"\brows?\b|pull-?(ups?|downs?)|chin-?ups?"),
               ("push-ups", r"push-?ups?|press-?ups?|bench|overhead press|shoulder press"), ("arms", r"\bcurls?\b|triceps|lateral raise"),
               ("cardio", r"\bhops?\b|\bjump|burpee|\bjacks?\b|sprint"))
BY_GROUP = {"push": "push-ups", "pull": "rows", "core": "core", "legs": "legs"}
OFFERED = ("done", "skip", "pass", "lost", "manual")
FIRST = ("push-ups", "dips")
DAY_ROLL = 7
LONG_AGO = 14
OVERDUE = 3
FOCUS_MOVES = 5


def group(name):
    return catalog.hurt_part(name) or "legs"


def region(name):
    return REGION[group(name)]


def known_family(name):
    """The family the catalog or the move's own name puts it in, None when neither says."""
    return FAMILY.get(name) or next((key for key, like in SOUNDS_LIKE if re.search(like, name.lower())), None)


def family(name):
    """The family a move takes turns in. One nothing places goes by the body area it works."""
    return known_family(name) or BY_GROUP[group(name)]


def plain_first(names):
    """A family's moves with the plain ones first, the ones the catalog has no place for last."""
    at = {name: i for i, name in enumerate(FAMILY)}
    return sorted(names, key=lambda name: at.get(name, len(at)))


def families(names):
    out = {key: [] for key in (*DAILY, *SOMETIMES)}
    for name in names:
        out[family(name)].append(name)
    return {key: plain_first(dict.fromkeys(mine)) for key, mine in out.items() if mine}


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
        if catalog.did(e) > 0 and not catalog.is_stretch(catalog.exercise_of(e)):
            on = day_of(e["ts"])
            name = catalog.exercise_of(e)
            if on < day and on > out.get(name, dt.date.min):
                out[name] = on
    return out


class Round:
    """One day: `plan` is its moves, `done` the ones that had their turn, `owed` what is still to come in order.
    A day with a narrower focus has few families, so `least` lets it take more than one move from each."""

    def __init__(self, cfg, pool, entries, now, day_of, liking=None, least=1):
        self.pool = list(dict.fromkeys(pool))
        self.day = day_of(now)
        self.had = offers(entries, self.day, day_of)
        listed = {*self.pool, *cfg.get("exercises", ())}
        self.did = [name for name in dict.fromkeys(name for name, did, _ in self.had if did) if name in listed or known_family(name)]
        self.before = {name: on for name, on in last_days(entries, self.day, day_of).items() if name in listed or known_family(name)}
        self.liking = liking or (lambda name: 1)
        self.families = families(self.pool)
        self.mine = {family(name) for name in listed}
        self.seen = {name: i for i, (name, _, _) in enumerate(self.had)}
        self.refused = {name: i for i, (name, _, key) in enumerate(self.had) if key is None}
        self.first = list(dict.fromkeys(family(name) for name in cfg.get("first", FIRST)))
        picked = {key: self.picks(key, count) for key, count in self.turns(least).items()}
        self.done = [name for names, _ in picked.values() for name in names]
        self.owed = self.in_turn([name for _, names in picked.values() for name in names])
        self.plan = [*self.done, *self.owed]
        self.extra = not self.owed

    def age(self, name):
        on = self.before.get(name)
        return min((self.day - on).days, LONG_AGO) if on else LONG_AGO

    def family_age(self, key):
        return min((self.age(name) for name in self.before if family(name) == key), default=LONG_AGO)

    def did_of(self, key):
        return [name for name in self.did if family(name) == key]

    def turns(self, least):
        """How many moves each family gets today: one of every daily family, and of the others the longest waiting
        half, none of them two days running. One he had today counts even when it can't come up any more."""
        others = [key for key in SOMETIMES if key in self.mine]
        had = [key for key in (*DAILY, *SOMETIMES) if key in self.mine and self.did_of(key)]
        due = sorted((key for key in others if key in self.families and key not in had and self.family_age(key) >= 2), key=lambda key: -self.family_age(key))
        room = max(0, math.ceil(len(others) / 2) - len([key for key in others if key in had]))
        count = {key: 1 for key in self.families if key in DAILY or key in had or key in due[:room]} or {key: 1 for key in self.families}
        while sum(count.values()) < least:
            more = [key for key in count if count[key] < len(self.families[key])]
            if not more:
                break
            count[min(more, key=count.get)] += 1
        return {**dict.fromkeys(had, 1), **count}

    def variants(self, key):
        """A family's moves, the one whose turn it is first: the longest since he did it, where a day counts double
        for the plain one. One he swapped away today goes behind the others."""
        names = self.families.get(key, [])
        return sorted(names, key=lambda name: (self.refused.get(name, -1), -self.age(name) * (2 if name == names[0] else 1),
                                               self.before.get(name, dt.date.min), names.index(name)))

    def picks(self, key, count):
        """What the family has had today and what it still owes, count moves together."""
        had = self.did_of(key)[:count]
        return had, [name for name in self.variants(key) if name not in had][:count - len(had)]

    def rank(self, name, last, seen):
        groups, key = {group(n) for n in last}, family(name)
        early = self.first.index(key) if key in self.first and not any(family(n) == key for n in seen) else len(self.first)
        waited = self.family_age(key) / (1 if key in DAILY else 2)
        return (group(name) in groups, early > 0, waited < OVERDUE, early, -waited, region(name) in {REGION[g] for g in groups},
                max((i for n, i in seen.items() if region(n) == region(name)), default=-1), seen.get(name, -1),
                key not in DAILY, -self.liking(name))

    def in_turn(self, names):
        """These moves in the order the day's cards bring them, each away from the body area of the one before."""
        out, left, seen = [], list(names), dict(self.seen)
        groups = last_groups(self.had)
        last = [name for name, _, key in self.had if key is not None and group(name) in groups]
        while left:
            best = min(left, key=lambda name: self.rank(name, last, seen))
            left.remove(best)
            out.append(best)
            last, seen[best] = [best], len(self.had) + len(out)
        return out

    def order(self):
        """Every move in the order the card offers them: what today still owes, the day's own moves again once nothing
        is owed, then the rest of the list, what he did today last."""
        again = [name for name in self.done if name in self.pool and family(name) in DAILY] or [n for n in self.done if n in self.pool]
        lead = self.owed or self.in_turn(again)
        rest = [name for name in self.pool if name not in lead]
        return [*lead, *sorted(rest, key=lambda name: (name in self.did, -self.age(name)))]
