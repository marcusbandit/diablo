"""The pictures of the fake hub. A made up provider answers with a drawn fox, and a video of it takes half a minute, so
turning it on, a picture, a change to it and a video with its card can all be tried for nothing."""

import base64
import json
import math
import re
import struct
import subprocess
import time
import zlib

import httpx

SIDE = 768
SKY, SNOW, FAR, FUR, WHITE, DARK = (196, 214, 226), (244, 247, 250), (222, 231, 238), (206, 98, 48), (250, 244, 236), (52, 40, 38)
started = {}
last = {}


def _oval(x, y, rx, ry, turn=0.0):
    turn = math.radians(turn)
    points = [(rx * math.cos(a / 24 * math.pi), ry * math.sin(a / 24 * math.pi)) for a in range(48)]
    return [(x + px * math.cos(turn) - py * math.sin(turn), y + px * math.sin(turn) + py * math.cos(turn)) for px, py in points]


def _fox(size, along):
    """The fox as filled shapes, in a square of 100, standing on 80."""
    shapes = [(_oval(27, 62, 16, 7, -24), FUR), (_oval(17, 67, 6, 5, -24), WHITE), (_oval(48, 62, 18, 11), FUR),
              *[([(x, 66), (x + 5, 66), (x + 4, 80), (x + 1, 80)], DARK) for x in (35, 41, 55, 61)],
              ([(58, 38), (60, 24), (68, 36)], FUR), ([(72, 36), (80, 24), (81, 39)], FUR), (_oval(69, 45, 13, 11), FUR),
              ([(60, 49), (78, 49), (71, 60)], WHITE), (_oval(65, 44, 1.5, 2), DARK), (_oval(75, 44, 1.5, 2), DARK), (_oval(71, 57, 2, 1.6), DARK)]
    return [([(50 + along + (x - 50) * size, 80 + (y - 80) * size) for x, y in points], colour) for points, colour in shapes]


def _raw(wide=SIDE, high=SIDE, size=1.0, along=0.0):
    rows = [bytearray(bytes(SKY) * wide) for _ in range(high)]
    left = (wide - high) / 2
    snow = [(x * 38.2 % 100, (x * 23.7 + x * x * 1.9) % 74) for x in range(60)]
    scene = [(_oval(18, 100, 60, 42), FAR), (_oval(86, 104, 70, 40), FAR), (_oval(50, 128, 130, 56), SNOW),
             *[(_oval(x * 1.8 - 40, y, 0.7, 0.7), SNOW) for x, y in snow], *_fox(size, along)]
    for points, colour in scene:
        points = [(left + x * high / 100, y * high / 100) for x, y in points]
        for y in range(max(0, int(min(p[1] for p in points))), min(high, int(max(p[1] for p in points)) + 1)):
            cuts = sorted(ax + (y - ay) * (bx - ax) / (by - ay) for (ax, ay), (bx, by) in zip(points, points[1:] + points[:1]) if (ay <= y) != (by <= y))
            for start, end in zip(cuts[::2], cuts[1::2]):
                start, end = max(0, round(start)), min(wide, round(end))
                if end > start:
                    rows[y][start * 3:end * 3] = bytes(colour) * (end - start)
    return b"".join(rows)


def _png(data, side):
    def chunk(name, body):
        return struct.pack(">I", len(body)) + name + body + struct.pack(">I", zlib.crc32(name + body))

    rows = b"".join(b"\0" + data[y * side * 3:(y + 1) * side * 3] for y in range(side))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows, 6)) + chunk(b"IEND", b"")


def _ffmpeg(data, *more):
    import imageio_ffmpeg

    return subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", *more], input=data, capture_output=True, timeout=60, check=True).stdout


def picture(size=1.0):
    return _png(_raw(size=size), SIDE)


def video(folder):
    """The fox walking, or only the first bytes of a video where there is no ffmpeg to make one, as in CI."""
    path = folder / "fox.mp4"
    if not path.exists():
        try:
            import imageio_ffmpeg  # noqa: F401
        except ImportError:
            return b"\x00\x00\x00\x18ftypmp42" + bytes(64)
        frames = b"".join(_raw(640, 360, 0.8, -60 + each * 2) for each in range(60))
        _ffmpeg(frames, "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "640x360", "-r", "12", "-i", "pipe:0", "-pix_fmt", "yuv420p", "-c:v", "libx264", "-movflags", "+faststart", "-y", str(path))
    return path.read_bytes()


def ready(folder):
    from hub.parts.pictures import making, providers, safety

    def answer(request):
        path = request.url.path
        if path.endswith("/images"):
            time.sleep(1.5)
            asked = json.loads(request.content)
            size = 0.55 if re.search("small", asked["prompt"], re.I) else 1.0
            return httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(picture(size)).decode()}], "usage": {"cost": 0.0336}})
        if path.endswith("/videos"):
            started["fox"] = time.time()
            return httpx.Response(200, json={"id": "fox", "status": "pending"})
        if path.endswith("/content"):
            return httpx.Response(200, content=video(folder))
        done = time.time() - started.get("fox", 0) > 20
        return httpx.Response(200, json={"status": "completed", "unsigned_urls": [f"{request.url}/content"], "usage": {"cost": 0.35}} if done else {"status": "in_progress"})

    providers.client = lambda timeout: httpx.Client(transport=httpx.MockTransport(answer))
    safety.ask = lambda content: json.dumps({"people": False, "changes_person": False, "sexual": False})
    making.LOOK_EVERY_S = 3


def seed(folder, now):
    """A picture with a change to it and a video, as {name: block of a reply}."""
    from hub.parts.artifacts import artifacts, media
    from hub.parts.pictures import store

    def job(kind, title, cost, before, state=store.DONE, found=None, problem=""):
        made = store.begin(kind, "openrouter:example", title, {"title": title}, cost, 1000, now=now - before)
        store.end(made, state, cost, problem, artifact=found["id"] if found else "", version=found["version"] if found else 0)

    about = {"model": "Nano Banana 3", "prompt": "A fox in the snow, soft morning light"}
    first = artifacts.create("image", "Fox in the snow", json.dumps({**media.keep("image", picture()), **about}), now=now - 1500)
    fox = artifacts.update(first["id"], 1, content=json.dumps({**media.keep("image", picture(0.55)), **about, "prompt": "Make the fox smaller"}), note="Make the fox smaller", now=now - 1400)
    runs = artifacts.create("video", "The fox runs", json.dumps({**media.keep("video", video(folder)), "seconds": 5, "model": "Gemini Omni 1.2 Flash", "prompt": "The fox runs through the snow"}), now=now - 1300)
    job("image", "Fox in the snow", 0.0336, 1500, found=first)
    job("image", "Fox in the snow", 0.0353, 1400, found=fox)
    job("video", "The fox runs", 0.35, 1300, found=runs)
    job("image", "A castle of cheese", 0.0, 90000, store.FAILED, problem="the provider refused it")
    last["picture"] = fox["id"]
    return {"fox": artifacts.block(fox, fox["content"]) if "content" in fox else artifacts.block(fox, artifacts.get(fox["id"])["content"]),
            "runs": artifacts.block(runs, artifacts.get(runs["id"])["content"])}


def answer(text, conv="main"):
    """What the canned brain does when he asks for a picture or a video, through the real tools. None for anything else."""
    from hub import toolcall
    from hub.parts.artifacts import artifacts

    def run(name, **arguments):
        return toolcall.run(name, arguments, toolcall.Call(brain="api", conv=conv, turn=""))

    low = text.lower()
    if text.startswith("[answer to question"):
        wanted = last.pop("video", None)
        return ("It is being made and comes by itself." if run("video_make", **wanted).startswith("started") else "It did not start.", []) if wanted else None
    if "video" in low:
        last["video"] = {"prompt": text.strip(), "title": "The fox runs"}
        said = run("video_make", **last["video"])
        return "I put the price on a card for you." if said.startswith("Not run yet") else said, []
    if "draw" in low or "smaller" in low:
        more = {"artifact": last["picture"]} if "smaller" in low and "picture" in last else {"title": "Fox in the snow"}
        said = run("picture_make", prompt=text.strip(), **more)
        made = re.search(r"made artifact ([0-9a-f]{12})", said)
        if not made:
            return said, []
        last["picture"] = made[1]
        found = artifacts.get(made[1])
        return "Here it is.", [artifacts.block(found, found["content"])]
    return None
