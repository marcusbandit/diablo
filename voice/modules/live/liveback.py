"""The way back from what a live session did: its last ten actions, each with how it is undone (docs/live-session.md).

Nothing in here presses anything. A way back is a control, a window or a scroll, and goes through the same guard and
the same harmless check as any other press. What has no sure way back gets none: the session then says so."""

from collections import Counter
from dataclasses import dataclass

from voice import hands

KEPT = 10
BACKS = frozenset(("back", "go back", "previous page", "tilbage", "gå tilbage", "戻る", "前へ"))
SWITCHES = ("checkbox", "switch", "toggle")
CHOSEN = ("selected", "checked")
OTHER = {"down": "up", "up": "down"}


@dataclass
class Act:
    kind: str
    said: str
    at: float
    target: object = None
    before: object = None
    after: object = None
    way: str = ""
    notches: int = 0
    undone: bool = False
    # What a field held before this, and what was typed into it.
    holds: str = ""
    text: str = ""


@dataclass
class Way:
    act: Act
    target: object = None
    window: str = ""
    scroll: str = ""
    notches: int = 0


class Acts:
    """What was done, oldest first."""

    def __init__(self):
        self.all = []

    def add(self, act):
        self.all = [*self.all, act][-KEPT:]
        return act

    def last(self):
        """The newest one that still stands."""
        return next((act for act in reversed(self.all) if not act.undone), None)

    def told(self, now):
        return [f"{act.said}{' and took it back' if act.undone else ''}, {max(0, round(now - act.at))} s ago" for act in self.all]

    def back(self, view):
        """How the newest action is taken back in the window as it is now, or None."""
        act = self.last()
        if act is None:
            return None
        if act.kind == "scroll":
            return Way(act, scroll=OTHER[act.way], notches=act.notches) if act.way in OTHER else None
        if act.kind == "window":
            address = _address(act.before)
            return Way(act, window=address) if address else None
        if view is None:
            return None
        if act.kind == "type":
            target = field_again(act.target, view)
            return Way(act, target=target) if target is not None else None
        target = self._press(act, view)
        return Way(act, target=target) if target is not None else None

    def _press(self, act, view):
        before, target = act.before, act.target
        if target.kind in SWITCHES:
            return view.same(target)
        if before is None:
            return None
        # A tab, a radio button, a row: the one that was chosen until then.
        # It is off now: another group in the window has one that is on as well, and that one stays.
        for row in before.rows:
            now = view.same(row) if row.kind == target.kind and row.text != target.text and _chosen(row) else None
            if now is not None and not _chosen(now):
                return now
        # The page he was on often carries its name as a heading, and its name is on the list beside it.
        gone = _texts(before) - _texts(view)
        named = [row for row in view.rows if row.kind == target.kind and row.text != target.text and row.text in gone]
        if len(named) == 1:
            return view.same(named[0])
        # The press that had led to where he was. One that changed nothing on the list proves nothing.
        here, changed = False, view.sign() != before.sign()
        for one in reversed(self.all):
            if one is act:
                here = True
            elif changed and here and not one.undone and one.kind == "press" and one.target.kind not in SWITCHES and one.after is not None and one.after.sign() == before.sign():
                return view.same(one.target)
        return button(view)


def field_again(target, view):
    """That field as it is now. One without a name is the one that still has the keyboard."""
    from voice.modules.live import liveplan

    same = [row for row in liveplan.fields(view) if (row.kind, row.text) == (target.kind, target.text)]
    same = [row for row in same if "focused" in row.states] or same
    return same[0] if len(same) == 1 else None


def button(view):
    """The window's own Back, when it has just one."""
    backs = [row for row in view.rows if " ".join(row.text.lower().split()) in BACKS] if view else []
    return backs[0] if len(backs) == 1 else None


def _chosen(row):
    return any(state in CHOSEN for state in row.states)


def _address(view):
    return str((getattr(getattr(view, "screen", None), "client", None) or {}).get("address") or "")


def _texts(view):
    """Every plain text in the window, counted, since a button's label may say what the heading says. From the app's own list where there is one: the reflex leaves out a text that
    says what a control says, and without places (GTK 4) that takes the page's heading too."""
    screen = getattr(view, "screen", None)
    items = getattr(getattr(screen, "tree", None), "items", None)
    if items is None:
        return Counter(e.text for e in getattr(screen, "elements", None) or [] if e.kind == "text")
    return Counter(hands.clean(item.name) for item in items if item.kind == "text")
