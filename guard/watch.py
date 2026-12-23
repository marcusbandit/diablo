"""The decisions of the room guard, with no camera, no network and no clock of their own: docs/room-guard.md.

inside() says which of the detector's people stand in the room itself, and Watch says when the guard is
armed and when somebody came in.
"""

HOME, AWAY, UNKNOWN = "home", "away", "unknown"
COVERED = 0.7
GAP_S = 20.0
STEPS = 24


def zones(text):
    """DIABLO_GUARD_IGNORE, `name=x1,y1,x2,y2` split by ;, as {name: (x1, y1, x2, y2)} in fractions of the picture."""
    found = {}
    for piece in (text or "").split(";"):
        if not piece.strip():
            continue
        name, _, corners = piece.partition("=")
        try:
            box = tuple(float(c) for c in corners.split(","))
        except ValueError:
            box = ()
        if len(box) != 4 or not (0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1):
            raise ValueError(f"DIABLO_GUARD_IGNORE: {name.strip() or 'a zone'} needs x1,y1,x2,y2 from 0 to 1")
        found[name.strip()] = box
    return found


def covered(box, ignored):
    """How much of a box the ignored zones cover, 0 to 1, a point in two zones counting once."""
    x1, y1, x2, y2 = box
    hits = 0
    for i in range(STEPS):
        for j in range(STEPS):
            x, y = x1 + (x2 - x1) * (i + 0.5) / STEPS, y1 + (y2 - y1) * (j + 0.5) / STEPS
            hits += any(a <= x <= c and b <= y <= d for a, b, c, d in ignored)
    return hits / STEPS ** 2


def inside(people, ignored):
    """The people in the room. Someone seen through a window, or on a screen, fits inside its frame;
    someone standing in front of it reaches past the frame."""
    return [p for p in people if covered(p["box"], ignored) < COVERED]


class Watch:
    """Armed or not, and whether somebody is in the room now.

    The phone away arms it, and the phone at home disarms it. While nobody can tell where the phone is
    nothing is disarmed, and a room that has been empty for `empty_s` arms it too. One entry lasts until
    the room has been empty for `gone_s`, so one visit locks and tells once. An unlock seen during an
    entry took his password: unless his phone is away it is him, and the guard stands down until the
    room has been empty again. Time the camera could not see is never counted as an empty room.
    """

    def __init__(self, empty_s=600.0, gone_s=60.0, armed=False, entry=False):
        self.empty_s, self.gone_s = empty_s, gone_s
        self.armed, self.entry = armed, entry
        self.why = "as before the restart" if armed else "the room has not been empty long enough"
        self.where = UNKNOWN
        self.looked = None
        self.empty_since = None

    def _arm(self, armed, why):
        self.armed, self.why = armed, why
        if not armed:
            self.entry = False

    def told(self, where):
        """Where the phone is now. True when that changed whether the guard is armed."""
        before = self.armed
        self.where = where
        if where == HOME:
            self._arm(False, "his phone is at home")
        elif where == AWAY:
            self._arm(True, "his phone is away")
        elif self.armed:
            self.why = "nobody can tell where his phone is"
        else:
            self.why = "the room has not been empty long enough"
        return self.armed != before

    def saw(self, count, now):
        """One look at the room. True when somebody came in while the guard is armed."""
        if self.looked is None or now - self.looked > GAP_S:
            self.empty_since = None
        self.looked = now
        if count:
            self.empty_since = None
            if self.armed and not self.entry:
                self.entry = True
                return True
            return False
        if self.empty_since is None:
            self.empty_since = now
        empty = now - self.empty_since
        if self.entry and empty >= self.gone_s:
            self.entry = False
        if not self.armed and self.where != HOME and empty >= self.empty_s:
            self._arm(True, "the room has been empty")
        return False

    def unlocked(self):
        """The screen was locked during this entry and is open again."""
        if self.where == AWAY or not self.entry:
            return False
        self._arm(False, "he unlocked the screen")
        self.empty_since = None
        return True
