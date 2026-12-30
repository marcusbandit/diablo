"""The meal card: a small card on Hyprland's overlay layer, centred over a light dim.

It asks whether he has eaten, shows the time since his last logged meal ticking live and what it
was, and gives him a focused text box that takes typing or dictation. Log posts the text to the
hub, which estimates the calories; Not yet closes it at once. It borrows the pushup card's
palette, Monocraft text and buttons, so the two look like one family.
"""

import json
import os
import signal
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "pushup"))

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

import pushup_ui as pu  # noqa: E402

LayerShell = pu.LayerShell
SLATE = pu.SLATE
ACCENT = SLATE["mid"]
EYEBROW = pu.EYEBROW_COLOR[0]
WIN = pu.WIN
STRINGS_FILE = HERE / "strings.json"
CARD_W = 620
ARM_DELAY = 1.0
LOGGED_FOR = 3.0
POST_TIMEOUT = 90


def strings():
    with open(STRINGS_FILE, encoding="utf-8") as handle:
        return json.load(handle)


def since_text(seconds, s):
    minutes = max(0, int(seconds // 60))
    days, rest = divmod(minutes, 24 * 60)
    hours, minutes = divmod(rest, 60)
    if days:
        return s["timer_days"].format(d=days, h=hours)
    if hours:
        return s["timer_hours"].format(h=hours, m=minutes)
    return s["timer_minutes"].format(m=minutes)


def when(ts, now):
    if now - ts < 20 * 3600:
        return time.strftime("%H:%M", time.localtime(ts))
    return time.strftime("%a %H:%M", time.localtime(ts))


def last_line(last, s, now):
    if not last:
        return s["never"]
    key = "last" if last.get("kcal") is not None else "last_no_kcal"
    return s[key].format(what=last.get("what") or "", kcal=last.get("kcal"), time=when(float(last["ts"]), now))


CSS = f"""
.backdrop {{ background-color: alpha({SLATE['bg0']}, 0.45); background-image: none; }}
.card {{ padding: 40px 48px 32px 48px; }}
entry.meal {{
    background-color: {SLATE['bg3']};
    color: {SLATE['fg10']};
    caret-color: {ACCENT};
    border: 2px solid {SLATE['bg5']};
    border-radius: 14px;
    padding: 12px 18px;
    min-height: 30px;
    font-size: 18px;
    box-shadow: none;
    outline: none;
}}
entry.meal:focus-within {{ border-color: alpha({ACCENT}, 0.85); }}
entry.meal placeholder {{ color: {SLATE['fg6']}; }}
.trouble {{ color: {SLATE['alarm']}; font-size: 16px; }}
.working {{ color: {SLATE['fg9']}; font-size: 18px; }}
button.primary .keycap {{ color: {SLATE['bg0']}; border-color: alpha({SLATE['bg0']}, 0.45); }}
button.later {{ background-color: transparent; color: {SLATE['fg8']}; font-weight: normal; }}
button.later:hover {{ color: {SLATE['fg10']}; background-color: alpha({SLATE['fg10']}, 0.06); }}
button.later .keycap {{ color: {SLATE['fg8']}; border-color: {SLATE['fg6']}; font-weight: normal; }}
window.shot {{ background-color: {SLATE['bg5']}; }}
"""


def post_meal(cfg, text, client_id=None, opener=urllib.request.urlopen):
    body = json.dumps({"text": text, "source": "desktop", "client_id": client_id}).encode()
    request = urllib.request.Request(f"{cfg['hub_url'].rstrip('/')}/v1/meals", data=body, method="POST",
                                     headers={"Content-Type": "application/json", "X-Diablo-Token": cfg["hub_token"]})
    with opener(request, timeout=POST_TIMEOUT) as reply:
        return json.loads(reply.read().decode())


class MealCard:
    def __init__(self, args, hub=None):
        self.args = args
        self.hub = hub or {}
        self.s = strings()
        self.last = json.loads(args.last) if args.last else None
        self.client_id = getattr(args, "client_id", None) or uuid.uuid4().hex
        self.result = None
        self.ready = False
        self.state = "ask"
        self.trouble = False
        self.monitor = None
        self.app = Gtk.Application(application_id=None, flags=0)
        self.app.connect("activate", self.build)

    def run(self):
        self.app.run([])
        if getattr(self, "failed", False):
            raise SystemExit(1)
        return self.result or {"result": "closed"}

    def finish(self, result):
        if self.result is None:
            self.result = result
        self.app.quit()

    def build(self, app):
        try:
            self.build_card(app)
        except Exception:
            self.failed = True
            app.quit()
            raise

    def place(self, win):
        if LayerShell and "Wayland" in type(Gdk.Display.get_default()).__name__ and LayerShell.is_supported():
            LayerShell.init_for_window(win)
            LayerShell.set_layer(win, LayerShell.Layer.OVERLAY)
            LayerShell.set_namespace(win, "mealcard")
            for edge in (LayerShell.Edge.TOP, LayerShell.Edge.BOTTOM, LayerShell.Edge.LEFT, LayerShell.Edge.RIGHT):
                LayerShell.set_anchor(win, edge, True)
            LayerShell.set_exclusive_zone(win, -1)
            LayerShell.set_keyboard_mode(win, LayerShell.KeyboardMode.EXCLUSIVE)
            name, _ = pu.focused_monitor()
            monitors = Gdk.Display.get_default().get_monitors()
            for i in range(monitors.get_n_items()):
                mon = monitors.get_item(i)
                if mon.get_connector() == name:
                    LayerShell.set_monitor(win, mon)
        else:
            win.set_decorated(False)
            w, h = (int(v) for v in os.environ.get("SHOT_SIZE", "1600,1000").split(","))
            win.set_default_size(w, h)
            if "Broadway" in type(Gdk.Display.get_default()).__name__:
                win.add_css_class("shot")
                win.maximize()

    def build_card(self, app):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, self.stopped)
        display = Gdk.Display.get_default()
        for css, bump in ((pu.css(ACCENT, 0), 0), (CSS, 1)):
            provider = Gtk.CssProvider()
            provider.load_from_string(css)
            Gtk.StyleContext.add_provider_for_display(display, provider, Gtk.STYLE_PROVIDER_PRIORITY_USER + bump)

        win = Gtk.Window(application=app, title="mealcard")
        win.add_css_class("pushup")
        self.place(win)
        s = self.s

        self.eyebrow = pu.PixelText(s["eyebrow"], 18, EYEBROW, spacing=4)
        self.timer = pu.PixelText(" ", 72, SLATE["fg10"])
        self.timer.set_margin_top(20)
        self.timer.set_visible(bool(self.last))
        self.last_label = pu.label(last_line(self.last, s, time.time()), "meta big", wrap=True, width=48)
        self.last_label.set_margin_top(14 if self.last else 22)

        self.entry = Gtk.Entry()
        self.entry.add_css_class("meal")
        self.entry.set_placeholder_text(s.get("placeholder") or "")
        self.entry.set_hexpand(True)
        self.entry.set_editable(False)
        self.entry.set_text(self.args.draft or "")
        self.entry.connect("activate", lambda *_: self.submit())
        self.trouble_label = pu.label(" ", "trouble", wrap=True, width=52)
        self.trouble_label.set_opacity(0)
        self.trouble_label.set_margin_top(10)
        self.log_btn = pu.keyed(s["log"], "Enter", "primary", self.submit)
        self.later_btn = pu.keyed(s["later"], "Esc", "later", self.later)
        for b in (self.log_btn, self.later_btn):
            b.set_sensitive(False)
        buttons = pu.hbox(12, self.log_btn, self.later_btn)

        self.dots = pu.PixelText("   ", 18, ACCENT)
        working = pu.hbox(4, pu.PixelText("   ", 18, ACCENT), pu.label(s["working"], "working"), self.dots)
        working.set_valign(Gtk.Align.CENTER)

        self.below = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=160)
        self.below.set_vhomogeneous(True)
        self.below.add_named(buttons, "ask")
        self.below.add_named(working, "working")
        self.below.set_margin_top(18)
        self.entry.set_margin_top(26)

        main = pu.vbox(0, self.eyebrow, self.timer, self.last_label, self.entry, self.trouble_label, self.below)

        self.done_brow = pu.PixelText(s["eyebrow_logged"], 18, WIN, spacing=4)
        self.done_kcal = pu.PixelText(" ", 54, WIN)
        self.done_kcal.set_margin_top(22)
        self.done_what = pu.label(" ", "meta big", wrap=True, width=48)
        self.done_what.set_margin_top(16)
        self.done_today = pu.label(" ", "meta")
        self.done_today.set_margin_top(8)
        done = pu.vbox(0, self.done_brow, self.done_kcal, self.done_what, self.done_today)
        done.set_valign(Gtk.Align.CENTER)

        self.pages = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=200)
        self.pages.set_vhomogeneous(True)
        self.pages.add_named(main, "main")
        self.pages.add_named(done, "done")
        card = pu.vbox(0, self.pages)
        card.add_css_class("card")
        card.set_size_request(CARD_W, -1)

        backdrop = Gtk.Box()
        backdrop.add_css_class("backdrop")
        backdrop.set_hexpand(True)
        backdrop.set_vexpand(True)
        card.set_halign(Gtk.Align.CENTER)
        card.set_valign(Gtk.Align.CENTER)
        card.set_hexpand(True)
        backdrop.append(card)
        win.set_child(backdrop)

        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.on_key)
        win.add_controller(keys)

        self.tick()
        GLib.timeout_add(1000, self.tick)
        GLib.timeout_add(int(max(0.0, self.args.arm_delay) * 1000), self.arm)
        if self.args.close_after:
            GLib.timeout_add(int(self.args.close_after * 1000), lambda: self.finish({"result": "timeout"}))
        if self.args.preview:
            self.preview()
        win.present()
        self.entry.grab_focus()

    def preview(self):
        self.arm()
        for stack in (self.below, self.pages):
            stack.set_transition_type(Gtk.StackTransitionType.NONE)
        mode = self.args.preview
        if mode == "working":
            self.working()
        elif mode == "down":
            self.down()
        elif mode == "logged":
            self.logged(json.loads(self.args.logged or "{}"))
        elif mode == "chat":
            self.chatting(self.args.draft)
        return False

    def tick(self):
        if self.last:
            self.timer.set_text(since_text(time.time() - float(self.last["ts"]), self.s))
        return True

    def arm(self):
        self.ready = True
        self.entry.set_editable(True)
        for b in (self.log_btn, self.later_btn):
            b.set_sensitive(True)
        self.entry.grab_focus()
        self.entry.set_position(-1)
        return False

    def on_key(self, _ctl, keyval, _code, _state):
        name = Gdk.keyval_name(keyval) or ""
        if not self.ready:
            return True
        if self.state == "done":
            if name in ("Return", "KP_Enter", "Escape"):
                self.finish(self.result_logged)
            return True
        if self.state == "working":
            if name == "Escape":
                self.finish(self.keep({"result": "later"}))
            return True
        if name == "Escape":
            self.later()
            return True
        if name in ("Return", "KP_Enter"):
            self.submit()
            return True
        return False

    def later(self):
        if not self.ready or self.state != "ask":
            return
        out = {"result": "later"}
        self.finish(self.keep(out) if self.trouble else out)

    def keep(self, out):
        """Adds the typed text and its id, so the next card can send it again without a double log."""
        text = self.entry.get_text().strip()
        if text:
            out.update(draft=text, client_id=self.client_id)
        return out

    def stopped(self):
        """The daemon closed the card (the screen locked): hand back what was typed."""
        self.finish(self.keep({"result": "stopped"}))
        return False

    def submit(self):
        if not self.ready or self.state != "ask":
            return
        text = self.entry.get_text().strip()
        if not text:
            self.entry.grab_focus()
            return
        self.working()
        threading.Thread(target=self.send, args=(text,), daemon=True).start()

    def send(self, text):
        try:
            reply = post_meal(self.hub, text, self.client_id)
            meal = reply.get("meal") or {}
        except urllib.error.HTTPError as error:
            print(f"mealcard: the hub refused the meal: HTTP {error.code}", file=sys.stderr, flush=True)
            GLib.idle_add(self.down)
            return
        except Exception as error:
            print(f"mealcard: hub unreachable: {error!r}", file=sys.stderr, flush=True)
            GLib.idle_add(self.down)
            return
        if reply.get("chat"):
            GLib.idle_add(self.chatting, text)
            return
        GLib.idle_add(self.logged, {"what": meal.get("what") or text, "kcal": meal.get("kcal"),
                                    "today_kcal": reply.get("today_kcal"), "id": meal.get("id")})

    def working(self):
        self.state = "working"
        self.entry.set_editable(False)
        self.trouble_label.set_opacity(0)
        self.below.set_visible_child_name("working")
        self.dot = 1
        self.dots.set_text("." + "  ")
        GLib.timeout_add(400, self.step_dots)
        return False

    def step_dots(self):
        if self.state != "working":
            return False
        self.dot = self.dot % 3 + 1
        self.dots.set_text("." * self.dot + " " * (3 - self.dot))
        return True

    def down(self):
        self.state = "ask"
        self.trouble = True
        self.trouble_label.set_text(self.s["down"])
        self.trouble_label.set_opacity(1)
        self.entry.set_editable(True)
        self.below.set_visible_child_name("ask")
        self.entry.grab_focus()
        self.entry.set_position(-1)
        return False

    def chatting(self, text):
        """The words were no food: nothing is logged, and the hub has given them to her."""
        self.done_brow.set_text(self.s["eyebrow_chat"])
        self.done_kcal.set_text(self.s["chat"])
        self.done_what.set_text(text)
        self.done_today.set_text(" ")
        self.done({"result": "chat"})
        return False

    def logged(self, meal):
        s = self.s
        kcal = meal.get("kcal")
        self.done_kcal.set_text(s["logged_kcal"].format(kcal=kcal) if kcal is not None else s["logged_no_kcal"])
        self.done_what.set_text(meal.get("what") or "")
        today = meal.get("today_kcal")
        self.done_today.set_text(s["today"].format(kcal=today) if today is not None else " ")
        self.done({"result": "logged", "meal": meal})
        return False

    def done(self, result):
        self.state = "done"
        self.pages.set_visible_child_name("done")
        self.result_logged = result
        if not self.args.preview:
            GLib.timeout_add(int(LOGGED_FOR * 1000), lambda: self.finish(self.result_logged))


def show(args, hub=None):
    return MealCard(args, hub).run()
