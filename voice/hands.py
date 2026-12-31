"""diablo-hands: Diablo's hands on the desktop, one command per process, one JSON object out.

    front                                   the focused window and its monitor's scale
    windows                                 every window, front to back
    ui [--window W] [--max N]               the window's controls and text, through AT-SPI
    find-text TEXT [--window W] [--all]     where visible text is: AT-SPI first, then OCR
    act [--window W] --steps JSON           a whole plan in one call

W is front (the default), a window address (0x...) or part of a class or title. Every box is
in global logical screen pixels, the same space the compositor reports cursor positions in. A failure
prints {"error": ...} and exits 1; a click on something risky prints {"needs_confirm": ...} and
exits 3. AT-SPI comes from python-gobject, so the launcher runs this under the system Python;
without it the AT-SPI parts report a hint and OCR still works. docs/hands.md has the contract.
"""

import argparse
import difflib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from hub import owner

from . import deskmode, window

MAX_STEPS = 30
MAX_WAIT_S = 5.0
WALK_NODES = 3000
WALK_DEPTH = 60
WALK_SECONDS = 2.5
WALK_CHILDREN = 1200
TEXT_CHARS = 4000
ACT_CONTROLS = 60
ACT_TEXT_CHARS = 800
OCR_MATCH = 0.8
EXIT_CONFIRM = 3
NEW_TAB_S = 0.05
POLL_S = 0.04
PLAYS_S = 2.5
TURNS_S = 0.6

KINDS = ("focus", "click_text", "click", "click_at", "type", "key", "fill", "scroll", "open", "wait")
BUTTONS = ("left", "right", "middle")
DIRECTIONS = ("up", "down", "left", "right")
ADDRESS_KEYS = ("ctrl+l", "alt+d", "f6")
RETURN_KEYS = ("return", "enter", "kp_enter")
COMPOSITOR_MODS = ("super", "logo", "win", "meta")
LABEL_REACH = (160, 40)
LABEL_GAP = 24
SETTLE = {"click_text": 0.3, "click": 0.3, "click_at": 0.3, "key": 0.2, "type": 0.1, "fill": 0.1,
          "scroll": 0.2, "open": 0.5, "focus": 0.15}

# "Send new code" and the like only ask a site to mail him a code of his own, so they are no send.
RISKY = re.compile(
    r"\b(delete|remove|pay|pay now|buy|buy now|purchase|"
    r"send(?! (?:a |the |me |another |one more )?(?:(?:new |fresh |verification |login |security |sms |text |one[- ]time |confirmation )?(?:code|pin)s?|(?:new |fresh |verification |login |sign[- ]in |magic |confirmation )links?)\b)|"
    r"submit order|place order|sign out|"
    r"log out|logout|uninstall|format|transfer|"
    r"slet|fjern|betal|køb|indsend|bestil|afgiv ordre|log ud|afinstaller|formater|overfør)\b",
    re.I,
)
# With --job (an ordinary step of a job he ordered, hub/jobs.py) these are risky too, as hub/jobs.RISKY has them: words to other
# people, publishing, agreeing or granting in his name. And a window that runs commands is no place for such a step.
JOB_RISKY = re.compile(
    r"\b(?:order now|checkout|check out|subscribe|donate|tip|share|post|publish|invite|reply|forward|comment|message|tweet|erase|wipe|discard|"
    r"cancel (?:my |the )?(?:account|subscription|plan|order)|close (?:my |the )?account|unsubscribe|deactivate|reset|"
    r"agree|accept (?:the |all )?(?:terms|conditions|agreement|policy|policies)|terms|consent|sign (?:the )?(?:contract|agreement)|"
    r"allow|authori[sz]e|grant|confirm|sign up|signup|register|create (?:an |my |your |the )?account|"
    r"afmeld|accepter|godkend|tillad|bekræft|opret konto|tilmeld)\b", re.I)
# With --job, writing or Enter in a window where words reach other people asks first, as hub/jobs.TALKS has it.
TALKS = re.compile(r"\b(?:discord|vesktop|webcord|slack|telegram|signal|whatsapp|messenger|caprine|microsoft teams|beeper|zulip|mattermost|"
                   r"thunderbird|evolution|geary|outlook|gmail|proton mail|weechat|hexchat|irssi)\b", re.I)
TERMINAL_CLASS = re.compile(r"term|kitty|alacritty|^foot|wezterm|konsole|ghostty|tilix|terminator|urxvt|^st(?:-|$)|tmux|xterm|warp", re.I)
ADDRESS_FIELD = re.compile(r"\b(?:address|location|url) bar\b|\baddress and search bar\b|\benter (?:an )?address\b|"
                           r"\btype a url\b|\benter (?:a )?url\b|\bomnibox\b", re.I)
BROWSERS = {"firefox", "zen", "chromium", "chrome", "brave", "vivaldi", "librewolf", "epiphany", "edge", "opera",
            "qutebrowser", "floorp", "waterfox", "falkon", "midori", "thorium", "mullvadbrowser", "torbrowser"}
URL = re.compile(r"^(?:[a-z][a-z0-9+.-]*://\S+|(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}(?::\d+)?(?:[/?#]\S*)?)$", re.I)

CONTROL_ROLES = {
    "PUSH_BUTTON": "button", "PUSH_BUTTON_MENU": "button", "TOGGLE_BUTTON": "toggle", "CHECK_BOX": "checkbox",
    "RADIO_BUTTON": "radio", "COMBO_BOX": "combo", "ENTRY": "field", "PASSWORD_TEXT": "password",
    "SPIN_BUTTON": "spin", "SLIDER": "slider", "LINK": "link", "MENU_ITEM": "menuitem",
    "CHECK_MENU_ITEM": "menuitem", "RADIO_MENU_ITEM": "menuitem", "MENU": "menu", "PAGE_TAB": "tab",
    "LIST_ITEM": "item", "TREE_ITEM": "item", "SWITCH": "switch", "TERMINAL": "terminal",
}
TEXT_ROLES = ("LABEL", "HEADING", "PARAGRAPH", "STATIC", "TEXT", "CAPTION", "SECTION", "TABLE_CELL",
              "STATUS_BAR", "BLOCK_QUOTE", "ARTICLE", "DESCRIPTION_TERM", "DESCRIPTION_VALUE", "NOTIFICATION",
              "ALERT", "TOOL_TIP")
DOCUMENT_ROLES = ("DOCUMENT_WEB", "DOCUMENT_FRAME")
POPUP_ROLES = ("MENU", "POPUP_MENU", "TOOL_TIP", "WINDOW")
STATE_NAMES = (("FOCUSED", "focused"), ("CHECKED", "checked"), ("SELECTED", "selected"), ("EXPANDED", "expanded"),
               ("PRESSED", "pressed"), ("EDITABLE", "editable"), ("READ_ONLY", "readonly"), ("REQUIRED", "required"),
               ("DEFAULT", "default"))
PRESS_ACTIONS = ("click", "press", "activate", "jump", "toggle", "open", "select", "switch", "check", "uncheck")
EDITABLE_ROLES = ("field", "password", "combo", "spin", "terminal")


class HandsError(Exception):
    pass


class NeedsConfirm(Exception):
    pass


def prepare_env(env=None):
    """Session sockets for ssh callers: Wayland, Hyprland and the session bus AT-SPI rides on."""
    env = os.environ if env is None else env
    window.fill_session(env)
    runtime = env.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    bus = Path(runtime, "bus")
    if not env.get("DBUS_SESSION_BUS_ADDRESS") and bus.exists():
        env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={bus}"
    return env


def _run(cmd, timeout=10.0, data=None, text=True):
    try:
        return subprocess.run(cmd, capture_output=True, text=text, timeout=timeout, input=data, env=os.environ)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise HandsError(f"{cmd[0]} failed: {error}") from error


def hypr(*args):
    done = _run(["hyprctl", "-j", *args], timeout=5)
    if done.returncode != 0:
        raise HandsError(f"hyprctl {' '.join(args)} failed: {(done.stderr or done.stdout).strip()[:160]}")
    try:
        return json.loads(done.stdout or "null")
    except ValueError as error:
        raise HandsError(f"hyprctl {' '.join(args)} gave no json") from error


def logical(monitor):
    """(x, y, w, h) of a monitor in logical pixels; rotated outputs swap width and height."""
    scale = float(monitor.get("scale") or 1) or 1.0
    w, h = int(monitor.get("width") or 0), int(monitor.get("height") or 0)
    if int(monitor.get("transform") or 0) % 2:
        w, h = h, w
    return int(monitor.get("x") or 0), int(monitor.get("y") or 0), round(w / scale), round(h / scale)


def short(client, monitors=()):
    """The fields a caller needs from one hyprctl client."""
    if not client or not client.get("address"):
        return None
    (x, y), (w, h) = client.get("at") or (0, 0), client.get("size") or (0, 0)
    workspace = client.get("workspace") or {}
    monitor = next((m for m in monitors if m.get("id") == client.get("monitor")), None)
    shown = {(m.get("activeWorkspace") or {}).get("id") for m in monitors}
    shown |= {(m.get("specialWorkspace") or {}).get("id") for m in monitors if (m.get("specialWorkspace") or {}).get("id")}
    out = {
        "address": client.get("address"), "class": client.get("class") or "", "title": client.get("title") or "",
        "pid": client.get("pid"), "x": x, "y": y, "w": w, "h": h,
        "monitor": monitor.get("name") if monitor else client.get("monitor"),
        "scale": float(monitor.get("scale") or 1) if monitor else 1.0,
        "workspace": workspace.get("name") or workspace.get("id"),
    }
    if monitors:
        out["visible"] = workspace.get("id") in shown
    if client.get("floating"):
        out["floating"] = True
    if client.get("fullscreen"):
        out["fullscreen"] = True
    return out


def locked():
    """True or False for the screen lock, or None when hyprctl cannot say."""
    try:
        state = hypr("locked")
    except HandsError:
        return None
    value = state.get("locked") if isinstance(state, dict) else None
    return value if isinstance(value, bool) else None


def screen_of(monitor):
    if not monitor:
        return None
    x, y, w, h = logical(monitor)
    return {"x": x, "y": y, "w": w, "h": h}


def front():
    active = hypr("activewindow") or {}
    monitors = hypr("monitors") or []
    found = short(active, monitors)
    focused = next((m for m in monitors if m.get("focused")), None)
    if found is None:
        return {"window": None, "monitor": focused.get("name") if focused else None,
                "scale": float(focused.get("scale") or 1) if focused else 1.0, "screen": screen_of(focused)}
    own = next((m for m in monitors if m.get("id") == active.get("monitor")), None)
    found["screen"] = screen_of(own or focused)
    return found


def windows():
    rows = [c for c in hypr("clients") or [] if c.get("mapped")]
    monitors = hypr("monitors") or []
    rows.sort(key=lambda c: c["focusHistoryID"] if int(c.get("focusHistoryID", -1)) >= 0 else 1 << 30)
    out = []
    for c in rows:
        s = short(c, monitors)
        s["title"] = s["title"][:80]
        out.append(s)
    return out


def resolve(target):
    """(client, monitors) for front, an address, or part of a class or title."""
    words = " ".join(str(target or "").split())
    monitors = hypr("monitors") or []
    if words.lower() in ("", "front", "focused", *window.FOCUSED):
        active = hypr("activewindow") or {}
        if not active.get("address"):
            raise HandsError("no window has focus")
        return active, monitors
    rows = [c for c in hypr("clients") or [] if c.get("mapped")]
    if re.match(r"^0x[0-9a-f]+$", words, re.I):
        hit = next((c for c in rows if str(c.get("address")).lower() == words.lower()), None)
        if hit is None:
            raise HandsError(f"no window at {words}")
        return hit, monitors
    lowered, squashed = words.lower(), words.lower().replace(" ", "")
    for field in ("class", "initialClass", "title"):
        for c in sorted(rows, key=lambda c: c.get("focusHistoryID", 1 << 30)):
            value = str(c.get(field) or "").lower()
            if lowered in value or squashed in value.replace(" ", ""):
                return c, monitors
    raise HandsError(f"no window matching {words}; open: " + ", ".join(sorted({str(c.get('class') or '?') for c in rows})))


def frame_mapper(frame, win, scale=1.0):
    """A function from AT-SPI boxes to global logical boxes, and how the app reports them.

    frame is the app's own box for its top level window, in whatever space it uses: global (X11
    and some toolkits), window relative (most Wayland clients), or physical pixels. win is the
    window as Hyprland has it. The frame is fitted onto the window, so all three come out right;
    a frame larger than the window by a shadow margin is centred on it. A zero frame means the app
    gives no positions at all, and every box is then None."""
    fx, fy, fw, fh = frame
    wx, wy, ww, wh = win
    if fw <= 0 or fh <= 0 or ww <= 0 or wh <= 0:
        return (lambda box: None), "none"
    k = 1.0
    if scale and scale != 1 and abs(fw / scale - ww) <= max(4, ww * 0.03) and abs(fw - ww) > max(4, ww * 0.03):
        k = 1.0 / scale
    dx, dy = (fw * k - ww) / 2, (fh * k - wh) / 2
    if abs(dx) > ww * 0.25 or abs(dy) > wh * 0.25:
        dx = dy = 0.0
    if k != 1.0:
        mode = "physical"
    elif abs(fx - wx) <= 2 and abs(fy - wy) <= 2 and (wx, wy) != (0, 0):
        mode = "global"
    else:
        mode = "window"

    def mapped(box):
        x, y, w, h = box
        if w <= 0 or h <= 0 or (x, y, w, h) == (0, 0, 0, 0):
            return None
        gx, gy = wx + (x - fx) * k - dx, wy + (y - fy) * k - dy
        gw, gh = w * k, h * k
        left, top = max(gx, wx), max(gy, wy)
        right, bottom = min(gx + gw, wx + ww), min(gy + gh, wy + wh)
        if right - left < 1 or bottom - top < 1:
            return None
        return [round(left), round(top), round(right - left), round(bottom - top)]

    return mapped, mode


def clean(text):
    return " ".join(str(text or "").replace("\ufffc", " ").split())


def centre(box):
    return box[0] + box[2] // 2, box[1] + box[3] // 2


def norm(text):
    return " ".join(re.sub(r"[^\w\s]", " ", str(text or "").lower()).split())


def risky(text):
    return bool(RISKY.search(str(text or "")))


def _atspi():
    try:
        import gi

        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi
    except (ImportError, ValueError):
        return None
    try:
        Atspi.set_timeout(1500, 5000)
    except Exception:
        pass
    return Atspi


def a11y_enabled():
    """org.a11y.Status IsEnabled and ScreenReaderEnabled, or None each when unreadable."""
    out = {}
    for name in ("IsEnabled", "ScreenReaderEnabled"):
        try:
            done = _run(["busctl", "--user", "get-property", "org.a11y.Bus", "/org/a11y/bus", "org.a11y.Status", name], timeout=3)
            out[name] = done.stdout.strip().endswith("true") if done.returncode == 0 else None
        except HandsError:
            out[name] = None
    return out


NO_TREE_HINT = ("this window shows no controls through AT-SPI. Chromium and Electron apps expose them only when started with "
                "--force-renderer-accessibility or when org.a11y.Status ScreenReaderEnabled is on; find_on_screen still reads it by OCR")


class Node:
    __slots__ = ("acc", "role", "kind", "name", "box", "states", "value", "text", "id")

    def __init__(self, acc, role, kind, name, box, states):
        self.acc, self.role, self.kind, self.name, self.box, self.states = acc, role, kind, name, box, states
        self.value, self.text, self.id = None, None, None

    def control(self):
        out = {"id": self.id, "role": self.kind, "name": self.name[:120]}
        if self.value not in (None, ""):
            out["value"] = str(self.value)[:200]
        if self.states:
            out["states"] = self.states
        out["box"] = self.box
        return out


class Tree:
    """One walk of a window's accessibility tree, pruned to what is on screen."""

    def __init__(self, client, monitors, max_nodes=WALK_NODES, seconds=WALK_SECONDS):
        self.client, self.monitors = client, monitors
        self.win = short(client, monitors)
        self.controls, self.texts, self.items = [], [], []
        self.mode, self.app, self.hint, self.truncated = "none", None, None, False
        self.visited, self.max_nodes, self.deadline = 0, max_nodes, time.monotonic() + seconds
        self.Atspi = _atspi()
        if self.Atspi is None:
            self.hint = "AT-SPI is not available to this Python (python-gobject missing); OCR still works"
            return
        try:
            self._walk_window()
        except HandsError:
            raise
        except Exception as error:
            self.hint = f"AT-SPI failed: {str(error)[:160]}"
        if not self.controls and not self.texts and self.hint is None:
            self.hint = NO_TREE_HINT

    def _role(self, name):
        return getattr(self.Atspi.Role, name, None)

    def _frame(self):
        A, pid, title = self.Atspi, self.client.get("pid"), str(self.client.get("title") or "")
        desktop = A.get_desktop(0)
        frames = []
        for i in range(desktop.get_child_count()):
            app = desktop.get_child_at_index(i)
            try:
                if app is None or app.get_process_id() != pid:
                    continue
                self.app = self.app or app
                for j in range(app.get_child_count()):
                    child = app.get_child_at_index(j)
                    if child is not None:
                        frames.append(child)
            except Exception:
                continue
        if not frames:
            return None
        named = [(f, f.get_name() or "") for f in frames]
        for test in (lambda n: n == title, lambda n: n and (n in title or title in n)):
            hit = next((f for f, n in named if test(n)), None)
            if hit is not None:
                return hit
        active = next((f for f in frames if f.get_state_set().contains(A.StateType.ACTIVE)), None)
        return active or frames[0]

    def _extents(self, acc, coord):
        e = acc.get_extents(coord)
        return e.x, e.y, e.width, e.height

    def _walk_window(self):
        A = self.Atspi
        frame = self._frame()
        if frame is None:
            self.hint = NO_TREE_HINT
            return
        coord = A.CoordType.SCREEN
        box = self._extents(frame, coord)
        if box[2] <= 0 or box[3] <= 0:
            coord = A.CoordType.WINDOW
            box = self._extents(frame, coord)
        self.coord = coord
        w = self.win
        self.map, self.mode = frame_mapper(box, (w["x"], w["y"], w["w"], w["h"]), w["scale"])
        self.embeds = []
        self._visited_embeds = set()
        try:
            for relation in frame.get_relation_set():
                if relation.get_relation_type() == A.RelationType.EMBEDS:
                    self.embeds += [relation.get_target(i) for i in range(relation.get_n_targets())]
        except Exception:
            pass
        children = [frame.get_child_at_index(i) for i in range(min(frame.get_child_count(), WALK_CHILDREN))]
        self.showing_works = any(c is not None and c.get_state_set().contains(A.StateType.SHOWING) for c in children)
        self.control_roles = {r: k for n, k in CONTROL_ROLES.items() if (r := self._role(n)) is not None}
        self.text_roles = {r for n in TEXT_ROLES if (r := self._role(n)) is not None}
        self.document_roles = {r for n in DOCUMENT_ROLES if (r := self._role(n)) is not None}
        self.popup_roles = {r for n in POPUP_ROLES if (r := self._role(n)) is not None}
        self.text_role, self.viewport_role = self._role("TEXT"), self._role("VIEWPORT")
        self.states = [(getattr(A.StateType, n), label) for n, label in STATE_NAMES]
        for child in children:
            if child is not None:
                self._visit(child, 1, top=True)
        for idx, embed in enumerate(self.embeds):
            if embed is not None and idx not in self._visited_embeds:
                self._visit(embed, 1, inside=True, ignore_showing=True)
        if self.showing_works and len(self.controls) <= 2 and not self.texts:
            self.controls, self.texts, self.items, self.visited, self.truncated = [], [], [], 0, False
            self.deadline = time.monotonic() + WALK_SECONDS
            for child in children:
                if child is not None:
                    self._visit(child, 1, top=True, ignore_showing=True)

    def _visit(self, acc, depth, top=False, inside=False, ignore_showing=False):
        A = self.Atspi
        if self.visited >= self.max_nodes or time.monotonic() > self.deadline or depth > WALK_DEPTH:
            self.truncated = True
            return
        self.visited += 1
        try:
            states = acc.get_state_set()
            if not states.contains(A.StateType.VISIBLE) or states.contains(A.StateType.DEFUNCT):
                return
            showing = states.contains(A.StateType.SHOWING)
            role = acc.get_role()
            if role == self.viewport_role:
                self._children(acc, acc.get_child_count(), depth, inside, ignore_showing=ignore_showing)
                return
            if top and role in self.popup_roles and not showing:
                return
            if self.showing_works and not showing and not ignore_showing:
                return
            if role in self.document_roles and not inside:
                matched_idx = next((i for i, e in enumerate(self.embeds) if acc == e), None)
                if self.embeds and matched_idx is None:
                    return
                if matched_idx is not None:
                    self._visited_embeds.add(matched_idx)
                inside = True
            raw = self._extents(acc, self.coord)
            if self.mode != "none" and (raw[2] <= 0 or raw[3] <= 0) and role in self.popup_roles:
                return
            box = self.map(raw)
            if self.mode != "none" and box is None and raw[2] > 0 and raw[3] > 0:
                return
            name = (acc.get_name() or "").strip()
            kind = self.control_roles.get(role)
            if kind is None and role == self.text_role and states.contains(A.StateType.EDITABLE):
                kind = "field"
            if kind is None and name and states.contains(A.StateType.FOCUSABLE) and role not in self.document_roles:
                kind = acc.get_role_name() or "control"
            if kind is not None:
                labels = [label for state, label in self.states if states.contains(state)]
                if not states.contains(A.StateType.ENABLED) and not states.contains(A.StateType.SENSITIVE):
                    labels.append("disabled")
                node = Node(acc, role, kind, name, box, labels)
                node.value = self._value(acc, kind)
                node.id = len(self.controls) + 1
                self.controls.append(node)
                if name or node.value:
                    self.items.append(node)
            elif role in self.text_roles:
                raw = "" if name else self._raw(acc)
                text = name or clean(raw)
                if text:
                    node = Node(acc, role, "text", text, box, [])
                    node.text = raw or None
                    self.items.append(node)
                    self.texts.append(text)
            count = acc.get_child_count()
        except Exception:
            return
        self._children(acc, count, depth, inside, ignore_showing=ignore_showing)

    def _children(self, acc, count, depth, inside, ignore_showing=False):
        if count > WALK_CHILDREN:
            self.truncated = True
        for i in range(min(count, WALK_CHILDREN)):
            try:
                child = acc.get_child_at_index(i)
            except Exception:
                continue
            if child is not None:
                self._visit(child, depth + 1, inside=inside, ignore_showing=ignore_showing)

    def _raw(self, acc):
        try:
            if acc.get_text_iface() is None:
                return ""
            return self.Atspi.Text.get_text(acc, 0, min(self.Atspi.Text.get_character_count(acc), 2000)) or ""
        except Exception:
            return ""

    def _text(self, acc):
        return clean(self._raw(acc))

    def has_focus(self, acc):
        return acc.get_state_set().contains(self.Atspi.StateType.FOCUSED)

    def _value(self, acc, kind):
        try:
            if kind in ("field", "combo", "terminal") and acc.get_text_iface() is not None:
                return self._text(acc)[:200]
            if kind in ("slider", "spin") and acc.get_value_iface() is not None:
                value = acc.get_current_value()
                return int(value) if float(value).is_integer() else round(value, 2)
        except Exception:
            return None
        return None

    def text(self, limit=TEXT_CHARS):
        out, seen, total = [], set(), 0
        for piece in self.texts:
            if piece in seen:
                continue
            seen.add(piece)
            out.append(piece)
            total += len(piece) + 1
            if total >= limit:
                break
        return "\n".join(out)[:limit]

    def listing(self, max_controls, text_limit=TEXT_CHARS):
        out = {"window": self.win, "coords": self.mode, "controls": [n.control() for n in self.controls[:max_controls]],
               "text": self.text(text_limit)}
        if len(self.controls) > max_controls:
            out["more_controls"] = len(self.controls) - max_controls
        if self.truncated:
            out["truncated"] = True
        if self.hint:
            out["hint"] = self.hint
            if self.hint == NO_TREE_HINT:
                out["a11y"] = a11y_enabled()
        return out

    def control(self, control_id, name=None):
        """The control with this id from ui; with a name, the id must still carry it, else the control by that name."""
        node = self.controls[control_id - 1] if 0 < control_id <= len(self.controls) else None
        want = norm(name)
        if not want or (node is not None and want in norm(node.name)):
            return node
        return next((n for n in self.controls if norm(n.name) == want), None) or \
            next((n for n in self.controls if want in norm(n.name)), None)

    def at(self, x, y):
        hits = [n for n in self.controls if n.box and n.box[0] <= x < n.box[0] + n.box[2] and n.box[1] <= y < n.box[1] + n.box[3]]
        return min(hits, key=lambda n: n.box[2] * n.box[3]) if hits else None

    def range_box(self, node, start, end):
        try:
            e = node.acc.get_range_extents(start, end, self.coord)
            return self.map((e.x, e.y, e.width, e.height))
        except Exception:
            return None


def atspi_matches(tree, phrase):
    """Matches of phrase among the tree's names and texts, best first."""
    want = norm(phrase)
    if not want:
        return []
    found = []
    for node in tree.items:
        for label in (node.name, node.value if isinstance(node.value, str) else None):
            have = norm(label)
            if not have:
                continue
            if have == want:
                score = 1.0
            elif re.search(r"(^| )" + re.escape(want) + r"( |$)", have):
                score = 0.85 if len(have) <= len(want) * 3 else 0.75
            elif len(have) <= len(want) + 6 and difflib.SequenceMatcher(None, have, want).ratio() >= 0.85:
                score = 0.8
            else:
                continue
            box = node.box
            if node.text and score < 1.0:
                at = node.text.lower().find(str(phrase).strip().lower())
                if at >= 0:
                    box = tree.range_box(node, at, at + len(str(phrase).strip())) or box
            if box is None:
                continue
            if node.kind != "text":
                score += 0.05
            entry = {"text": str(label)[:80], "x": box[0], "y": box[1], "w": box[2], "h": box[3], "source": "atspi"}
            if node.kind != "text":
                entry["control_id"] = node.id
            found.append((score, box[2] * box[3], entry))
            break
    found.sort(key=lambda f: (-f[0], f[1]))
    out, seen = [], set()
    for _, _, entry in found:
        key = (entry["x"], entry["y"], entry["w"], entry["h"])
        if key not in seen:
            seen.add(key)
            out.append(entry)
    return out


def parse_tsv(tsv):
    """Word rows of tesseract's TSV output: text and its box in image pixels."""
    words = []
    lines = str(tsv or "").splitlines()
    for line in lines[1:] if lines and lines[0].startswith("level") else lines:
        cells = line.split("\t")
        if len(cells) < 12 or cells[0] != "5":
            continue
        text = cells[11].strip()
        try:
            left, top, width, height = (int(c) for c in cells[6:10])
            conf = float(cells[10])
        except ValueError:
            continue
        if not text or conf < 0:
            continue
        words.append({"text": text, "left": left, "top": top, "width": width, "height": height, "conf": conf})
    return words


def rows_of(words):
    """Words grouped into lines by position, each line split where the gap is wider than a few letters."""
    rows = []
    for word in sorted(words, key=lambda w: (w["top"] + w["height"] / 2, w["left"])):
        middle = word["top"] + word["height"] / 2
        for row in rows:
            if abs(row["middle"] - middle) <= 0.6 * max(row["height"], word["height"]):
                row["words"].append(word)
                break
        else:
            rows.append({"middle": middle, "height": word["height"], "words": [word]})
    segments = []
    for row in rows:
        ordered = sorted(row["words"], key=lambda w: w["left"])
        current = [ordered[0]]
        for word in ordered[1:]:
            last = current[-1]
            gap = word["left"] - (last["left"] + last["width"])
            if gap > 2.5 * max(last["height"], word["height"], 8):
                segments.append(current)
                current = [word]
            else:
                current.append(word)
        segments.append(current)
    return segments


def phrase_matches(words, phrase, threshold=OCR_MATCH):
    """(score, words) for each place the phrase shows, best first, never two over one word."""
    want = norm(phrase)
    tokens = want.split()
    if not tokens:
        return []
    exact_only = len(want) <= 3
    candidates = []
    for segment in rows_of(words):
        cleaned = [norm(w["text"]) for w in segment]
        for size in sorted({max(1, len(tokens) - 1), len(tokens), len(tokens) + 1}):
            for start in range(0, len(segment) - size + 1):
                have = " ".join(c for c in cleaned[start:start + size] if c)
                if not have:
                    continue
                if have == want:
                    score = 1.0
                elif exact_only:
                    continue
                else:
                    score = difflib.SequenceMatcher(None, have, want).ratio()
                if score >= threshold:
                    candidates.append((score, -abs(size - len(tokens)), segment[start:start + size]))
    candidates.sort(key=lambda c: (-c[0], -c[1]))
    taken, out = set(), []
    for score, _, chosen in candidates:
        ids = {id(w) for w in chosen}
        if ids & taken:
            continue
        taken |= ids
        out.append((round(score, 3), chosen))
    return out


def union(words):
    left = min(w["left"] for w in words)
    top = min(w["top"] for w in words)
    right = max(w["left"] + w["width"] for w in words)
    bottom = max(w["top"] + w["height"] for w in words)
    return left, top, right - left, bottom - top


def to_global(box, region, image_size):
    """An image pixel box to global logical pixels, for a capture of region at image_size."""
    rx, ry, rw, rh = region
    iw, ih = image_size
    sx, sy = (iw / rw if rw else 1.0), (ih / rh if rh else 1.0)
    x, y, w, h = box
    return [round(rx + x / sx), round(ry + y / sy), max(1, round(w / sx)), max(1, round(h / sy))]


def ppm_size(data):
    """(width, height) from a binary PPM header."""
    fields, i = [], 2
    while len(fields) < 2 and i < len(data):
        while i < len(data) and data[i:i + 1].isspace():
            i += 1
        if data[i:i + 1] == b"#":
            while i < len(data) and data[i:i + 1] != b"\n":
                i += 1
            continue
        start = i
        while i < len(data) and not data[i:i + 1].isspace():
            i += 1
        fields.append(int(data[start:i]))
    return fields[0], fields[1]


def ocr_langs():
    done = _run(["tesseract", "--list-langs"], timeout=5)
    have = set((done.stdout or "").split())
    return "eng+dan" if {"eng", "dan"} <= have else "eng"


def ocr_region(client, monitors):
    """The region OCR reads: the window clipped to its monitor, or the focused monitor without a window."""
    if client:
        w = short(client, monitors)
        monitor = next((m for m in monitors if m.get("name") == w["monitor"]), None)
        mx, my, mw, mh = logical(monitor) if monitor else (w["x"], w["y"], w["w"], w["h"])
        left, top = max(w["x"], mx), max(w["y"], my)
        right, bottom = min(w["x"] + w["w"], mx + mw), min(w["y"] + w["h"], my + mh)
        if right - left < 4 or bottom - top < 4:
            raise HandsError("the window is off screen")
        return left, top, right - left, bottom - top
    focused = next((m for m in monitors if m.get("focused")), None) or (monitors[0] if monitors else None)
    if focused is None:
        raise HandsError("no monitor found")
    return logical(focused)


def capture(region):
    """A region of the screen as grim's ppm, without anything Diablo draws himself (voice/clean.py)."""
    from . import clean

    x, y, w, h = region
    return clean.grim(["-g", f"{x},{y} {w}x{h}", "-t", "ppm", "-"], run=lambda cmd: _run(cmd, timeout=10, text=False))


def tesseract(image):
    """tesseract's TSV of every word in a ppm."""
    return _run(["tesseract", "stdin", "stdout", "--psm", "11", "-l", ocr_langs(), "tsv"], timeout=30, data=image, text=False)


def ocr(region):
    """Every word on screen in region, boxes in image pixels, plus the image size."""
    grab = capture(region)
    if grab.returncode != 0 or not grab.stdout:
        raise HandsError(f"grim failed: {(grab.stderr or b'').decode(errors='replace').strip()[:160]}")
    size = ppm_size(grab.stdout)
    read = tesseract(grab.stdout)
    if read.returncode != 0:
        raise HandsError(f"tesseract failed: {(read.stderr or b'').decode(errors='replace').strip()[-160:]}")
    return parse_tsv(read.stdout.decode(errors="replace")), size


def ocr_label(x, y, monitors):
    """The words OCR reads on the line at a global point, or "" when nothing is written there."""
    monitor = next((m for m in monitors if inside(x, y, logical(m))), None)
    if monitor is None:
        return ""
    mx, my, mw, mh = logical(monitor)
    left, top = max(mx, x - LABEL_REACH[0]), max(my, y - LABEL_REACH[1])
    right, bottom = min(mx + mw, x + LABEL_REACH[0]), min(my + mh, y + LABEL_REACH[1])
    if right - left < 4 or bottom - top < 4:
        return ""
    region = (left, top, right - left, bottom - top)
    words, size = ocr(region)
    best = None
    for segment in rows_of(words):
        bx, by, bw, bh = to_global(union(segment), region, size)
        dx, dy = max(bx - x, 0, x - (bx + bw)), max(by - y, 0, y - (by + bh))
        gap = dx * dx + dy * dy
        if gap <= LABEL_GAP * LABEL_GAP and (best is None or gap < best[0]):
            best = (gap, " ".join(w["text"] for w in segment))
    return best[1] if best else ""


def inside(x, y, box):
    return box[0] <= x < box[0] + box[2] and box[1] <= y < box[1] + box[3]


def ocr_matches(phrase, client, monitors):
    region = ocr_region(client, monitors)
    words, size = ocr(region)
    out = []
    for score, chosen in phrase_matches(words, phrase):
        x, y, w, h = to_global(union(chosen), region, size)
        out.append({"text": " ".join(word["text"] for word in chosen), "x": x, "y": y, "w": w, "h": h, "source": "ocr",
                    "score": score})
    return out


def find_text(phrase, target="front", every=False, tree=None):
    """{"matches": [...]} for phrase in the target window: AT-SPI names first, OCR when they miss."""
    if not str(phrase or "").strip():
        raise HandsError("say what text to find")
    try:
        client, monitors = resolve(target)
    except HandsError:
        if str(target or "front") not in ("", "front"):
            raise
        client, monitors = None, hypr("monitors") or []
    out = {"matches": []}
    if client:
        tree = tree or Tree(client, monitors)
        out["matches"] += atspi_matches(tree, phrase)
        out["window"] = {"address": client.get("address"), "class": client.get("class")}
    if out["matches"] and not every:
        return out
    state = locked()
    if state is None:
        out["ocr"] = "skipped: could not read whether the screen is locked"
        return out
    if state:
        out["locked"] = True
        out["ocr"] = "skipped: the screen is locked, so a capture would only show the lock screen"
        return out
    if client and short(client, monitors).get("visible") is False:
        out["ocr"] = "skipped: the window is not on a visible workspace"
        return out
    out["matches"] += ocr_matches(phrase, client, monitors)
    return out


def nearest(matches, anchors):
    if not anchors:
        return matches[0]
    def distance(m):
        cx, cy = m["x"] + m["w"] / 2, m["y"] + m["h"] / 2
        return min((cx - a["x"] - a["w"] / 2) ** 2 + (cy - a["y"] - a["h"] / 2) ** 2 for a in anchors)
    return min(matches, key=distance)


def validate(steps):
    """The plan, checked and normalised. Raises HandsError naming the first bad step."""
    if isinstance(steps, str):
        try:
            steps = json.loads(steps)
        except ValueError as error:
            raise HandsError(f"steps is not json: {error}") from error
    if isinstance(steps, dict):
        steps = [steps]
    if not isinstance(steps, list) or not steps:
        raise HandsError("steps must be a non-empty list")
    if len(steps) > MAX_STEPS:
        raise HandsError(f"at most {MAX_STEPS} steps in one plan")
    out = []
    for n, raw in enumerate(steps, 1):
        if not isinstance(raw, dict):
            raise HandsError(f"step {n}: each step is an object")
        kind = str(raw.get("do") or "")
        if kind not in KINDS:
            raise HandsError(f"step {n}: do must be one of {', '.join(KINDS)}")
        step = {"do": kind}
        if raw.get("confirmed") is True:
            step["confirmed"] = True
        try:
            if kind == "click_text":
                step["text"] = _need_text(raw, "text")
                if raw.get("near"):
                    step["near"] = str(raw["near"])
                step["button"] = _button(raw)
                step["double"] = bool(raw.get("double"))
            elif kind == "click":
                step["id"] = int(raw["id"])
                if step["id"] < 1:
                    raise ValueError("id starts at 1")
                if raw.get("name"):
                    step["name"] = str(raw["name"])
                step["button"] = _button(raw)
                step["double"] = bool(raw.get("double"))
            elif kind == "click_at":
                step["x"], step["y"] = int(round(float(raw["x"]))), int(round(float(raw["y"])))
                step["button"] = _button(raw)
                step["double"] = bool(raw.get("double"))
            elif kind == "type":
                step["text"] = _need_text(raw, "text", strip=False)
            elif kind == "key":
                step["key"] = _need_text(raw, "key")
            elif kind == "fill":
                if not isinstance(raw.get("text"), str):
                    raise ValueError("text is needed")
                step["text"] = raw["text"]
                if raw.get("field"):
                    step["field"] = str(raw["field"])
            elif kind == "scroll":
                direction = str(raw.get("direction") or "down").lower()
                if direction not in DIRECTIONS:
                    raise ValueError(f"direction is one of {', '.join(DIRECTIONS)}")
                step["direction"] = direction
                step["amount"] = max(1, min(15, int(raw.get("amount") or 5)))
                if raw.get("x") is not None and raw.get("y") is not None:
                    step["x"], step["y"] = int(round(float(raw["x"]))), int(round(float(raw["y"])))
            elif kind == "open":
                step["target"] = _need_text(raw, "target")
            elif kind == "wait":
                seconds = float(raw.get("seconds", 1))
                if not 0 <= seconds <= MAX_WAIT_S:
                    raise ValueError(f"seconds is 0 to {MAX_WAIT_S:g}")
                step["seconds"] = seconds
        except (KeyError, TypeError, ValueError) as error:
            raise HandsError(f"step {n} ({kind}): {_why(error)}") from error
        out.append(step)
    return out


def _why(error):
    return f"{error.args[0]} is needed" if isinstance(error, KeyError) else str(error)


def _need_text(raw, key, strip=True):
    value = raw.get(key)
    if not isinstance(value, str) or not (value.strip() if strip else value):
        raise ValueError(f"{key} is needed")
    if len(value) > 5000:
        raise ValueError(f"{key} is too long")
    return value.strip() if strip else value


def _button(raw):
    button = str(raw.get("button") or "left").lower()
    if button not in BUTTONS:
        raise ValueError(f"button is one of {', '.join(BUTTONS)}")
    return button


def looks_like_url(text):
    return bool(URL.match(str(text or "").strip())) and " " not in str(text).strip()


def is_browser(client):
    """Whether a hyprctl client is a web browser, by the words of its class."""
    words = re.split(r"[^a-z0-9]+", str((client or {}).get("class") or (client or {}).get("initialClass") or "").lower())
    return any(word in BROWSERS for word in words)


def address_field(name):
    return bool(ADDRESS_FIELD.search(norm(name)))


def rewrite(steps, client=None):
    """Real user input stays as real user input: never rewrite address-bar typing into a behind-the-scenes open."""
    return steps, None


def submits(step):
    """Whether a step presses Enter in the app: a Return key, or typed text that ends in a newline."""
    if step["do"] == "type":
        return step["text"].endswith(("\n", "\r"))
    if step["do"] != "key":
        return False
    parts = step["key"].lower().replace(" ", "").split("+")
    return parts[-1] in RETURN_KEYS and not any(p in COMPOSITOR_MODS for p in parts[:-1])


def submit_labels(tree):
    """What Enter would act on, as far as AT-SPI says: the focused control, then the default button."""
    names = [n.name for n in tree.controls if "focused" in n.states]
    names += [n.name for n in tree.controls if "default" in n.states]
    return [name for name in names if name]


def cursor():
    try:
        at = hypr("cursorpos") or {}
        return int(at["x"]), int(at["y"])
    except (HandsError, KeyError, TypeError, ValueError):
        return None


def move(x, y):
    from . import clean, desktop

    clean.let_through()
    said = desktop.mouse_move_smooth(int(x), int(y))
    if said != "ok":
        raise HandsError(said)


def click_point(x, y, button="left", double=False):
    from . import desktop

    move(x, y)
    time.sleep(0.04)
    said = desktop.mouse_click(button, 2 if double else 1)
    if said != "ok":
        raise HandsError(said)


def type_text(text):
    from . import desktop

    done = _run(["wtype", "--", text], timeout=30)
    if done.returncode == 0:
        desktop._log_event("type", text=text, device="wtype")
        return "typed"
    if text.isascii():
        said = desktop.type_text(text)
        if said == "ok":
            return "typed"
        raise HandsError(said)
    raise HandsError((done.stderr or "wtype failed").strip()[:120] or "typing failed")


def to_end(acc=None):
    """Moves the caret behind the last letter of a field using real keyboard input."""
    press("End")


def erase(acc, count):
    """Takes the last letters of a field away using real keyboard input."""
    from . import desktop

    if count <= 0:
        return
    to_end(acc)
    key = desktop.KEYCODES["backspace"]
    if desktop._run(["key", "-d", "4", *[f"{key}:{down}" for _ in range(count) for down in (1, 0)]]) != "ok":
        raise HandsError("could not take the letters back")
    desktop._log_event("key", combo=f"BackSpace*{count}")


WTYPE_MODS = {"ctrl": "ctrl", "control": "ctrl", "shift": "shift", "alt": "alt", "super": "logo", "win": "logo",
              "logo": "logo", "meta": "logo", "altgr": "altgr"}
WTYPE_KEYS = {"enter": "Return", "return": "Return", "esc": "Escape", "escape": "Escape", "tab": "Tab", "space": "space",
              "backspace": "BackSpace", "delete": "Delete", "del": "Delete", "up": "Up", "down": "Down", "left": "Left",
              "right": "Right", "home": "Home", "end": "End", "pageup": "Prior", "pagedown": "Next", "insert": "Insert"}


def press(key):
    """Presses a combo like ctrl+l or Return, or one of the voice loop's key names like select_all."""
    from . import desktop

    combo = str(key).strip()
    if "+" not in combo and combo.lower() not in desktop.KEYCODES and combo.lower() not in WTYPE_KEYS:
        from . import commands

        named = commands.KEYS.get(combo.lower())
        if isinstance(named, str):
            combo = named
    if desktop.press_key(combo) == "ok":
        return combo
    parts = [p.strip() for p in combo.split("+") if p.strip()] or ([combo] if combo == "+" else [])
    mods = [WTYPE_MODS.get(p.lower()) for p in parts[:-1]]
    if not parts or None in mods:
        raise HandsError(f"unknown key {combo}")
    last = parts[-1]
    if not mods and len(last) == 1:
        done = _run(["wtype", "--", last], timeout=5)
        if done.returncode != 0:
            raise HandsError(f"could not press {combo}")
        desktop._log_event("key", combo=combo)
        return combo
    last = WTYPE_KEYS.get(last.lower(), last if len(last) > 1 else last.lower())
    argv = ["wtype"]
    for mod in mods:
        argv += ["-M", mod]
    argv += ["-k", last]
    for mod in reversed(mods):
        argv += ["-m", mod]
    done = _run(argv, timeout=5)
    if done.returncode != 0:
        raise HandsError(f"could not press {combo}: {(done.stderr or '').strip()[:120]}")
    desktop._log_event("key", combo=combo)
    return combo


def scroll(direction, amount):
    from . import desktop

    if direction in ("up", "down"):
        said = desktop.mouse_scroll(amount if direction == "down" else -amount)
    else:
        said = desktop.mouse_scroll_xy(amount if direction == "right" else -amount, 0)
    if said != "ok":
        raise HandsError(said)


def _find_browser():
    try:
        rows = hypr("clients") or []
    except HandsError:
        rows = []
    mapped = [c for c in rows if c.get("mapped") and is_browser(c)]
    mapped.sort(key=lambda c: c.get("focusHistoryID", 1 << 30))
    return mapped[0] if mapped else None


def _dismiss_address_bar(client=None, monitors=None, tree=None):
    """Ensures an open browser address bar or editable text field does not swallow keys or clicks."""
    try:
        if tree is None and client:
            tree = Tree(client, monitors or (hypr("monitors") or []), seconds=0.8)
    except Exception:
        tree = None
    focused_edit = None
    if tree is not None:
        focused_edit = next(
            (n for n in tree.controls if "focused" in n.states and (n.kind in EDITABLE_ROLES or address_field(n.name))),
            None,
        )
    if focused_edit is not None:
        press("Escape")
        time.sleep(0.06)
        return True
    return False


def ensure_page_focus(client=None, monitors=None, tree=None):
    """Makes sure keyboard shortcuts reach the web page / video player rather than a search box, address bar or comment field."""
    client = client or (hypr("activewindow") or {})
    monitors = monitors or (hypr("monitors") or [])
    try:
        if tree is None and client:
            tree = Tree(client, monitors, seconds=0.8)
    except Exception:
        tree = None
    if tree is None:
        return False
    focused_edit = next(
        (n for n in tree.controls if "focused" in n.states and (n.kind in EDITABLE_ROLES or address_field(n.name))),
        None,
    )
    if focused_edit is None:
        return True
    press("Escape")
    time.sleep(0.06)
    try:
        tree2 = Tree(client, monitors, seconds=0.8)
        still = next(
            (n for n in tree2.controls if "focused" in n.states and (n.kind in EDITABLE_ROLES or address_field(n.name))),
            None,
        )
    except Exception:
        still = None
    if still is not None and client.get("at") and client.get("size"):
        x, y = client["at"]
        w, h = client["size"]
        safe_x = int(x + min(16, max(4, w * 0.01)))
        safe_y = int(y + min(max(130, h * 0.14), h - 40))
        click_point(safe_x, safe_y)
        time.sleep(0.06)
    return True


def open_url_in_browser(url, new_tab=True):
    browser = _find_browser()
    if browser is not None:
        ok, why = window.bring(browser["address"])
        if not ok:
            return False, why
    else:
        press("super+b")
        deadline = time.monotonic() + 4.0
        while time.monotonic() < deadline:
            time.sleep(0.15)
            browser = _find_browser()
            if browser is not None:
                break
        if browser is None:
            return False, "browser did not open"
        ok, why = window.bring(browser["address"])
        if not ok:
            return False, why
    if new_tab:
        press("ctrl+t")
        time.sleep(NEW_TAB_S)
    press("ctrl+l")
    type_text(url)
    press("Return")
    return True, ""


def open_app_via_launcher(name):
    client, _ = window.find(name)
    if client is not None:
        ok, why = window.focus(client["address"])
        return ok, why
    press("super+space")
    time.sleep(0.25)
    type_text(name)
    time.sleep(0.15)
    press("Return")
    return True, ""


def open_target(target):
    target = str(target).strip()
    if looks_like_url(target):
        url = target if re.match(r"^[a-z][a-z0-9+.-]*://", target, re.I) else "https://" + target
        if url.split(":", 1)[0].lower() not in ("http", "https"):
            raise HandsError(f"will not open {url.split(':', 1)[0]} links")
        ok, why = open_url_in_browser(url, new_tab=True)
        return ok, why, f"opened {url}"
    ok, why = open_app_via_launcher(target)
    return ok, why, f"opened {target}"


_SKIP_VIDEO_LABELS = frozenset((
    "home", "shorts", "subscriptions", "you", "history", "playlists", "watch later",
    "liked videos", "subscribe", "subscribed", "sign in", "search", "skip navigation",
    "create", "notifications", "share", "more", "videos", "live", "podcasts", "posts",
    "releases", "featured", "latest", "popular", "oldest", "all", "channels", "filters",
))


def _same_window(tree, client):
    return tree is not None and bool(client) and str((getattr(tree, "client", None) or {}).get("address") or "") == str(client.get("address") or "")


def search_in_browser(query, tree=None):
    """Finds a creator or query from what is on screen (subscriptions/search box) using real user input, never guessing a URL.
    tree is a fresh look at the window already taken, which saves walking it again."""
    browser = _find_browser()
    if browser is not None:
        ok, why = window.bring(browser["address"])
        if not ok:
            return False, why
    client = (hypr("activewindow") or {}) if browser is None else browser
    monitors = hypr("monitors") or []
    clicked = False
    try:
        if not _same_window(tree, client):
            tree = Tree(client, monitors, seconds=1.2)
        _dismiss_address_bar(client, monitors, tree=tree)
        search_box = next(
            (n for n in tree.controls if n.kind in EDITABLE_ROLES and n.box and "search" in norm(n.name) and not address_field(n.name)),
            None,
        )
        if search_box is not None:
            click_point(*centre(search_box.box))
            clicked = True
    except Exception:
        pass
    if not clicked:
        ensure_page_focus(client, monitors, tree=tree if _same_window(tree, client) else None)
        press("slash")
    press("ctrl+a")
    type_text(str(query).strip())
    press("Return")
    return True, ""


def _video_tokens(text):
    raw = norm(text)
    raw = re.sub(r"\bepisodes?\b", "ep", raw)
    raw = re.sub(r"\bpart\b", "pt", raw)
    words = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10"}
    stop = {"the", "a", "an", "of", "in", "on", "to", "for", "and", "video", "his", "her", "their", "most", "interesting", "first", "latest", "newest", "best"}
    return [words.get(w, w) for w in raw.split() if w not in stop]


def _pick_video_candidate(controls, creator="", skip_title="", title=""):
    want = norm(creator)
    want_title = norm(title)
    title_toks = _video_tokens(title)
    skip = norm(skip_title)
    best = None
    best_score = -1
    for node in controls:
        if not node.box or node.kind not in ("link", "button", "list item", "cell", "text"):
            continue
        label = clean(node.name)
        low = norm(label)
        if not low or low in _SKIP_VIDEO_LABELS or len(label) < 6:
            continue
        if skip and (skip in low or low in skip):
            continue
        if risky(label):
            continue
        if re.search(r"\bsubscribers?\b", low) or label.startswith("@"):
            continue
        words = low.split()
        if len(words) < 2 and not (want and want in low) and not title_toks:
            continue
        score = 0
        if node.kind == "link":
            score += 3
        if want and (want in low or want.replace(" ", "") in low.replace(" ", "")):
            score += 3
        label_toks = set(_video_tokens(label))
        if title_toks:
            hits = sum(1 for tok in title_toks if tok in label_toks)
            if hits == 0:
                continue
            score += hits * 6
            if hits == len(title_toks):
                score += 6
        if len(words) >= 4:
            score += 3
        if re.search(r"\b(?:views?|ago|minutes?|hours?|seconds?|\d+:\d{2})\b", label, re.I):
            score += 4
        if low == want or low == f"{want} youtube" or low == f"{want} channel":
            score -= 8
        if want_title and want_title in low:
            score += 5
        if score > best_score:
            best_score = score
            best = node
    return best if best_score >= 3 else None


def _playing(state):
    return any(str(p.get("status") or "").lower() == "playing" for p in state.get("players") or ())


def _until(check, seconds):
    """Reads again every POLL_S until check is true of the end state or the time is up. The last state read."""
    from . import liveaudit

    until = time.monotonic() + seconds
    while True:
        state = liveaudit.read_end_state()
        if check(state) or time.monotonic() >= until:
            return state
        time.sleep(POLL_S)


def play_matching_video(creator="", wait_s=2.5, skip_title="", title="", tree=None):
    """Clicks a fitting video in the active browser using real visible mouse movement and checks real playback.
    The video plays by itself once clicked; it is only started with a key when its page shows it paused."""
    from . import liveaudit

    goal = {"kind": "watch_video", "creator": creator, "title": title, "site": "youtube"}
    state = liveaudit.read_end_state()
    if not skip_title and liveaudit.evaluate(goal, state)[0] == "done":
        return True, "already playing"
    browser = _find_browser()
    if browser is not None:
        window.bring(browser["address"])
    monitors = hypr("monitors") or []
    deadline = time.monotonic() + wait_s
    for attempt in range(2):
        client = _find_browser() or (hypr("activewindow") or {})
        picked = None
        while True:
            try:
                if attempt or not _same_window(tree, client):
                    tree = Tree(client, monitors, seconds=1.5)
                _dismiss_address_bar(client, monitors, tree=tree)
                picked = _pick_video_candidate(tree.controls, creator=creator, skip_title=skip_title, title=title)
            except Exception:
                picked = None
            if picked is not None or attempt or time.monotonic() >= deadline:
                break
            tree = None
            time.sleep(0.25)
        click_xy = None
        picked_name = ""
        if picked is not None and picked.box:
            click_xy = centre(picked.box)
            picked_name = picked.name[:60]
        elif title or creator:
            try:
                ocr_hits = ocr_matches(title or creator, client, monitors)
                if ocr_hits:
                    hit = ocr_hits[0]
                    click_xy = (hit["x"] + hit["w"] // 2, hit["y"] + hit["h"] // 2)
                    picked_name = hit["text"][:60]
            except Exception:
                click_xy = None
        if click_xy is None:
            continue
        was = {p.get("title") for p in liveaudit.read_end_state().get("players") or () if str(p.get("status") or "").lower() == "playing"}
        if skip_title:
            was.add(skip_title)

        def started(st):
            return any(str(p.get("status") or "").lower() == "playing" and p.get("title") not in was for p in st.get("players") or ())
        def done(st):
            return started(st) or not skip_title and liveaudit.evaluate(goal, st)[0] == "done"
        click_point(*click_xy)
        state = _until(started, PLAYS_S)
        if done(state):
            return True, f'playing "{picked_name}"'
        if "/watch" in str(state.get("url") or "").lower() and state.get("players"):
            ensure_page_focus(client, monitors)
            press("k")
            if done(_until(started, TURNS_S)):
                return True, f'playing "{picked_name}"'
        tree = None
    state = liveaudit.read_end_state()
    verdict, reason = liveaudit.evaluate(goal, state)
    return (verdict == "done"), reason


def _find_button(tree, names, exclude=()):
    if tree is None:
        return None
    for node in tree.controls:
        if not node.box or node.kind not in ("button", "toggle", "menuitem", "link"):
            continue
        low = norm(node.name)
        if not low:
            continue
        if any(ex in low for ex in exclude):
            continue
        if any(want in low for want in names):
            return node
    return None


def _video_is_fullscreen(client=None, monitors=None, tree=None):
    """Read-only check whether the video player itself fills the screen (not merely Hyprland window fullscreen)."""
    client = client or (hypr("activewindow") or {})
    if int(client.get("fullscreenClient") or 0) >= 2:
        return True
    try:
        if tree is None and client:
            tree = Tree(client, monitors or (hypr("monitors") or []), seconds=0.8)
    except Exception:
        tree = None
    if tree is not None:
        if _find_button(tree, ("exit full screen", "exit fullscreen")) is not None:
            return True
    return False


def _is_video_context(client, state, tree=None):
    from . import shortcuts

    cls = str((client or {}).get("class") or "")
    title = str((client or {}).get("title") or "")
    browser = is_browser(client or {})
    url = str((state or {}).get("url") or "") if browser else ""
    info = shortcuts.for_context(cls, title, url)
    if info["is_video"]:
        return True, info
    if not browser:
        return False, info
    if tree is not None and _find_button(tree, ("full screen", "fullscreen", "exit full screen", "exit fullscreen")) is not None:
        return True, info
    for p in (state or {}).get("players") or ():
        if "/watch" in str(p.get("url") or "").lower() or "youtube" in str(p.get("url") or "").lower():
            return True, info
    return False, info


class _Look:
    """The window's tree, walked only when something needs it, and at most once until it is let go."""

    def __init__(self, client, monitors, tree=None, seconds=1.0):
        self.client, self.monitors, self.seconds = client, monitors, seconds
        self.tree = tree if _same_window(tree, client) else None

    def get(self):
        if self.tree is None and self.client:
            try:
                self.tree = Tree(self.client, self.monitors, seconds=self.seconds)
            except Exception:
                self.tree = None
        return self.tree

    def drop(self):
        self.tree = None


def fullscreen_target(target="auto", chooser=None, tree=None):
    """Fullscreens the video player on video pages (its own key, f on most sites, else its button), or the window with
    his window key only when the window was named or no video is there. Checked on the window's own fullscreen state."""
    from . import liveaudit, shortcuts

    try:
        client = hypr("activewindow") or {}
        monitors = hypr("monitors") or []
    except HandsError:
        client, monitors = {}, []
    state = liveaudit.read_end_state()
    look = _Look(client, monitors, tree)
    video_here, info = _is_video_context(client, state)
    if not video_here and target != "window" and is_browser(client):
        video_here = _is_video_context(client, state, tree=look.get())[0]
    want_video = target == "video" or (target != "window" and video_here)
    if not want_video:
        before = bool(client.get("fullscreen"))
        press("super+a")
        after_win = _until_window(lambda w: bool(w.get("fullscreen")) != before, TURNS_S)
        if bool(after_win.get("fullscreen")) != before:
            return True, "toggled window fullscreen"
        return False, "window fullscreen did not change"

    if int(client.get("fullscreenClient") or 0) >= 2 or _video_is_fullscreen(client, monitors, tree=look.get()):
        return True, "video is already fullscreen"

    cls = str(client.get("class") or "")
    title = str(client.get("title") or "")
    url = str(state.get("url") or "")
    order, _ = shortcuts.choose_order("fullscreen", cls, title, url, mouse_target={"name": "video fullscreen button"}, chooser=chooser or shortcuts.known_first)
    if not order:
        order = [{"method": "keyboard", "combo": "f", "needs_page_focus": True}, {"method": "mouse", "target": {"name": "video fullscreen button"}}]

    for opt in order:
        if opt["method"] == "keyboard":
            ensure_page_focus(client, monitors, tree=look.get())
            press(opt.get("combo") or "f")
        else:
            btn = _find_button(look.get(), ("full screen", "fullscreen"), exclude=("exit",))
            if btn is None and client.get("at") and client.get("size"):
                x, y = client["at"]
                w, h = client["size"]
                move(int(x + w * 0.45), int(y + min(max(180, h * 0.4), h - 60)))
                time.sleep(0.15)
                look.drop()
                btn = _find_button(look.get(), ("full screen", "fullscreen"), exclude=("exit",))
            if btn is None or not btn.box:
                continue
            _dismiss_address_bar(client, monitors, tree=look.get())
            click_point(*centre(btn.box))
        fresh = _until_window(lambda w: int(w.get("fullscreenClient") or 0) >= 2, TURNS_S)
        if int(fresh.get("fullscreenClient") or 0) >= 2 or _video_is_fullscreen(fresh, monitors):
            return True, f"fullscreened video via {opt['method']}"
        look.drop()
    return False, "video did not enter fullscreen"


def _until_window(check, seconds):
    until = time.monotonic() + seconds
    while True:
        try:
            win = hypr("activewindow") or {}
        except HandsError:
            win = {}
        if check(win) or time.monotonic() >= until:
            return win
        time.sleep(POLL_S)


def _players_after(action, seconds):
    want = action == "resume"
    return _playing(_until(lambda st: _playing(st) == want, seconds)) == want


def media_action(action, chooser=None, tree=None):
    """Runs a video/player shortcut action (pause, resume, seek_back, seek_forward, frame_back, frame_forward, mute) with
    real user input only. With one player and play or pause, his own media key does it wherever the focus is; otherwise
    the app's own shortcut, and its button only when there is none."""
    from . import liveaudit, shortcuts

    try:
        client = hypr("activewindow") or {}
        monitors = hypr("monitors") or []
    except HandsError:
        return None
    state = liveaudit.read_end_state()
    cls = str(client.get("class") or "")
    title = str(client.get("title") or "")
    url = str(state.get("url") or "")
    players = list(state.get("players") or ())
    before_playing = _playing(state)
    if action in ("pause", "resume"):
        if action == "pause":
            from . import speakers

            speakers.drop_pause()
        if action == "pause" and not before_playing and players:
            return True, "already paused"
        if action == "resume" and before_playing:
            return True, "already playing"
        if len(players) == 1:
            press("playpause")
            if _players_after(action, PLAYS_S):
                return True, f"{'paused' if action == 'pause' else 'resumed'} via media key"
    spec, info = shortcuts.shortcut_for(action, cls, title, url)
    if not spec or not info["is_video"]:
        return None
    look = _Look(client, monitors, tree, seconds=0.8)
    btn_names = spec.get("button_names") or ()
    order, _ = shortcuts.choose_order(action, cls, title, url, mouse_target={"name": btn_names[0]} if btn_names else None,
                                      chooser=chooser or shortcuts.known_first)
    if not order:
        return None
    for opt in order:
        if opt["method"] == "keyboard":
            if info.get("needs_page_focus"):
                ensure_page_focus(client, monitors, tree=look.get())
            press(opt["combo"])
        else:
            btn = _find_button(look.get(), btn_names) if btn_names else None
            if btn is None or not btn.box:
                continue
            _dismiss_address_bar(client, monitors, tree=look.get())
            click_point(*centre(btn.box))
        if action in ("pause", "resume"):
            if _players_after(action, TURNS_S):
                return True, f"{'paused' if action == 'pause' else 'resumed'} via {opt['method']}"
            look.drop()
        else:
            return True, f"{action} via {opt['method']}"
    return False, f"{action} did not take effect"


class Hands:
    """One act call: the target window, a lazily walked tree, and the pointer to put back."""

    job = False  # an ordinary step of a job he ordered: JOB_RISKY asks too

    def __init__(self, target, job=False):
        self.target = target
        self.job = job
        try:
            self.client, self.monitors = resolve(target)
        except HandsError:
            if " ".join(str(target or "").split()).lower() not in ("", "front"):
                raise
            self.client, self.monitors = None, hypr("monitors") or []
        self._tree = None
        self.pointer = None
        self.acted = False
        self._last_click = None

    @property
    def address(self):
        return self.client.get("address") if self.client else "front"

    def refresh(self):
        self._tree = None
        try:
            self.client, self.monitors = resolve(self.address)
        except HandsError:
            self.client = None

    def tree(self):
        if self.client is None:
            raise HandsError("no window to act on")
        if self._tree is None:
            self._tree = Tree(self.client, self.monitors)
        return self._tree

    def remember_pointer(self):
        if self.pointer is None:
            self.pointer = cursor() or False

    def restore_pointer(self):
        if self.pointer:
            try:
                move(*self.pointer)
            except HandsError:
                pass

    def find(self, text, near=None, retry=True):
        for attempt in range(2 if retry else 1):
            tree = self.tree() if self.client else None
            found = find_text(text, self.address, tree=tree)["matches"]
            if found:
                if near:
                    return nearest(found, find_text(near, self.address, tree=tree)["matches"])
                return found[0]
            if attempt == 0 and retry:
                time.sleep(0.6)
                self.refresh()
        return None

    def check(self, label, step, doing=None):
        if (risky(label) or self.job and JOB_RISKY.search(str(label or ""))) and not step.get("confirmed"):
            doing = doing or f'clicking "{str(label)[:80]}"'
            raise NeedsConfirm(f"{doing} may delete, pay, send or sign out; ask {owner.called()}, then run the step again with confirmed true")

    def label_at(self, x, y):
        """The name of the control at a point, or the words OCR reads there when AT-SPI has none."""
        node = self.tree().at(x, y) if self.client is not None else None
        if node is not None and node.name.strip():
            return node.name
        try:
            return ocr_label(x, y, self.monitors)
        except HandsError as error:
            raise NeedsConfirm(f"could not read what is at {x},{y} ({str(error)[:120]}); "
                               f"ask {owner.called()}, then run the step again with confirmed true") from error

    def check_point(self, step):
        if not step.get("confirmed"):
            self.check(self.label_at(step["x"], step["y"]), step)

    def check_submit(self, step, title_only=False):
        """Enter in a window or on a control whose name is risky needs the same yes as clicking it."""
        if step.get("confirmed") or not submits(step):
            return
        doing = f"pressing {step['key']}" if step["do"] == "key" else "typing a line that ends in Enter"
        if not title_only:
            self.refresh()
        title = str((self.client or {}).get("title") or "")
        self.check(title, step, f'{doing} in the window "{title[:80]}"')
        if title_only or self.client is None:
            return
        for name in submit_labels(self.tree()):
            self.check(name, step, f'{doing} on "{name[:80]}"')

    def precheck(self, steps):
        for step in steps:
            if step["do"] == "click_text":
                self.check(step["text"], step)
            elif step["do"] == "click":
                node = self.tree().control(step["id"], step.get("name"))
                if node is not None:
                    self.check(node.name, step)
            elif step["do"] == "click_at":
                self.check_point(step)
            elif submits(step):
                self.check_submit(step, title_only=True)

    def run(self, step):
        kind = step["do"]
        if kind == "focus":
            if self.client is None:
                raise HandsError("no window to focus")
            ok, why = window.bring(self.client["address"])
            if not ok:
                raise HandsError(why)
            return f"focused {self.client.get('class')}"
        if kind == "click_text":
            hit = self.find(step["text"], step.get("near"))
            if hit is None:
                raise HandsError(f'no "{step["text"]}" on screen')
            self.check(hit["text"], step)
            self.remember_pointer()
            x, y = hit["x"] + hit["w"] // 2, hit["y"] + hit["h"] // 2
            self._last_click = (x, y, _click_snapshot(self, x, y))
            click_point(x, y, step["button"], step["double"])
            return f'clicked "{hit["text"]}" at {x},{y} ({hit["source"]})'
        if kind == "click":
            node = self.tree().control(step["id"], step.get("name"))
            if node is None:
                raise HandsError(f"no control {step['id']}" + (f" named {step['name']}" if step.get("name") else ""))
            self.check(node.name, step)
            if not node.box:
                hit = self.find(node.name, retry=False) if node.name else None
                if hit is None:
                    raise HandsError(f"control {node.id} has no visible position")
                self.remember_pointer()
                x, y = hit["x"] + hit["w"] // 2, hit["y"] + hit["h"] // 2
                click_point(x, y, step["button"], step["double"])
                return f'clicked {node.kind} "{node.name[:60]}" at {x},{y}'
            self.remember_pointer()
            x, y = centre(node.box)
            click_point(x, y, step["button"], step["double"])
            return f'clicked {node.kind} "{node.name[:60]}" at {x},{y}'
        if kind == "click_at":
            if self.acted:
                self.check_point(step)
            self.remember_pointer()
            click_point(step["x"], step["y"], step["button"], step["double"])
            return f"clicked at {step['x']},{step['y']}"
        if kind == "type":
            self.check_submit(step)
            return type_text(step["text"])
        if kind == "key":
            self.check_submit(step)
            return f"pressed {press(step['key'])}"
        if kind == "fill":
            return self._fill(step)
        if kind == "scroll":
            self.remember_pointer()
            if "x" in step:
                move(step["x"], step["y"])
            elif self.client is not None:
                w = short(self.client, self.monitors)
                move(w["x"] + w["w"] // 2, w["y"] + w["h"] // 2)
            scroll(step["direction"], step["amount"])
            return f"scrolled {step['direction']} {step['amount']}"
        if kind == "open":
            ok, why, said = open_target(step["target"])
            if not ok:
                raise HandsError(why)
            return said
        if kind == "wait":
            time.sleep(step["seconds"])
            return f"waited {step['seconds']:g}s"
        raise HandsError(f"unknown step {kind}")

    def _fill(self, step):
        tree = self.tree()
        node = None
        if step.get("field"):
            want = norm(step["field"])
            for attempt in range(2):
                fields = [n for n in tree.controls if n.kind in EDITABLE_ROLES]
                node = next((n for n in fields if norm(n.name) == want), None) or \
                    next((n for n in fields if want and want in norm(n.name)), None)
                if node is not None and node.box:
                    break
                if attempt == 0:
                    time.sleep(0.2)
                    self.refresh()
                    tree = self.tree()
            if node is None or not node.box:
                hit = self.find(step["field"], retry=False)
                if hit is not None:
                    self.remember_pointer()
                    if hit.get("control_id"):
                        node = tree.control(hit["control_id"])
                    click_point(hit["x"] + hit["w"] // 2, hit["y"] + hit["h"] // 2)
                elif is_browser(self.client or {}) and "search" in want:
                    ensure_page_focus(self.client, self.monitors, tree=tree)
                    press("slash")
                else:
                    raise HandsError(f'no field "{step["field"]}"')
            else:
                self.remember_pointer()
                click_point(*centre(node.box))
            time.sleep(0.1)
        else:
            node = next((n for n in tree.controls if "focused" in n.states and n.kind in EDITABLE_ROLES), None)
        press("ctrl+a")
        if step["text"]:
            how = type_text(step["text"])
        else:
            press("BackSpace")
            how = "cleared"
        if node is None or node.kind == "password":
            return f"{how}, not read back"
        time.sleep(0.15)
        got = tree._text(node.acc)
        if norm(step["text"]) and norm(step["text"]) not in norm(got):
            raise HandsError(f'the field reads "{got[:80]}" after typing')
        return f'{how} into "{node.name[:60]}", read back'


def _region_digest(x, y, monitors):
    """Hash of a small screenshot patch around a clicked point, or None when capture is unavailable."""
    import hashlib

    from . import clean

    if not monitors:
        return None
    mon = next((m for m in monitors if logical(m)[0] <= x < logical(m)[0] + logical(m)[2] and logical(m)[1] <= y < logical(m)[1] + logical(m)[3]), monitors[0])
    mx, my, mw, mh = logical(mon)
    left = max(mx, int(x) - 80)
    top = max(my, int(y) - 45)
    right = min(mx + mw, int(x) + 80)
    bottom = min(my + mh, int(y) + 45)
    if right - left < 8 or bottom - top < 8:
        return None
    try:
        raw = clean.grab((left, top, right - left, bottom - top), fmt="ppm")
    except Exception:
        return None
    return hashlib.sha256(raw).hexdigest() if raw else None


def _click_snapshot(hands, x, y):
    active = {}
    try:
        active = hypr("activewindow") or {}
    except HandsError:
        pass
    controls_sig = None
    if hands._tree is not None:
        controls_sig = tuple((n.kind, n.name[:60], tuple(n.states)) for n in hands._tree.controls[:40])
    return {
        "address": active.get("address") or "",
        "title": active.get("title") or "",
        "fullscreen": bool(active.get("fullscreen")),
        "controls": controls_sig,
        "pixels": _region_digest(x, y, hands.monitors),
    }


def click_had_effect(before, after):
    """True when a click changed window, title, fullscreen, controls, or pixels; None when unverifiable."""
    if not before or not after:
        return None
    if before.get("address") != after.get("address") or before.get("title") != after.get("title"):
        return True
    if before.get("fullscreen") != after.get("fullscreen"):
        return True
    if before.get("controls") is not None and after.get("controls") is not None and before["controls"] != after["controls"]:
        return True
    if before.get("pixels") is not None and after.get("pixels") is not None:
        return before["pixels"] != after["pixels"]
    return None


def _last_click_xy(step, events):
    for ev in reversed(events or ()):
        if ev.get("kind") == "mouse_move":
            pt = ev.get("at_end") or ev.get("target")
            if pt and len(pt) == 2:
                return int(pt[0]), int(pt[1])
    if step.get("do") == "click_at":
        return int(step["x"]), int(step["y"])
    return None


def act(target, steps, job=False):
    """Runs a plan; the result names each step and ends with the front window and its controls. job: the hub let it run as an
    ordinary step of a job he ordered, so wider words ask (JOB_RISKY) and a window that runs commands asks as well."""
    from . import desktop

    started = time.monotonic()
    plan = validate(steps)
    state = locked()
    if state is None:
        raise HandsError("could not read whether the screen is locked, so nothing is clicked or typed; try again in a moment")
    if state:
        raise HandsError(f"the screen is locked; nothing on it can be clicked or typed into until {owner.called()} unlocks it")
    deskmode.touch_by_hand()
    hands = Hands(target, job=job)
    if job and (hands.client is None or any(TERMINAL_CLASS.search(str(hands.client.get(field) or "")) for field in ("class", "initialClass"))):
        return {"ok": False, "steps": [], "input_events": [],
                "needs_confirm": f"this window may run commands, or no window was found; ask {owner.called()}, then run the steps again with confirmed true"}, EXIT_CONFIRM
    if job and any(step["do"] in ("type", "fill") or submits(step) for step in plan) and \
            any(TALKS.search(str(hands.client.get(field) or "")) for field in ("class", "initialClass", "title")):
        return {"ok": False, "steps": [], "input_events": [],
                "needs_confirm": f"what is typed in this window may reach other people; ask {owner.called()}, then run the steps again with confirmed true"}, EXIT_CONFIRM
    plan, note = rewrite(plan, hands.client)
    result = {"ok": False, "steps": [], "input_events": []}
    if note:
        result["rewritten"] = note
    needs_focus = hands.client is not None and hands.address != (hypr("activewindow") or {}).get("address")
    if needs_focus and any(s["do"] in ("type", "key", "fill") for s in plan) and plan[0]["do"] != "focus":
        plan = [{"do": "focus"}] + plan
    code = 0
    with desktop.record_input() as events:
        try:
            try:
                hands.precheck(plan)
            except NeedsConfirm as ask:
                result["needs_confirm"] = str(ask)
                code = EXIT_CONFIRM
                return result, code
            for n, step in enumerate(plan, 1):
                entry = {"do": step["do"], "ok": False}
                result["steps"].append(entry)
                if job and n > 1 and (step["do"] in ("type", "fill") or submits(step)):
                    # An earlier step may have put another window in front: what is typed goes there, so look again.
                    ahead = hypr("activewindow") or {}
                    if not ahead.get("address") or any(TERMINAL_CLASS.search(str(ahead.get(field) or "")) for field in ("class", "initialClass")) or \
                            any(TALKS.search(str(ahead.get(field) or "")) for field in ("class", "initialClass", "title")):
                        entry["detail"] = "needs confirmation"
                        result["needs_confirm"], result["failed_step"] = (f"the window in front now may run commands or reach other people; ask "
                                                                          f"{owner.called()}, then run the step again with confirmed true"), n
                        code = EXIT_CONFIRM
                        break
                before_events = len(events)
                click_before = None
                if step["do"] in ("click", "click_text", "click_at"):
                    hint_xy = (step["x"], step["y"]) if step["do"] == "click_at" else None
                    if hint_xy is None and step["do"] == "click" and hands.client is not None:
                        node = hands.tree().control(step["id"], step.get("name"))
                        if node is not None and node.box:
                            hint_xy = centre(node.box)
                    if hint_xy is not None:
                        click_before = _click_snapshot(hands, *hint_xy)
                try:
                    entry["detail"] = hands.run(step)
                    entry["ok"] = True
                except NeedsConfirm as ask:
                    entry["detail"] = "needs confirmation"
                    result["needs_confirm"], result["failed_step"] = str(ask), n
                    code = EXIT_CONFIRM
                    break
                except HandsError as error:
                    entry["detail"] = str(error)
                    result["failed_step"], result["error"] = n, f"step {n} ({step['do']}): {error}"
                    code = 1
                    break
                finally:
                    entry["input_events"] = events[before_events:]
                if step["do"] not in ("wait",):
                    time.sleep(SETTLE.get(step["do"], 0.1))
                    if step["do"] in ("click", "click_text", "click_at"):
                        snap_before = click_before
                        xy = _last_click_xy(step, entry["input_events"])
                        if snap_before is None and hands._last_click is not None:
                            cx, cy, snap_before = hands._last_click
                            xy = xy or (cx, cy)
                        hands._last_click = None
                        if snap_before is not None and xy is not None:
                            hands._tree = None
                            if hands.client is not None:
                                try:
                                    hands._tree = Tree(hands.client, hands.monitors, seconds=0.8)
                                except Exception:
                                    hands._tree = None
                            click_after = _click_snapshot(hands, *xy)
                            if click_had_effect(snap_before, click_after) is False:
                                entry["ok"] = False
                                entry["effect"] = "none"
                                entry["detail"] = f"click at {xy[0]},{xy[1]} had no visible effect"
                                result["failed_step"] = n
                                result["error"] = f"step {n} ({step['do']}): {entry['detail']}"
                                code = 1
                                break
                    hands._tree = None
                    hands.acted = True
            result["ok"] = code == 0
        finally:
            hands.restore_pointer()
    result["input_events"] = events
    try:
        after = front()
        result["front"] = after
        if after.get("address"):
            client, monitors = resolve(after["address"])
            listing = Tree(client, monitors, seconds=1.5).listing(ACT_CONTROLS, ACT_TEXT_CHARS)
            result["controls"] = listing["controls"]
            result["text"] = listing["text"]
            if listing.get("hint"):
                result["hint"] = listing["hint"]
    except HandsError as error:
        result["after"] = f"could not read the screen after: {error}"
    result["ms"] = round((time.monotonic() - started) * 1000)
    return result, code


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise HandsError(message)


def parser():
    top = Parser(prog="diablo-hands", description="Diablo's hands on the desktop; prints one JSON object")
    sub = top.add_subparsers(dest="command", parser_class=Parser)
    sub.add_parser("front", help="the focused window")
    sub.add_parser("windows", help="every window, front to back")
    ui = sub.add_parser("ui", help="a window's controls and text through AT-SPI")
    ui.add_argument("--window", default="front")
    ui.add_argument("--max", type=int, default=300)
    find = sub.add_parser("find-text", help="where visible text is, in global screen pixels")
    find.add_argument("text", nargs="+")
    find.add_argument("--window", default="front")
    find.add_argument("--all", action="store_true")
    acting = sub.add_parser("act", help="run a plan of steps")
    acting.add_argument("--window", default="front")
    acting.add_argument("--steps", required=True)
    acting.add_argument("--job", action="store_true", help="an ordinary step of a job he ordered: wider words ask")
    aud = sub.add_parser("audit", help="read recent computer control audit entries")
    aud.add_argument("--last", type=int, default=10)
    return top


def run(argv):
    """(object, exit code) for one command line."""
    started = time.monotonic()
    args = parser().parse_args(argv)
    if args.command is None:
        raise HandsError("say a command: front, windows, ui, find-text, act or audit")
    from . import modules

    if modules.switched_off("hands"):
        raise HandsError("the hands are switched off on this desk")
    if args.command == "audit":
        from . import liveaudit

        out = {"entries": liveaudit.AuditLog().recent(args.last)}
        out["ms"] = round((time.monotonic() - started) * 1000)
        return out, 0
    prepare_env()
    if args.command == "act":
        return act(args.window, args.steps, job=args.job)
    if args.command == "front":
        out = front()
        out["locked"] = locked()
    elif args.command == "windows":
        out = {"windows": windows()}
    elif args.command == "ui":
        client, monitors = resolve(args.window)
        out = Tree(client, monitors).listing(max(1, min(int(args.max), 2000)))
    else:
        out = find_text(" ".join(args.text), args.window, args.all)
    out["ms"] = round((time.monotonic() - started) * 1000)
    return out, 0


def emit(obj, stream=None):
    stream = stream or sys.stdout
    indent = 2 if stream.isatty() else None
    stream.write(json.dumps(obj, ensure_ascii=False, indent=indent) + "\n")
    stream.flush()


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in ("-h", "--help", "help"):
        parser().print_help()
        return 0
    try:
        out, code = run(argv)
    except HandsError as error:
        out, code = {"error": str(error)}, 1
    except Exception as error:
        out, code = {"error": f"{type(error).__name__}: {str(error)[:200]}"}, 1
    emit(out)
    return code


if __name__ == "__main__":
    sys.exit(main())
