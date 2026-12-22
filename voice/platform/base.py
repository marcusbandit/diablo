"""The platform seams: one protocol per way the desk reaches the operating system (docs/platform.md).

Reads give back an empty answer (None, an empty list or dict) when the seam cannot answer. Actions
give back (ok, why), the shape the voice skills already use, and raise Unsupported on an adapter
that does not have the seam. capabilities() names exactly the seams an adapter implements.
"""

from typing import Protocol

AUDIO = "audio"
MIXER = "mixer"
WINDOWS = "windows"
INPUT = "input"
CAPTURE = "capture"
OCR = "ocr"
ACCESSIBILITY = "accessibility"
CLIPBOARD = "clipboard"
MEDIA = "media"
LOCK = "lock"
IDLE = "idle"
NOTIFY = "notify"
LAUNCH = "launch"
IPC = "ipc"
OVERLAY = "overlay"

SEAMS = (AUDIO, MIXER, WINDOWS, INPUT, CAPTURE, OCR, ACCESSIBILITY, CLIPBOARD, MEDIA, LOCK, IDLE, NOTIFY, LAUNCH, IPC,
         OVERLAY)


class Unsupported(RuntimeError):
    """This platform has no way to do that."""

    def __init__(self, seam, what=""):
        self.seam = seam
        super().__init__(f"{what or seam} is not supported on this platform")


class Audio(Protocol):
    def default_output(self) -> str:
        """The name of the output sound plays to by default, or ""."""

    def monitor(self, rate: int, output: str = ""):
        """A process whose stdout is what the speakers play: mono float32 at rate. output names the one to
        listen to, the default one without it."""

    def play_file(self, path: str):
        """A process playing one sound file under Diablo's own name."""

    def record(self, path: str):
        """A process writing the default microphone to a file until it is told to stop."""


class Mixer(Protocol):
    def volume(self) -> tuple | None:
        """(level, muted) of the default output."""

    def streams(self) -> list | None:
        """The playback streams with their volumes; None when they could not be read."""

    def nodes(self) -> list | None:
        """Every stream that plays or records, with its state; None when they could not be read."""

    def set_soft(self, index: int, values: list) -> tuple:
        """Sets a stream's own gain without touching the volume its app saved."""

    def set_volume(self, index: int, values: list) -> tuple:
        """Sets the volume the mixer shows for a stream, which is saved for its app."""


class Windows(Protocol):
    def windows(self) -> list | None:
        """The open windows."""

    def active(self) -> dict:
        """The focused window, {} when none has focus."""

    def monitors(self) -> list:
        """The screens."""

    def look(self, part: str, timeout: float = 10, instance: int | None = None) -> dict | list | None:
        """"active", "windows", "monitors" or "workspace" as the compositor tells it, hidden and unmapped windows too.
        None when it did not answer, so nothing focused ({}) and no answer stay apart. instance picks
        one compositor when several run."""

    def find(self, target: str) -> tuple:
        """(window, why) for the window whose class or title holds the words."""

    def bring(self, address: str) -> tuple:
        """Gives a window the focus."""

    def focus(self, address: str) -> tuple:
        """Gives a window the focus and puts the pointer in its middle."""

    def stage(self, address: str) -> tuple:
        """Puts a window on the stage, the big middle place of the layout."""

    def holder(self, address: str) -> str:
        """The address of the window on the stage of this window's workspace, or ""."""

    def workspace(self, number: int, carry: bool = False) -> tuple:
        """Goes to a workspace by number, 1 to 10; carry takes the focused window along."""

    def close(self) -> tuple:
        """Asks the focused window to close."""

    def cursor(self) -> tuple | None:
        """(x, y) of the pointer."""


class Input(Protocol):
    def move(self, x: int, y: int) -> tuple: ...

    def click(self, button: str = "left", times: int = 1) -> tuple: ...

    def scroll(self, clicks: int) -> tuple: ...

    def key(self, combo: str) -> tuple: ...

    def type(self, text: str) -> tuple: ...

    def paste(self, text: str) -> tuple:
        """Puts text into the focused window in one paste and gives the clipboard back."""


class Capture(Protocol):
    def screenshot(self, region: tuple | None = None) -> bytes | None:
        """A ppm of the region (x, y, w, h), or of every screen, without Diablo's own cards."""

    def grab(self, region: tuple) -> tuple:
        """(ppm, why): the same for one region with the reason there is none, "" when the capture ran and gave
        no picture."""

    def monitor(self, name: str, scale: float = 1.0, quality: int = 80) -> tuple:
        """(jpeg, why): one screen by its name, scaled, for a turn he waits on."""


class Ocr(Protocol):
    def ocr(self, region: tuple) -> tuple | None:
        """(words, size): every word in the region with its box, and the image size."""

    def read(self, image: bytes) -> tuple:
        """(words, why): every word of a ppm with its box, or None and the reason, "" when the reader ran and
        failed."""


class Accessibility(Protocol):
    def available(self) -> bool: ...

    def read(self, window: dict, monitors: list):
        """One walk of the window's accessibility tree: its controls, texts and a hint."""

    def listing(self) -> bool | None:
        """Whether the apps are asked to list their controls, None when unknown."""

    def ask(self, on: bool) -> tuple:
        """Asks the apps to list their controls, or no longer to. Browsers only do it while somebody reads along."""


class Clipboard(Protocol):
    def read(self) -> tuple | None:
        """(mime, data) on the clipboard now."""

    def write(self, text: str) -> tuple: ...

    def clear(self) -> tuple: ...


class Media(Protocol):
    def players(self) -> dict:
        """{player: status}."""

    def statuses(self) -> dict:
        """{player instance: status in lower case}, the players with nothing loaded too."""

    def playing(self) -> list:
        """The names of the players that play right now, one for each instance."""

    def status(self, player: str) -> str:
        """Playing, Paused or Stopped, "" when it does not say."""

    def tell(self, player: str, action: str) -> tuple:
        """Tells one player play or pause and nothing else, for the hold, which asks status() whether it did."""

    def control(self, action: str, player: str = "") -> tuple:
        """play, pause, toggle, next, previous or stop, as he asked for it: a pause he orders is one the hold
        never takes back."""


class Lock(Protocol):
    def locked(self) -> bool | None:
        """True or False when the screen lock is known, None when it is not."""

    def secured(self) -> bool | None:
        """The lock as the hub's guard counts it: True when anything on this box says it is locked."""

    def lock(self) -> tuple: ...


class Idle(Protocol):
    def idle_s(self) -> float | None:
        """Seconds since the last input, None when unknown."""


class Notify(Protocol):
    def send(self, title: str, body: str = "", app: str = "", icon: str = "") -> tuple:
        """Shows a note. app and icon say whose it is."""


class Launch(Protocol):
    def apps(self) -> list:
        """The installed apps a person can open."""

    def find_app(self, query: str) -> dict | None: ...

    def open_app(self, name: str) -> tuple: ...

    def start(self, name: str) -> tuple:
        """Goes to the window of an app, or starts it by its own name, without looking it up."""

    def open(self, target: str) -> tuple:
        """Opens a link or a file with its default app."""

    def browse(self, url: str, new_tab: bool = True) -> tuple:
        """Goes to an address in the browser he has open, or the one that starts, the way he would."""


class Ipc(Protocol):
    def reach(self, path: str):
        """A way to whoever listens at a path on this box: a context manager whose line(text) sends one line.
        Raises OSError when nobody listens."""

    def listen(self, path: str, sink, name: str = ""):
        """Puts every line sent to a path into sink, from a thread of its own, until this process ends."""


class Overlay(Protocol):
    def draws(self) -> bool:
        """Whether something shows the cards voice/presence.py keeps."""

    def boxes(self) -> list:
        """Every (x, y, w, h) it draws in right now, in global logical pixels."""


class Platform:
    """An adapter: one object per seam, and the seams it implements."""

    name = "base"
    CAPABILITIES = frozenset()

    audio: Audio
    mixer: Mixer
    windows: Windows
    input: Input
    capture: Capture
    ocr: Ocr
    accessibility: Accessibility
    clipboard: Clipboard
    media: Media
    lock: Lock
    idle: Idle
    notify: Notify
    launch: Launch
    ipc: Ipc
    overlay: Overlay

    def capabilities(self):
        return set(self.CAPABILITIES)

    def has(self, seam):
        return seam in self.CAPABILITIES

    def report(self):
        """Every capability the hub is told of, and whether this platform has it (hub/deskcan.py)."""
        return {name: self.has(name) for name in SEAMS}

    def __repr__(self):
        return f"<platform {self.name}: {', '.join(sorted(self.CAPABILITIES)) or 'nothing'}>"
