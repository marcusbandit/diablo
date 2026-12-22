"""The adapter that runs anywhere and does nothing: reads are empty, actions raise Unsupported."""

from . import base
from .base import Unsupported


class NullAudio:
    def default_output(self):
        return ""

    def monitor(self, rate):
        raise Unsupported(base.AUDIO, "the speaker monitor")

    def record(self, path, rate=48000, channels=1):
        raise Unsupported(base.AUDIO, "recording")

    def play_file(self, path):
        raise Unsupported(base.AUDIO, "playing a file")


class NullMixer:
    def volume(self):
        return None

    def outputs(self):
        return []

    def set_output(self, output_id):
        raise Unsupported(base.MIXER, "choosing an output")

    def streams(self):
        return None

    def set_soft(self, index, values):
        raise Unsupported(base.MIXER, "stream volume")


class NullWindows:
    def windows(self):
        return None

    def active(self):
        return {}

    def monitors(self):
        return []

    def find(self, target):
        return None, "this platform cannot see windows"

    def focus(self, address):
        raise Unsupported(base.WINDOWS, "focusing a window")

    def cursor(self):
        return None


class NullInput:
    def move(self, x, y):
        raise Unsupported(base.INPUT, "moving the pointer")

    def click(self, button="left", times=1):
        raise Unsupported(base.INPUT, "clicking")

    def scroll(self, clicks):
        raise Unsupported(base.INPUT, "scrolling")

    def key(self, combo):
        raise Unsupported(base.INPUT, "pressing keys")

    def type(self, text):
        raise Unsupported(base.INPUT, "typing")

    def paste(self, text):
        raise Unsupported(base.INPUT, "pasting")


class NullCapture:
    def screenshot(self, region=None):
        return None


class NullOcr:
    def ocr(self, region):
        return None


class NullAccessibility:
    def available(self):
        return False

    def read(self, window, monitors):
        raise Unsupported(base.ACCESSIBILITY, "the accessibility tree")


class NullClipboard:
    def read(self):
        return None

    def write(self, text):
        raise Unsupported(base.CLIPBOARD, "the clipboard")

    def clear(self):
        raise Unsupported(base.CLIPBOARD, "the clipboard")


class NullMedia:
    def players(self):
        return {}

    def now_playing(self):
        return ""

    def control(self, action, player=""):
        raise Unsupported(base.MEDIA, "media control")


class NullLock:
    def locked(self):
        return None

    def lock(self):
        raise Unsupported(base.LOCK, "locking the screen")


class NullIdle:
    def idle_s(self):
        return None


class NullNotify:
    def send(self, title, body=""):
        raise Unsupported(base.NOTIFY, "notifications")


class NullLaunch:
    def apps(self):
        return []

    def find_app(self, query):
        return None

    def open_app(self, name):
        raise Unsupported(base.LAUNCH, "opening apps")

    def open(self, target):
        raise Unsupported(base.LAUNCH, "opening links")


class NullPlatform(base.Platform):
    name = "null"
    CAPABILITIES = frozenset()

    def __init__(self):
        self.audio = NullAudio()
        self.mixer = NullMixer()
        self.windows = NullWindows()
        self.input = NullInput()
        self.capture = NullCapture()
        self.ocr = NullOcr()
        self.accessibility = NullAccessibility()
        self.clipboard = NullClipboard()
        self.media = NullMedia()
        self.lock = NullLock()
        self.idle = NullIdle()
        self.notify = NullNotify()
        self.launch = NullLaunch()
