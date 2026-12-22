"""The adapter that runs anywhere and does nothing: reads are empty, actions raise Unsupported."""

from . import base
from .base import Unsupported


class NullAudio:
    def default_output(self):
        return ""

    def monitor(self, rate, output=""):
        raise Unsupported(base.AUDIO, "the speaker monitor")

    def play_file(self, path):
        raise Unsupported(base.AUDIO, "playing a file")

    def record(self, path):
        raise Unsupported(base.AUDIO, "recording")


class NullMixer:
    def volume(self):
        return None

    def streams(self):
        return None

    def nodes(self):
        return None

    def set_soft(self, index, values):
        raise Unsupported(base.MIXER, "stream volume")

    def set_volume(self, index, values):
        raise Unsupported(base.MIXER, "stream volume")


class NullWindows:
    def windows(self):
        return None

    def active(self):
        return {}

    def monitors(self):
        return []

    def look(self, part, timeout=10, instance=None):
        return None

    def find(self, target):
        return None, "this platform cannot see windows"

    def bring(self, address):
        raise Unsupported(base.WINDOWS, "focusing a window")

    def focus(self, address):
        raise Unsupported(base.WINDOWS, "focusing a window")

    def stage(self, address):
        raise Unsupported(base.WINDOWS, "staging a window")

    def holder(self, address):
        return ""

    def workspace(self, number, carry=False):
        raise Unsupported(base.WINDOWS, "switching workspaces")

    def close(self):
        raise Unsupported(base.WINDOWS, "closing a window")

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

    def grab(self, region):
        return None, "this platform cannot capture the screen"

    def monitor(self, name, scale=1.0, quality=80):
        return None, "this platform cannot capture the screen"


class NullOcr:
    def ocr(self, region):
        return None

    def read(self, image):
        return None, "this platform cannot read a picture"


class NullAccessibility:
    def available(self):
        return False

    def read(self, window, monitors):
        raise Unsupported(base.ACCESSIBILITY, "the accessibility tree")

    def listing(self):
        return None

    def ask(self, on):
        raise Unsupported(base.ACCESSIBILITY, "asking apps to list their controls")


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

    def statuses(self):
        return {}

    def playing(self):
        return []

    def status(self, player):
        return ""

    def tell(self, player, action):
        raise Unsupported(base.MEDIA, "media control")

    def control(self, action, player=""):
        raise Unsupported(base.MEDIA, "media control")


class NullLock:
    def locked(self):
        return None

    def secured(self):
        return None

    def lock(self):
        raise Unsupported(base.LOCK, "locking the screen")


class NullIdle:
    def idle_s(self):
        return None


class NullNotify:
    def send(self, title, body="", app="", icon=""):
        raise Unsupported(base.NOTIFY, "notifications")


class NullLaunch:
    def apps(self):
        return []

    def find_app(self, query):
        return None

    def open_app(self, name):
        raise Unsupported(base.LAUNCH, "opening apps")

    def start(self, name):
        raise Unsupported(base.LAUNCH, "opening apps")

    def open(self, target):
        raise Unsupported(base.LAUNCH, "opening links")

    def browse(self, url, new_tab=True):
        raise Unsupported(base.LAUNCH, "opening links")


class NullIpc:
    def reach(self, path):
        raise Unsupported(base.IPC, "talking to another process")

    def listen(self, path, sink, name=""):
        raise Unsupported(base.IPC, "listening for another process")


class NullOverlay:
    def draws(self):
        return False

    def boxes(self):
        return []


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
        self.ipc = NullIpc()
        self.overlay = NullOverlay()
