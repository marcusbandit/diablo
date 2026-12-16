"""Brings something in a window into view by its name: the scrolling of the reflex and of a live session (docs/live-session.md).

The app is asked first, since some put a control in view by themselves (browsers, Electron). Otherwise the wheel turns
over the list that holds it, a few notches at a time with a look in between, until the name shows, nothing moves any more
or the time is up. A window that says nothing about places (GTK 4) is read from its pixels, on this box, for as long as
that takes. Nothing in here presses anything, and the pointer goes back to where it was."""

import re
import time
from dataclasses import dataclass

from . import hands, reflex

NOTCHES = 3
LIMIT_S = 5.0
STEP_S = 0.07
END_S = 0.35
MOST = 15
FINDS = 0.9
WALK = 8000
WALK_S = 0.8
MOVED = 3
HOLDS = ("scroll pane", "viewport", "list", "list box", "table", "tree", "tree table", "document web", "document frame")
OTHER = {"down": "up", "up": "down"}


def named(text, words):
    """How well a name on screen is the one he said. Letters may be read wrong, numbers may not: "Row 6" is not "Row 60"."""
    numbers = set(re.findall(r"\d+", text or ""))
    return max((reflex.fit(text, [word]) for word in words if set(re.findall(r"\d+", word)) <= numbers), default=0.0)


@dataclass
class Rolled:
    """What came of it. turns is how many notches down it all added up to, up being less than none."""

    ok: bool = False
    why: str = ""
    element: object = None
    screen: object = None
    turns: int = 0
    asked: bool = False
    ms: int = 0


class Halted(Exception):
    pass


class Roll:
    def __init__(self, hand, may=lambda: True, limit=LIMIT_S, clock=time.perf_counter, wait=time.sleep):
        self.hand, self.may, self.limit, self.clock, self.wait = hand, may, limit, clock, wait
        self.spot = self.was = None
        self.turns, self.far = 0, 0.0

    def to(self, words, way=None):
        """Until something called one of words is in view. With no words: as far as the list goes."""
        began, out = self.clock(), Rolled()
        self.until = began + self.limit
        try:
            self._to(words, way, out)
        except Halted as why:
            out.why = str(why)
        finally:
            if self.was and hands.cursor() == self.spot != self.was:
                hands.move(*self.was)
            self.hand.pointer = hands.cursor()
        out.turns, out.ms = self.turns, round((self.clock() - began) * 1000)
        return out

    def _to(self, words, way, out):
        if hands.locked() is not False:
            raise Halted("locked")
        screen = self.hand.look()
        # Without places the app's own list cannot say what is in view, so from here on the pixels do.
        pixels = screen.source == "pixels" or not any(e.box for e in screen.elements)
        told = screen
        if pixels and screen.source != "pixels":
            screen = self.hand.look(pixels=True)
        if self.found(words, screen, out):
            return
        first = screen
        hidden = self.hidden(words, told)
        beside = None
        if hidden is not None and pixels:
            beside, side = self.beside(hidden, screen)
            way = side or way
        elif hidden is not None:
            if self.ask(hidden, words, out):
                return
            way = self.side(hidden, screen) or way
        ways = [way or "down"]
        if words:
            ways.append(OTHER[ways[0]])
        places = self.places(screen, None if pixels else hidden)
        if beside:
            places.insert(0, beside)
        for way in ways:
            self.until = self.clock() + self.limit
            screen = self.turn(words, way, places, screen, pixels, out)
            if out.ok:
                return
        out.ok, out.screen = not words, screen
        if words:
            out.why = "not in view" if hidden is not None else "not there"
            self.back(first, pixels)

    def back(self, first, pixels):
        """It is not there, so the list is left as he had it. A turn that met the end of the list went less far than it
        counts for, so what is in view has the last word."""
        if not self.spot or not self.far:
            return
        while self.turns:
            self.notch(self.spot, "up" if self.turns > 0 else "down", min(MOST, abs(self.turns)))
        where = {}
        for e in first.elements:
            if e.box:
                where.setdefault(e.text, []).append(e.box[1])
        for _ in range(3):
            self.wait(END_S)
            off = sorted(e.box[1] - where[e.text][0] for e in self.hand.look(pixels=pixels).elements if e.box and len(where.get(e.text, ())) == 1)
            # What does not scroll stays put and says nothing.
            off = [by for by in off if abs(by) > MOVED]
            turns = round(off[len(off) // 2] / self.far) if len(off) > 1 else 0
            if not turns:
                break
            self.notch(self.spot, "down" if turns > 0 else "up", min(MOST, abs(turns)))
        self.turns = 0

    # ------------------------------------------------------------ looking

    def found(self, words, screen, out):
        best = max(((named(e.text, words), e.kind != "text", e) for e in screen.elements if e.box and not reflex.private(e)),
                   key=lambda row: row[:2], default=None) if words else None
        if best is None or best[0] < FINDS:
            return False
        out.ok, out.element, out.screen = True, best[2], screen
        return True

    @staticmethod
    def moved(before, after):
        """What stands somewhere else now, or is new. One thing is none: a letter read another way, a clock."""
        was = {(e.text, e.box[0]): e.box[1] for e in before.elements if e.box}
        out = [e for e in after.elements if e.box and abs(was.get((e.text, e.box[0]), 1 << 30) - e.box[1]) > MOVED]
        return out if len(out) > 1 or len(after.elements) < 4 else []

    def hidden(self, words, screen):
        """The app's own object by that name outside the view, when its list goes that far."""
        tree = screen.tree
        if not words or tree is None or getattr(tree, "map", None) is None:
            return None
        until, left, best = self.clock() + WALK_S, [tree._frame()], (FINDS, None)
        seen = 0
        while left and seen < WALK and self.clock() < until:
            acc = left.pop()
            seen += 1
            try:
                name = hands.clean(acc.get_name())
                score = named(name, words) if name and len(name) < 200 else 0
                if score > best[0] or score == best[0] and best[1] is None:
                    best = (score, acc)
                    if score == 1.0:
                        break
                left += [c for n in reversed(range(min(acc.get_child_count(), WALK))) if (c := acc.get_child_at_index(n)) is not None]
            except Exception:
                continue
        return best[1]

    def ask(self, acc, words, out):
        """The app's own way of bringing it into view."""
        self.allowed()
        try:
            if not acc.scroll_to(self.hand_screen_scroll()):
                return False
        except Exception:
            return False
        out.asked = True
        until = self.clock() + END_S
        while self.clock() < until:
            self.wait(STEP_S)
            if self.found(words, self.hand.look(), out):
                return self.still(words, out, False)
        return False

    @staticmethod
    def hand_screen_scroll():
        return hands._atspi().ScrollType.ANYWHERE

    def still(self, words, out, pixels):
        """A list glides to its place. What counts is where the thing is when it lies there."""
        while self.clock() < self.until:
            box = out.element.box
            self.wait(STEP_S)
            out.ok = self.found(words, self.hand.look(pixels=pixels), out)
            if not out.ok:
                return False
            if out.element.box == box:
                return True
        return out.ok

    # ------------------------------------------------------------ the wheel

    def box(self, acc, screen):
        try:
            return screen.tree.map(screen.tree._extents(acc, screen.tree.coord))
        except Exception:
            return None

    def holder(self, acc):
        """The list it is in, as the app tells it."""
        try:
            while (acc := acc.get_parent()) is not None:
                if acc.get_role_name() in HOLDS:
                    yield acc
        except Exception:
            return

    def side(self, acc, screen):
        """Which way it is, when the app says where it would be."""
        raw = self.raw(acc, screen)
        for holder in self.holder(acc):
            around = self.raw(holder, screen)
            if raw and around and around[3] > 0 and (raw[2] > 0 or raw[3] > 0):
                return "up" if raw[1] + raw[3] <= around[1] else "down" if raw[1] >= around[1] + around[3] else None
        return None

    @staticmethod
    def raw(acc, screen):
        try:
            box = screen.tree._extents(acc, screen.tree.coord)
        except Exception:
            return None
        # GTK 3 puts what is out of view at the smallest number there is.
        return box if min(box[:2]) > -(1 << 30) else None

    def beside(self, acc, screen):
        """Where the list is that holds it, and which way it lies, from its neighbours the pixels do show. GTK 4 lists them
        all, in order, and says of none where it is."""
        seen = {}
        for e in screen.elements:
            seen.setdefault(hands.norm(e.text), []).append(e.box)
        for holder in self.holder(acc):
            mine, spots, left, n = None, [], [holder], 0
            while left and n < WALK // 4:
                one = left.pop()
                n += 1
                try:
                    if one == acc:
                        mine = n
                    boxes = seen.get(hands.norm(one.get_name())) if one != acc else None
                    if boxes and len(boxes) == 1:
                        spots.append((n, hands.centre(boxes[0])))
                    left += [c for at in reversed(range(min(one.get_child_count(), WALK // 4))) if (c := one.get_child_at_index(at)) is not None]
                except Exception:
                    continue
            if len(spots) > 2:
                middle = sorted(spots, key=lambda s: s[1][1])[len(spots) // 2][1]
                numbers = [at for at, _ in spots]
                return middle, None if mine is None else "down" if mine > max(numbers) else "up" if mine < min(numbers) else None
        return None, None

    def places(self, screen, hidden):
        """Where the wheel may turn, the likeliest first: over the list that holds the thing, else the largest ones,
        else the middle of the window and its sides."""
        win = hands.short(screen.client, screen.monitors)
        whole = (win["x"], win["y"], win["w"], win["h"])
        boxes = []
        if hidden is not None:
            boxes = [self.box(holder, screen) for holder in self.holder(hidden)]
        elif screen.tree is not None and any(e.box for e in screen.elements):
            boxes = sorted((b for b in (self.box(acc, screen) for acc in self.holders(screen)) if b), key=lambda b: -b[2] * b[3])[:4]
        out = []
        for box in [b for b in boxes if b] + [whole]:
            left, top = max(box[0], whole[0]), max(box[1], whole[1])
            right, bottom = min(box[0] + box[2], whole[0] + whole[2]), min(box[1] + box[3], whole[1] + whole[3])
            if right - left > 8 and bottom - top > 8:
                out.append(((left + right) // 2, (top + bottom) // 2))
        x, y, w, h = whole
        out += [(x + w // 8, y + h // 2), (x + w * 7 // 8, y + h // 2), (x + w // 2, y + h // 4), (x + w // 2, y + h * 3 // 4)]
        return list(dict.fromkeys(out))

    def holders(self, screen):
        left, seen = [screen.tree._frame()], 0
        while left and seen < 1500:
            acc = left.pop()
            seen += 1
            try:
                if acc.get_role_name() in HOLDS:
                    yield acc
                left += [c for n in range(min(acc.get_child_count(), 60)) if (c := acc.get_child_at_index(n)) is not None]
            except Exception:
                continue

    def allowed(self):
        if not self.may():
            raise Halted("halted")
        if hands.locked() is not False:
            raise Halted("locked")
        at = hands.cursor()
        if self.spot and at and max(abs(at[0] - self.spot[0]), abs(at[1] - self.spot[1])) > MOVED:
            raise Halted("mouse")
        if (hands.hypr("activewindow") or {}).get("address") != self.hand.address:
            raise Halted("another window")

    def notch(self, place, way, notches):
        self.allowed()
        if self.was is None:
            self.was = hands.cursor()
        if hands.cursor() != place:
            hands.move(*place)
        self.spot = hands.cursor() or place
        hands.scroll(way, notches)
        self.turns += notches if way == "down" else -notches

    def turn(self, words, way, places, screen, pixels, out):
        """One way until the name shows or the list ends. A place where nothing moves is left for the next one."""
        notches, moved = NOTCHES if words else MOST, False
        for place in list(places):
            while self.clock() < self.until:
                self.notch(place, way, notches)
                self.wait(STEP_S)
                before, screen = screen, self.hand.look(pixels=pixels)
                if self.found(words, screen, out):
                    if self.still(words, out, pixels):
                        return out.screen
                    # It glided past: back, one notch at a time.
                    way, notches = OTHER[way], 1
                    continue
                new = self.moved(before, screen)
                if not new:
                    # The end of the list, a slow app, or a list that is fetching more.
                    self.wait(END_S)
                    screen = self.hand.look(pixels=pixels)
                    if self.found(words, screen, out) and self.still(words, out, pixels):
                        return out.screen
                    new = self.moved(before, screen)
                    if not new:
                        # Nothing moved, so nothing is to be turned back for it either.
                        self.turns -= notches if way == "down" else -notches
                        break
                moved = True
                self.far = max(self.far, self.went(before, new) / notches)
                if words and notches > 1:
                    notches = self.stride(before, new, notches)
            if moved:
                places[:] = [place]
                break
        return screen

    @staticmethod
    def went(before, moved):
        """How far the list went, in pixels, by what is in view both before and after."""
        was = {e.text: e.box for e in before.elements if e.box}
        went = sorted(d for e in moved if e.text in was and (d := abs(e.box[1] - was[e.text][1])))
        return went[len(went) // 2] if went else 0

    @classmethod
    def stride(cls, before, moved, notches):
        """How many notches are two thirds of the list, from how far the last ones went: nothing is then skipped."""
        went = cls.went(before, moved)
        spots = [e.box[1] for e in moved]
        if not went:
            return max(1, notches // 2)
        return max(1, min(MOST, int((max(spots) - min(spots)) * 0.66 * notches / went)))
