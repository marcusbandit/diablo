"""Screenshots without Diablo in them: what `grim` sees, minus everything the orb's program draws.

The card, the input field, the orb and the marks lie over the windows, so a capture would show them to the
assistant that took it, and OCR would read and click its own words. Hyprland can hide a layer from captures only
by painting a black box where it is (its no_screen_share rule), over the very window that is being read. So each
capture is mended instead: presence says where it draws (Boxes.qml), the capture is taken, and those patches are
painted again from the windows beneath, which grim captures one by one without anything over them (grim -T). The
screen itself never changes, so nothing flickers.

grim() takes grim's own arguments. `python3 -m voice.clean` is the same on the command line, which deploy/grim
runs for agents. Without presence, or with nothing of it on screen, the capture is grim's own."""

import io
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

REAL = os.environ.get("DIABLO_GRIM") or "grim"
PAD = 24
ASK_S = 0.3
VALUED = {"-g", "-o", "-s", "-t", "-q", "-l"}
JPEG_QUALITY = 80


class Done:
    """What subprocess.run gives back, for a capture that was mended here."""

    def __init__(self, stdout=b"", stderr=b"", returncode=0):
        self.stdout, self.stderr, self.returncode = stdout, stderr, returncode


def socket_path():
    named = os.environ.get("DIABLO_PRESENCE_SOCKET")
    return Path(named) if named else Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / "diablo-presence.sock"


def ask(message, path=None):
    """One line to the orb's program and its answer, or None when it is not there."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as link:
            link.settimeout(ASK_S)
            link.connect(str(path or socket_path()))
            link.sendall(json.dumps(message).encode() + b"\n")
            data = b""
            while not data.endswith(b"\n"):
                more = link.recv(65536)
                if not more:
                    break
                data += more
        got = json.loads(data)
    except (OSError, ValueError):
        return None
    return got if isinstance(got, dict) else None


def boxes():
    """Every rectangle the orb's program draws in right now, (x, y, w, h) in global logical pixels, a shadow's width wider."""
    out = []
    for box in (ask({"ask": "boxes"}) or {}).get("boxes") or []:
        try:
            x, y, w, h = (float(v) for v in box)
        except (TypeError, ValueError):
            continue
        if w > 0 and h > 0:
            out.append((x - PAD, y - PAD, w + 2 * PAD, h + 2 * PAD))
    return out


def let_through(seconds=1.5):
    """A click of ours is coming: for that long no card takes the pointer."""
    ask({"pass": round(seconds * 1000)})


def overlap(a, b):
    """The part two boxes share, or None."""
    x, y = max(a[0], b[0]), max(a[1], b[1])
    w, h = min(a[0] + a[2], b[0] + b[2]) - x, min(a[1] + a[3], b[1] + b[3]) - y
    return (x, y, w, h) if w > 0 and h > 0 else None


def _hypr(what):
    try:
        done = subprocess.run(["hyprctl", "-j", what], capture_output=True, text=True, timeout=5)
        return json.loads(done.stdout or "null")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def monitor_box(monitor):
    scale = float(monitor.get("scale") or 1) or 1.0
    w, h = int(monitor.get("width") or 0), int(monitor.get("height") or 0)
    if int(monitor.get("transform") or 0) % 2:
        w, h = h, w
    return int(monitor.get("x") or 0), int(monitor.get("y") or 0), round(w / scale), round(h / scale)


def beneath(clients, monitors):
    """The windows that show, lowest first: tiled, then floating ones by how long ago each had the focus, then whatever
    is fullscreen, and a special workspace over all of those."""
    open_on = {(m.get("activeWorkspace") or {}).get("name") for m in monitors}
    special = {(m.get("specialWorkspace") or {}).get("name") for m in monitors} - {"", None}
    seen = [c for c in clients if c.get("mapped", True) and not c.get("hidden") and c.get("stableId")
            and ((c.get("workspace") or {}).get("name") in open_on | special or c.get("pinned"))]
    return sorted(seen, key=lambda c: ((c.get("workspace") or {}).get("name") in special, bool(c.get("pinned")),
                                       int(c.get("fullscreen") or 0) > 0, bool(c.get("floating")), -int(c.get("focusHistoryID") or 0)))


class Asked:
    """grim's arguments, as far as a mended capture needs them."""

    def __init__(self, args):
        self.args, self.values, self.out, self.plain = list(args), {}, None, False
        rest = iter(self.args)
        for arg in rest:
            if arg in VALUED:
                self.values[arg] = next(rest, "")
            elif arg.startswith("-") and arg != "-" or self.out is not None:
                self.plain = True
            else:
                self.out = arg
        if self.values.get("-g") == "-" or self.kind not in ("png", "jpeg", "ppm"):
            self.plain = True

    @property
    def kind(self):
        return self.values.get("-t") or "png"

    def region(self, monitors):
        if self.values.get("-g"):
            at, size = self.values["-g"].split(" ", 1)
            x, y = at.split(",")
            w, h = size.split(" ")[0].split("x")
            return int(x), int(y), int(w), int(h)
        shown = [monitor_box(m) for m in monitors if not self.values.get("-o") or m.get("name") == self.values["-o"]]
        if not shown:
            raise ValueError("no such output")
        x, y = min(b[0] for b in shown), min(b[1] for b in shown)
        return x, y, max(b[0] + b[2] for b in shown) - x, max(b[1] + b[3] for b in shown) - y

    def geometry(self):
        return [part for flag in ("-g", "-o", "-s") if self.values.get(flag) for part in (flag, self.values[flag])]


def mend(image, region, patches, windows, capture):
    """Paints every patch of a PIL image of region again: from windows, lowest first, as capture(window) gives their
    pixels, and the colour around the patch where no window is."""
    from PIL import Image

    sx, sy = image.width / region[2], image.height / region[3]

    def pixels(box):
        left, top = round((box[0] - region[0]) * sx), round((box[1] - region[1]) * sy)
        return (max(0, left), max(0, top), min(image.width, round((box[0] + box[2] - region[0]) * sx)),
                min(image.height, round((box[1] + box[3] - region[1]) * sy)))

    patches = [p for p in (overlap(patch, region) for patch in patches) if p]
    spots = [pixels(p) for p in patches]
    spots = [s for s in spots if s[2] > s[0] and s[3] > s[1]]
    around = [edge_colour(image, s) for s in spots]
    for spot, colour in zip(spots, around):
        image.paste(colour, spot)
    for window in windows:
        box = (*window["at"], *window["size"])
        on = [p for p in (overlap(patch, box) for patch in patches) if p]
        shot = capture(window) if on else None
        if shot is None:
            continue
        wx, wy = shot.width / box[2], shot.height / box[3]
        for part in on:
            spot = pixels(part)
            if spot[2] <= spot[0] or spot[3] <= spot[1]:
                continue
            cut = ((part[0] - box[0]) * wx, (part[1] - box[1]) * wy, (part[0] + part[2] - box[0]) * wx, (part[1] + part[3] - box[1]) * wy)
            size = (spot[2] - spot[0], spot[3] - spot[1])
            whole = tuple(round(v) for v in cut)
            same = (whole[2] - whole[0], whole[3] - whole[1]) == size
            image.paste(shot.crop(whole) if same else shot.resize(size, Image.Resampling.BILINEAR, box=cut), spot)
    return image


def edge_colour(image, spot):
    """The middle colour of the pixels just outside a patch."""
    left, top, right, bottom = spot
    ring = [(x, y) for x in range(left, right, 8) for y in (top - 1, bottom) if 0 <= y < image.height]
    ring += [(x, y) for y in range(top, bottom, 8) for x in (left - 1, right) if 0 <= x < image.width]
    seen = sorted((image.getpixel(p) for p in ring), key=sum)
    return seen[len(seen) // 2] if seen else (15, 17, 20)


def encode(image, kind, quality=None):
    if kind == "ppm":
        return b"P6\n%d %d\n255\n" % image.size + image.tobytes()
    out = io.BytesIO()
    if kind == "jpeg":
        image.save(out, "JPEG", quality=int(quality or JPEG_QUALITY))
    else:
        image.save(out, "PNG", compress_level=1)
    return out.getvalue()


def default_out(kind):
    folder = os.environ.get("GRIM_DEFAULT_DIR") or os.environ.get("XDG_PICTURES_DIR") or "."
    return str(Path(folder) / (time.strftime("%Y%m%d_%Hh%Mm%Ss_grim.") + ("jpg" if kind == "jpeg" else kind)))


def grim(args, timeout=10, run=None, find=boxes):
    """Runs grim with these arguments, mended. Gives back what subprocess.run would, stdout as bytes."""
    run = run or (lambda cmd: subprocess.run(cmd, capture_output=True, timeout=timeout))
    asked = Asked(args)
    command = [REAL, *asked.args]
    if asked.plain:
        return run(command)
    before = find()
    if not before:
        done = run(command)
        before = find()
        if not before:
            return done
    monitors = _hypr("monitors") or []
    try:
        region = asked.region(monitors)
    except ValueError:
        return run(command)
    if not any(overlap(box, region) for box in before):
        done = run(command)
        if not any(overlap(box, region) for box in find()):
            return done
    from PIL import Image

    def picture(*more):
        done = run([REAL, *more, "-t", "ppm", "-"])
        return (Image.open(io.BytesIO(done.stdout)).convert("RGB"), done) if done.returncode == 0 and done.stdout else (None, done)

    image, done = picture(*asked.geometry())
    if image is None:
        return done
    patches = before + find()
    mend(image, region, patches, beneath(_hypr("clients") or [], monitors), lambda window: picture("-T", window["stableId"])[0])
    data = encode(image, asked.kind, asked.values.get("-q"))
    out = asked.out or default_out(asked.kind)
    if out == "-":
        return Done(stdout=data)
    try:
        Path(out).write_bytes(data)
    except OSError as error:
        return Done(stderr=str(error).encode(), returncode=1)
    return Done()


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    try:
        done = grim(args, timeout=60)
    except Exception as error:
        print(f"the capture could not be cleaned of Diablo's own cards: {error}", file=sys.stderr)
        return 1
    sys.stdout.buffer.write(done.stdout or b"")
    sys.stderr.buffer.write(done.stderr or b"")
    return done.returncode


if __name__ == "__main__":
    sys.exit(main())
