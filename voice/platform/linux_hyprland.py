"""Linux with Hyprland, PipeWire and Wayland: today's calls, wrapped, never rewritten.

Each method calls the function in voice/ that already does the job, imported when it runs so this
module stays cheap to import. Where no such function exists it runs the same command line the code
already uses. Idle has no source on the desk yet, so it stays the null one and is not reported.
"""

import subprocess

from . import base, null


def _said(out):
    """desktop.py answers "ok" or what went wrong; the seams answer (ok, why)."""
    return (True, "") if out == "ok" else (False, str(out))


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

    def monitor(self, rate):
        """The tap voice/capture.py opens for echo cancellation."""
        target = f"{self.default_output()}.monitor"
        return subprocess.Popen(
            ["pw-record", "--raw", "--format", "f32", "--rate", str(int(rate)), "--channels", "1", "--target", target, "-"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        )

    def record(self, path, rate=48000, channels=1):
        """The memo recorder of voice/media.py."""
        return subprocess.Popen(
            ["pw-record", "--rate", str(int(rate)), "--channels", str(int(channels)), str(path)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )

    def play_file(self, path):
        from .. import chime

        return subprocess.Popen([*chime.PLAYER, str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Mixer(null.NullMixer):
    def __init__(self):
        self._pipewire = None

    def _pw(self):
        if self._pipewire is None:
            from .. import duck

            self._pipewire = duck.PipeWire()
        return self._pipewire

    def volume(self):
        from .. import commands

        return commands._volume()

    def outputs(self):
        from .. import media

        return media.sinks()

    def set_output(self, output_id):
        ok, out = _run(["wpctl", "set-default", str(int(output_id))])
        return (True, "") if ok else (False, out)

    def streams(self):
        return self._pw().streams()

    def set_soft(self, index, values):
        self._pw().set_soft(index, values)
        return True, ""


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

    def find(self, target):
        from .. import window

        return window.find(target)

    def focus(self, address):
        from .. import window

        return window.focus(address)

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
        from .. import commands

        return commands.type_text(text)


class Capture(null.NullCapture):
    def screenshot(self, region=None):
        from .. import clean

        geometry = ["-g", "{},{} {}x{}".format(*region)] if region else []
        done = clean.grim([*geometry, "-t", "ppm", "-"])
        return done.stdout if done.returncode == 0 and done.stdout else None


class Ocr(null.NullOcr):
    def ocr(self, region):
        from .. import hands

        try:
            return hands.ocr(region)
        except hands.HandsError:
            return None


class Accessibility(null.NullAccessibility):
    def available(self):
        from .. import hands

        return hands._atspi() is not None

    def read(self, window, monitors):
        from .. import hands

        return hands.Tree(window, monitors)


class Clipboard(null.NullClipboard):
    def read(self):
        from .. import commands

        return commands._clipboard()

    def write(self, text):
        from .. import apps

        return apps.write_clipboard({"text": text}, {})

    def clear(self):
        from .. import window

        ok, out = _run(["wl-copy", "--clear"], timeout=3, env=window.session_env())
        return (True, "") if ok else (False, out)


class Media(null.NullMedia):
    def players(self):
        from .. import quiet

        return quiet.players() or {}

    def now_playing(self):
        from .. import media

        ok, said = media.now_playing({}, {})
        return said if ok else ""

    def control(self, action, player=""):
        from .. import media

        return media.media_control({"action": action, "player": player}, {})


class Lock(null.NullLock):
    def locked(self):
        from .. import clean

        state = clean._hypr("locked")
        found = state.get("locked") if isinstance(state, dict) else None
        return found if isinstance(found, bool) else None

    def lock(self):
        from .. import apps

        return apps.power({"action": "lock"}, {})


class Notify(null.NullNotify):
    def send(self, title, body=""):
        from .. import apps

        return apps.notify({"title": title, "body": body}, {})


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

    def open(self, target):
        from .. import apps

        return apps._launch(["xdg-open", str(target)])


class LinuxHyprland(null.NullPlatform):
    name = "linux_hyprland"
    CAPABILITIES = frozenset({
        base.AUDIO, base.MIXER, base.WINDOWS, base.INPUT, base.CAPTURE, base.OCR, base.ACCESSIBILITY,
        base.CLIPBOARD, base.MEDIA, base.LOCK, base.NOTIFY, base.LAUNCH,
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
