"""Linux with Hyprland, PipeWire and Wayland: today's calls, wrapped, never rewritten.

Each method calls the function in voice/ that already does the job, imported when it runs so this
module stays cheap to import. Where no such function exists it runs the same command line the code
already uses. Idle has no source on the desk yet, so it stays the null one and is not reported.
"""

import re
import socket
import subprocess

from . import base, null

MEDIA_KEYS = {"play": "playpause", "pause": "playpause", "toggle": "playpause", "next": "nextsong",
              "previous": "previoussong", "stop": "stopcd"}
LOOKS = {"active": "activewindow", "windows": "clients", "monitors": "monitors", "workspace": "activeworkspace"}
LISTING = ("org.a11y.Bus", "/org/a11y/bus", "org.a11y.Status", "IsEnabled")
VOLUME = re.compile(r"Volume:\s*([0-9.]+)(\s*\[MUTED\])?")


def _said(out):
    """desktop.py answers "ok" or what went wrong; the seams answer (ok, why)."""
    return (True, "") if out == "ok" else (False, str(out))


def _session():
    from .. import window

    return window.session_env()


def _run(cmd, timeout=5, **kwargs):
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, **kwargs)
    except (OSError, subprocess.SubprocessError) as error:
        return False, f"{cmd[0]} failed: {error}"
    if done.returncode != 0:
        return False, f"{cmd[0]} failed: {(done.stderr or done.stdout).strip()[:120]}"
    return True, done.stdout


class Audio(null.NullAudio):
    def default_output(self):
        ok, out = _run(["pactl", "get-default-sink"])
        return out.strip() if ok else ""

    def monitor(self, rate, output=""):
        """The tap of voice/speakers.py. parec, not pw-record: pw-record --target does not resolve a ".monitor"
        name and quietly records the default source instead, which is the microphone."""
        sink = output or self.default_output()
        if not sink:
            raise OSError("no default output to listen to")
        return subprocess.Popen(
            ["parec", f"--device={sink}.monitor", "--format=float32le", f"--rate={int(rate)}", "--channels=1", "--raw",
             "--latency-msec=40"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        )

    def play_file(self, path):
        from .. import chime

        return subprocess.Popen([*chime.PLAYER, str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def record(self, path):
        return subprocess.Popen(["pw-record", "--rate", "48000", "--channels", "1", str(path)],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Mixer(null.NullMixer):
    def __init__(self):
        self._pipewire, self._listed = None, False

    def _pw(self):
        if self._pipewire is None:
            from .. import duck

            self._pipewire = duck.PipeWire()
        return self._pipewire

    def volume(self):
        ok, out = _run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"], timeout=2, env=_session())
        found = VOLUME.search(out) if ok else None
        return (float(found.group(1)), bool(found.group(2))) if found else None

    def streams(self):
        self._listed = True
        return self._pw().streams()

    def nodes(self):
        from .. import quiet

        return quiet.streams()

    def set_volume(self, index, values):
        self._pw().set_volume(index, values)
        return True, ""

    def set_soft(self, index, values):
        """A stream is known by the last look at them, so only a first call without one looks itself."""
        pipewire = self._pw()
        if not self._listed and self.streams() is None:
            return False, "pw-dump failed"
        if index not in pipewire.ids:
            return False, f"no stream {index}"
        return (True, "") if pipewire.set_soft(index, values) else (False, f"stream {index} did not take the volume")


class Windows(null.NullWindows):
    def windows(self):
        from .. import window

        return window.clients()

    def active(self):
        from .. import window

        return window._json("activewindow") or {}

    def monitors(self):
        from .. import window

        return window._json("monitors") or []

    def look(self, part, timeout=10, instance=None):
        from .. import window

        return window._json(LOOKS[part], timeout=timeout, instance=instance)

    def find(self, target):
        from .. import window

        return window.find(target)

    def focus(self, address):
        from .. import window

        return window.focus(address)

    def bring(self, address):
        from .. import window

        return window.bring(address)

    def stage(self, address):
        from .. import window

        return window.stage(address)

    def holder(self, address):
        from .. import window

        return window.holder(address)

    def workspace(self, number, carry=False):
        from .. import apps

        return (apps.move_to_workspace if carry else apps.switch_workspace)({"number": number}, None)

    def close(self):
        from .. import desktop

        return _said(desktop.press_key("super+q"))

    def cursor(self):
        from .. import desktop

        return desktop._cursorpos()


class Input(null.NullInput):
    def move(self, x, y):
        from .. import desktop

        return _said(desktop.mouse_move_smooth(x, y))

    def click(self, button="left", times=1):
        from .. import desktop

        return _said(desktop.mouse_click(button, times))

    def scroll(self, clicks):
        from .. import desktop

        return _said(desktop.mouse_scroll(clicks))

    def key(self, combo):
        from .. import desktop

        return _said(desktop.press_key(combo))

    def type(self, text):
        from .. import desktop

        return _said(desktop.type_text(text))

    def paste(self, text):
        from .. import desktop

        return desktop.paste(text)


class Capture(null.NullCapture):
    def screenshot(self, region=None):
        from .. import clean

        geometry = ["-g", "{},{} {}x{}".format(*region)] if region else []
        try:
            done = clean.grim([*geometry, "-t", "ppm", "-"])
        except (OSError, subprocess.SubprocessError):
            return None
        return done.stdout if done.returncode == 0 and done.stdout else None

    def grab(self, region):
        from .. import hands

        try:
            done = hands.capture(region)
        except hands.HandsError as error:
            return None, str(error)
        return (done.stdout if done.returncode == 0 and done.stdout else None), ""

    def monitor(self, name, scale=1.0, quality=80):
        """grim's -s is relative to the output's logical size, which is pixels over its scale."""
        from .. import clean

        try:
            done = clean.grim(["-o", str(name), "-s", f"{scale:.4f}", "-t", "jpeg", "-q", str(quality), "-"], timeout=5.0)
        except (OSError, ValueError, subprocess.TimeoutExpired) as error:
            return None, str(error)
        return (done.stdout if done.returncode == 0 and done.stdout else None), ""


class Ocr(null.NullOcr):
    def ocr(self, region):
        from .. import hands

        try:
            return hands.ocr(region)
        except hands.HandsError:
            return None

    def read(self, image):
        from .. import hands

        try:
            done = hands.tesseract(image)
        except hands.HandsError as error:
            return None, str(error)
        return (hands.parse_tsv(done.stdout.decode(errors="replace")) if done.returncode == 0 else None), ""


class Accessibility(null.NullAccessibility):
    def available(self):
        from .. import hands

        return hands._atspi() is not None

    def read(self, window, monitors):
        from .. import hands

        return hands.Tree(window, monitors)

    def listing(self):
        from .. import hands

        try:
            done = hands._run(["busctl", "--user", "get-property", *LISTING], timeout=3)
        except hands.HandsError:
            return None
        return done.stdout.split()[-1:] == ["true"] if done.returncode == 0 else None

    def ask(self, on):
        from .. import hands

        try:
            done = hands._run(["busctl", "--user", "set-property", *LISTING, "b", "true" if on else "false"], timeout=3)
        except hands.HandsError as error:
            return False, str(error)
        return (True, "") if done.returncode == 0 else (False, "busctl failed")


class Clipboard(null.NullClipboard):
    def read(self):
        from .. import desktop

        return desktop.clipboard()

    def write(self, text):
        """wl-copy stays behind to serve the text, so its output is never captured: that would wait on it."""
        try:
            done = subprocess.run(["wl-copy"], input=str(text).encode(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  timeout=10, env=_session())
        except (OSError, subprocess.SubprocessError) as error:
            return False, f"wl-copy failed: {error}"
        return (True, "") if done.returncode == 0 else (False, "wl-copy failed")

    def clear(self):
        ok, out = _run(["wl-copy", "--clear"], timeout=3, env=_session())
        return (True, "") if ok else (False, out)


class Media(null.NullMedia):
    def players(self):
        from .. import quiet

        return quiet.players() or {}

    def statuses(self):
        ok, out = _run(["playerctl", "-a", "-f", "{{playerInstance}}\t{{status}}", "status"], timeout=2, env=_session())
        rows = {}
        for line in out.splitlines() if ok else []:
            name, _, state = line.strip().partition("\t")
            if name and state:
                rows[name] = state.strip().lower()
        return rows

    def playing(self):
        from .. import speakers

        rows = [line.strip().rpartition(" ") for line in
                speakers._playerctl("-a", "-f", "{{playerName}} {{status}}", "status").splitlines()]
        return [player for player, _, status in rows if player and status == "Playing"]

    def status(self, player):
        from .. import speakers

        return speakers._playerctl("-p", player, "status").strip()

    def tell(self, player, action):
        from .. import speakers

        speakers._playerctl("-p", player, action)
        return True, ""

    def control(self, action, player=""):
        """A named player is told itself; without one the media key goes where the desktop sends it.
        The key is a toggle, so play and pause press it only when that changes something."""
        from .. import desktop, speakers

        if action not in MEDIA_KEYS:
            return False, "action must be one of " + ", ".join(MEDIA_KEYS)
        if action == "pause":
            speakers.drop_pause(player or None)
        if player:
            ok, out = _run(["playerctl", "-p", str(player), "play-pause" if action == "toggle" else action])
            return (True, "") if ok else (False, out)
        if action in ("play", "pause") and ("Playing" in self.players().values()) == (action == "play"):
            return True, ""
        return _said(desktop.press_key(MEDIA_KEYS[action]))


class Lock(null.NullLock):
    def locked(self):
        from .. import window

        state = window._json("locked")
        found = state.get("locked") if isinstance(state, dict) else None
        return found if isinstance(found, bool) else None

    def secured(self):
        """The guard's own look, the one the hub runs over ssh, so both always count the same as locked."""
        from hub import lockguard

        return {"locked": True, "unlocked": False}.get(lockguard.probe(target=socket.gethostname()))

    def lock(self):
        from .. import apps

        return apps.power({"action": "lock"}, {})


class Notify(null.NullNotify):
    def send(self, title, body="", app="", icon=""):
        from .. import apps

        whose = [part for flag, value in (("-a", app), ("-i", icon)) if value for part in (flag, value)]
        ok, out = apps._query(["notify-send", *whose, str(title), str(body)])
        return (True, "") if ok else (False, out)


class Launch(null.NullLaunch):
    def apps(self):
        from .. import apps

        return apps.apps_index()

    def find_app(self, query):
        from .. import apps

        return apps.find_app(query)

    def open_app(self, name):
        from .. import apps

        return apps.open_app({"name": name}, {})

    def start(self, name):
        from .. import hands

        try:
            return hands.open_app_via_launcher(name)
        except hands.HandsError as error:
            return False, str(error)

    def open(self, target):
        from .. import apps

        return apps._launch(["xdg-open", str(target)])

    def browse(self, url, new_tab=True):
        from .. import hands

        try:
            return hands.open_url_in_browser(url, new_tab=new_tab)
        except hands.HandsError as error:
            return False, str(error)


class Ipc(null.NullIpc):
    def reach(self, path):
        from . import mailbox

        return mailbox.reach(path)

    def listen(self, path, sink, name=""):
        from . import mailbox

        return mailbox.listen(path, sink, name)


class Overlay(null.NullOverlay):
    """presence/, for as long as the module is on; with it off this answers as the null one does."""

    def draws(self):
        from .. import modules

        return modules.on("presence")

    def boxes(self):
        from .. import clean

        return clean.boxes()


class LinuxHyprland(null.NullPlatform):
    name = "linux_hyprland"
    CAPABILITIES = frozenset({
        base.AUDIO, base.MIXER, base.WINDOWS, base.INPUT, base.CAPTURE, base.OCR, base.ACCESSIBILITY,
        base.CLIPBOARD, base.MEDIA, base.LOCK, base.NOTIFY, base.LAUNCH, base.IPC, base.OVERLAY,
    })

    def __init__(self):
        super().__init__()
        self.audio = Audio()
        self.mixer = Mixer()
        self.windows = Windows()
        self.input = Input()
        self.capture = Capture()
        self.ocr = Ocr()
        self.accessibility = Accessibility()
        self.clipboard = Clipboard()
        self.media = Media()
        self.lock = Lock()
        self.notify = Notify()
        self.launch = Launch()
        self.ipc = Ipc()
        self.overlay = Overlay()
