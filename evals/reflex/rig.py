"""A desktop of its own for the reflex, with no GPU, no monitor and nothing of Marcus's in it.

A headless sway runs in a container that holds no graphics device, so it cannot blink his screen.
In front of it this answers Hyprland's request socket and ydotoold's input socket, translated to
sway, so the real hyprctl, grim, ydotool and diablo-hands run here as they do on the desktop.
A sleeping wtype stands in for the keyboard every desk has: without one an app misses the first
letter typed into it.
"""

import json
import os
import re
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
import time
from pathlib import Path

IMAGE = "diablo-reflex-rig"
SIZE = (2474, 1396)
CONFIG = """output HEADLESS-1 resolution {w}x{h} position 0 0 bg #202024 solid_color
default_border none
default_floating_border none
focus_follows_mouse no
xwayland disable
"""


def build():
    if subprocess.run(["podman", "image", "exists", IMAGE]).returncode:
        subprocess.run(["podman", "build", "-q", "-t", IMAGE, str(Path(__file__).parent)], check=True, stdout=subprocess.DEVNULL)


class Pointer:
    """A virtual pointer on the rig's compositor, spoken straight over its Wayland socket."""

    def __init__(self, path, size):
        self.size, self.next = size, 2
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.connect(str(path))
        registry = self.new()
        self.send(1, 1, struct.pack("=I", registry))
        done = self.new()
        self.send(1, 0, struct.pack("=I", done))
        found, data = None, b""
        while found is None:
            data += self.sock.recv(65536)
            while len(data) >= 8:
                who, word = struct.unpack("=II", data[:8])
                size, code = word >> 16, word & 0xffff
                if len(data) < size:
                    break
                body, data = data[8:size], data[size:]
                if who == registry and code == 0:
                    name, length = struct.unpack("=II", body[:8])
                    if body[8:8 + length - 1] == b"zwlr_virtual_pointer_manager_v1":
                        found = name
        manager = self.new()
        kind = b"zwlr_virtual_pointer_manager_v1\0"
        self.send(registry, 0, struct.pack("=II", found, len(kind)) + kind + b"\0" * (-len(kind) % 4) + struct.pack("=II", 1, manager))
        self.id = self.new()
        self.send(manager, 0, struct.pack("=II", 0, self.id))

    def new(self):
        self.next += 1
        return self.next - 1

    def send(self, who, code, body=b""):
        self.sock.sendall(struct.pack("=II", who, (8 + len(body)) << 16 | code) + body)

    def move(self, x, y):
        self.send(self.id, 1, struct.pack("=IIIII", self.now(), int(x), int(y), *self.size))
        self.send(self.id, 4)

    def button(self, code, down):
        self.send(self.id, 2, struct.pack("=III", self.now(), code, int(down)))
        self.send(self.id, 4)

    def wheel(self, notches):
        """Notches away from the hand are up. A notch is 15 to the compositor, as a real wheel's is."""
        self.send(self.id, 5, struct.pack("=I", 0))
        self.send(self.id, 7, struct.pack("=IIii", self.now(), 0, -15 * 256 * notches, -notches))
        self.send(self.id, 4)

    @staticmethod
    def now():
        return int(time.monotonic() * 1000) & 0xffffffff


class Rig:
    def __init__(self, size=SIZE):
        self.size, self.locked, self.at, self.apps, self.stopped = size, False, (5, 5), [], False

    def __enter__(self):
        build()
        self.dir = Path(tempfile.mkdtemp(prefix="reflex-rig-"))
        (self.dir / "hypr/rig").mkdir(parents=True)
        (self.dir / "sway.conf").write_text(CONFIG.format(w=self.size[0], h=self.size[1]))
        self.name = self.dir.name
        self.box = subprocess.Popen(
            ["podman", "run", "--rm", "--name", self.name, "--userns=keep-id", "--pid=host", "--network=none", "-v", f"{self.dir}:/run/rig",
             "-e", "XDG_RUNTIME_DIR=/run/rig", "-e", "WLR_BACKENDS=headless", "-e", "WLR_RENDERER=pixman",
             "-e", "WLR_LIBINPUT_NO_DEVICES=1", "-e", "SWAYSOCK=/run/rig/sway.sock", IMAGE, "sway", "-c", "/run/rig/sway.conf"],
            stdout=subprocess.DEVNULL, stderr=open(self.dir / "sway.log", "w"))
        until = time.monotonic() + 20
        while not (self.dir / "sway.sock").exists() or not list(self.dir.glob("wayland-*")):
            if time.monotonic() > until or self.box.poll() is not None:
                raise RuntimeError("the rig did not start: " + (self.dir / "sway.log").read_text()[-600:])
            time.sleep(0.05)
        self.display = next(p for p in self.dir.glob("wayland-*") if not p.name.endswith(".lock"))
        self.pointer = Pointer(self.display, self.size)
        self.pointer.move(*self.at)
        self.serve(self.dir / "hypr/rig/.socket.sock", socket.SOCK_STREAM, self.hyprland)
        self.serve(self.dir / ".ydotool_socket", socket.SOCK_DGRAM, self.input)
        self.start(["wtype", "-s", "7200000", "-k", "Shift_L"])
        return self

    def __exit__(self, *_):
        self.stopped = True
        for app in self.apps:
            app.terminate()
        try:
            self.sway(0, "exit")
            self.box.wait(timeout=5)
        except (OSError, ValueError, struct.error, subprocess.TimeoutExpired):
            pass
        subprocess.run(["podman", "rm", "-f", "-t", "1", self.name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.box.wait(timeout=20)
        shutil.rmtree(self.dir, ignore_errors=True)

    @property
    def env(self):
        bus = os.environ.get("DBUS_SESSION_BUS_ADDRESS") or f"unix:path=/run/user/{os.getuid()}/bus"
        return {"XDG_RUNTIME_DIR": str(self.dir), "WAYLAND_DISPLAY": self.display.name, "HYPRLAND_INSTANCE_SIGNATURE": "rig",
                "YDOTOOL_SOCKET": str(self.dir / ".ydotool_socket"), "DBUS_SESSION_BUS_ADDRESS": bus}

    def start(self, command, **env):
        software = {"GSK_RENDERER": "cairo", "GDK_BACKEND": "wayland", "GDK_DISABLE": "gl,vulkan,dmabuf", "LIBGL_ALWAYS_SOFTWARE": "1"}
        session = {k: v for k, v in os.environ.items() if k != "NO_AT_BRIDGE"}
        app = subprocess.Popen(command, env={**session, **self.env, **software, **env})
        self.apps.append(app)
        return app

    def serve(self, path, kind, answer):
        server = socket.socket(socket.AF_UNIX, kind)
        server.bind(str(path))
        if kind == socket.SOCK_STREAM:
            server.listen(16)

        def loop():
            while not self.stopped:
                try:
                    if kind == socket.SOCK_DGRAM:
                        answer(server.recv(4096))
                        continue
                    peer, _ = server.accept()
                    with peer:
                        peer.sendall(answer(peer.recv(65536).decode()).encode())
                except OSError:
                    continue

        threading.Thread(target=loop, daemon=True).start()

    def sway(self, kind, said=""):
        with socket.socket(socket.AF_UNIX) as sock:
            sock.connect(str(self.dir / "sway.sock"))
            body = said.encode()
            sock.sendall(b"i3-ipc" + struct.pack("=II", len(body), kind) + body)
            head = b""
            while len(head) < 14:
                part = sock.recv(14 - len(head))
                if not part:
                    raise OSError("sway is gone")
                head += part
            size = struct.unpack("=I", head[6:10])[0]
            data = b""
            while len(data) < size:
                data += sock.recv(size - len(data))
            return json.loads(data)

    def clients(self):
        out = []

        def walk(node, space, floating=False):
            if node.get("type") == "workspace":
                space = node
            if node.get("pid") and node.get("type") in ("con", "floating_con"):
                r = node["rect"]
                out.append({"address": hex(node["id"]), "mapped": True, "class": node.get("app_id") or "", "initialClass": node.get("app_id") or "",
                            "title": node.get("name") or "", "pid": node["pid"], "at": [r["x"], r["y"]], "size": [r["width"], r["height"]],
                            "monitor": 0, "workspace": {"id": space.get("num", 1), "name": space["name"]}, "floating": floating, "fullscreen": 0,
                            "focusHistoryID": 0 if node.get("focused") else 1 + len(out)})
            for child in node.get("nodes", []):
                walk(child, space, floating)
            for child in node.get("floating_nodes", []):
                walk(child, space, True)

        walk(self.sway(4), None)
        return out

    def hyprland(self, said):
        said = said.split("/", 1)[1] if "/" in said[:8] else said
        if said == "clients":
            return json.dumps(self.clients())
        if said == "activewindow":
            return json.dumps(next((c for c in self.clients() if c["focusHistoryID"] == 0), {}))
        if said == "monitors":
            return json.dumps([{"id": 0, "name": "HEADLESS-1", "x": 0, "y": 0, "width": self.size[0], "height": self.size[1], "scale": 1.0,
                                "transform": 0, "focused": True, "activeWorkspace": {"id": 1, "name": "1"}, "specialWorkspace": {"id": 0, "name": ""}}])
        if said == "cursorpos":
            return json.dumps({"x": self.at[0], "y": self.at[1]})
        if said == "layers":
            return json.dumps({"HEADLESS-1": {"levels": {"0": [], "1": [], "2": [], "3": []}}})
        if said == "locked":
            return json.dumps({"locked": self.locked})
        move = re.search(r"cursor\.move\(\{ x = (-?\d+), y = (-?\d+)", said)
        if move:
            self.at = (int(move.group(1)), int(move.group(2)))
            self.pointer.move(*self.at)
            return "ok"
        focus = re.search(r"address:(0x[0-9a-f]+)", said)
        if focus:
            self.sway(0, f"[con_id={int(focus.group(1), 16)}] focus")
            return "ok"
        return "unknown request"

    def input(self, data):
        for at in range(0, len(data) - 23, 24):
            _, _, kind, code, value = struct.unpack("=qqHHi", data[at:at + 24])
            if kind == 1 and code >= 0x110:
                self.pointer.button(code, value)
            elif kind == 2 and code == 8:
                self.pointer.wheel(value)
            elif kind == 2 and code in (0, 1) and value:
                self.slide(code, value)

    def slide(self, axis, value):
        """A relative motion, sped up as the compositor does it for a mouse: far motions go twice as far as they say."""
        moved = value * 2 if abs(value) > 12 else value
        at = list(self.at)
        at[axis] = min(self.size[axis] - 1, max(0, at[axis] + moved))
        self.at = tuple(at)
        self.pointer.move(*self.at)
