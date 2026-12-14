"""The first drawing of Diablo's own head: hair, skin and eyes as strokes, his own drawn horns and mouths kept."""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).parent))
import milim

CELL, K = 512, 4
ASSETS = Path(__file__).resolve().parents[3] / "assets/faces"
SKIN, SHADE = (246, 227, 220), (226, 196, 192)
INK = (24, 22, 30)
HAIR, HAIR_BACK, STRAND, EDGE = (33, 36, 46), (20, 21, 28), (84, 93, 112), (10, 10, 14)
RED, GOLD = (222, 48, 58), (246, 196, 84)
IRIS, IRIS_LOW = (255, 190, 40), (255, 226, 120)
HORNS = {"violet": (165, 139, 245), "black": (46, 44, 58), "red": (150, 30, 44)}


def curve(points, closed=False, steps=14):
    """A smooth line through the points; a point with a third value is a corner."""
    if closed:
        first = next((i for i, p in enumerate(points) if len(p) > 2), 0)
        points = points[first:] + points[:first] + [points[first]]
    runs, run = [], [points[0]]
    for p in points[1:]:
        run.append(p)
        if len(p) > 2:
            runs.append(run)
            run = [p]
    if len(run) > 1:
        runs.append(run)
    out = []
    for run in runs:
        q = np.array([p[:2] for p in run], float)
        q = np.vstack([2 * q[0] - q[1], q, 2 * q[-1] - q[-2]])
        for a, b, c, d in zip(q, q[1:], q[2:], q[3:]):
            for t in np.linspace(0, 1, steps, endpoint=False):
                out.append(0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t ** 2 + (3 * b - a - 3 * c + d) * t ** 3))
        out.append(q[-2])
    return np.array(out)


def blank():
    return Image.new("RGBA", (CELL * K, CELL * K))


def down(image):
    return image.resize((CELL, CELL), Image.LANCZOS)


def fill(image, points, colour):
    ImageDraw.Draw(image).polygon([(x * K, y * K) for x, y in curve(points, True)], fill=(*colour, 255))


def stroke(image, points, width, colour, start=0.25, end=0.1, belly=0.45):
    """One pull of the brush: thin where it lands, full at `belly`, thin where it lifts, a little unsteady."""
    line = curve(points, steps=40)
    along = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(line, axis=0).T))])
    t = along / along[-1]
    press = np.interp(t, [0, belly, 1], [start, 1, end])
    press = np.sin(press * np.pi / 2)
    rng = np.random.default_rng(int(abs(points[0][0] * 7 + points[-1][1] * 13)))
    press *= 1 + 0.07 * np.interp(t, np.linspace(0, 1, 9), rng.normal(size=9))
    n = np.gradient(line, axis=0)
    n = np.stack([-n[:, 1], n[:, 0]], 1) / np.maximum(np.hypot(*n.T), 1e-6)[:, None]
    half = (width / 2 * press)[:, None]
    draw = ImageDraw.Draw(image)
    draw.polygon([tuple(p * K) for p in np.vstack([line + n * half, (line - n * half)[::-1]])], fill=(*colour, 255))
    for p, r in ((line[0], half[0, 0]), (line[-1], half[-1, 0])):
        draw.ellipse([*(K * (p - r)), *(K * (p + r))], fill=(*colour, 255))


def flip(points):
    return [(512 - p[0], *p[1:]) for p in points]


# ---- the head -------------------------------------------------------------------------------
FACE = [(132, 200), (133, 262), (142, 316), (164, 358), (204, 392), (236, 408), (256, 411), (276, 408), (308, 392),
        (348, 358), (370, 316), (379, 262), (380, 200), (330, 130), (256, 110), (182, 130)]
BACK = [(98, 180, 1), (90, 214), (70, 246, 1), (92, 244, 1), (86, 284), (66, 312, 1), (96, 304, 1), (98, 336),
        (88, 366, 1), (120, 348, 1), (134, 368), (138, 392, 1), (170, 356, 1), (256, 350), (342, 356, 1),
        (376, 372), (380, 394, 1), (392, 346, 1), (408, 358), (426, 364, 1), (414, 304, 1), (430, 308),
        (450, 306, 1), (420, 244, 1), (432, 244), (446, 238, 1), (424, 212), (414, 180, 1), (340, 110), (256, 90), (170, 110)]
# Swept back: the forehead is clear, a widow's peak a little off the middle, a short lock before each ear.
SWEPT = [(112, 300, 1), (94, 240), (98, 188), (118, 142), (156, 104), (204, 82), (250, 79), (264, 88, 1), (292, 77), (340, 88),
         (384, 122), (412, 172), (418, 236), (402, 306, 1), (392, 270), (380, 246), (374, 214), (352, 184), (316, 168),
         (282, 172), (246, 194, 1), (224, 174), (194, 168), (160, 184), (140, 216), (134, 250), (126, 274)]
SWEPT_LINES = [
    ([(246, 192), (232, 160), (204, 130), (168, 112)], 5), ([(222, 174), (196, 146), (160, 134), (126, 142)], 4.5),
    ([(184, 170), (158, 160), (130, 168), (108, 194)], 4.5), ([(150, 196), (126, 208), (110, 234), (106, 262)], 4),
    ([(250, 188), (254, 150), (246, 116), (222, 90)], 4.5), ([(318, 170), (342, 146), (348, 122), (342, 96)], 4.5),
    ([(352, 184), (372, 158), (376, 136), (366, 112)], 4.5), ([(370, 206), (392, 196), (402, 176), (400, 154)], 4),
    ([(382, 246), (396, 236), (406, 218), (410, 198)], 4)]
SWEPT_RED = ([(272, 178), (290, 150), (298, 118), (288, 84)], 15)
SWEPT_GOLD = ([(300, 170), (320, 146), (328, 118), (322, 90)], 11)
LOOSE = [(262, 178, 1), (284, 188), (294, 208), (290, 226), (274, 244, 1), (278, 224), (270, 204), (246, 190, 1)]
LOOSE_RED = ([(288, 96), (262, 124), (258, 158), (280, 190), (286, 216), (275, 242)], 13)
LOOSE_GOLD = ([(298, 170), (318, 146), (326, 118), (320, 90)], 12)
# The show's fringe: long uneven points over the forehead, parted to one side.
FRINGE = [(112, 318, 1), (92, 240), (98, 188), (118, 142), (156, 104), (204, 82), (250, 79), (264, 88, 1), (292, 77), (340, 88),
          (384, 122), (412, 172), (420, 240), (404, 322, 1), (390, 280), (376, 232, 1), (374, 262), (358, 290, 1), (352, 244), (330, 200, 1),
          (328, 226), (314, 250, 1), (306, 214), (290, 184, 1), (288, 232), (262, 288, 1), (256, 236), (246, 190, 1), (240, 224),
          (222, 252, 1), (220, 218), (208, 188, 1), (192, 226), (164, 252, 1), (164, 222), (156, 214, 1), (148, 252), (128, 282)]
FRINGE_LINES = [([(246, 192), (238, 160), (234, 130), (240, 100)], 4.5), ([(208, 190), (200, 160), (202, 130), (214, 104)], 4.5),
                ([(156, 214), (146, 184), (152, 150), (172, 120)], 4.5), ([(290, 186), (282, 150), (280, 120), (278, 98)], 4.5),
                ([(332, 202), (330, 170), (316, 130), (300, 100)], 4.5), ([(376, 234), (376, 194), (360, 150), (336, 110)], 4.5),
                ([(122, 262), (110, 226), (116, 180), (136, 144)], 4), ([(396, 262), (402, 220), (392, 170), (370, 130)], 4)]
FRINGE_RED = ([(272, 92), (284, 140), (312, 190), (346, 236), (366, 258)], 14)
FRINGE_GOLD = ([(318, 106), (334, 138), (352, 172), (366, 196)], 11)
HAIRS = {"swept": (SWEPT, SWEPT_LINES, SWEPT_RED, SWEPT_GOLD, None), "loose": (SWEPT, SWEPT_LINES, LOOSE_RED, LOOSE_GOLD, LOOSE),
         "fringe": (FRINGE, FRINGE_LINES, FRINGE_RED, FRINGE_GOLD, None)}
BACK_LINES = [([(92, 244), (98, 224), (102, 206)], 4), ([(96, 304), (100, 282), (104, 262)], 4), ([(120, 348), (114, 326), (112, 304)], 4),
              ([(420, 244), (414, 226), (410, 210)], 4), ([(414, 304), (410, 282), (406, 264)], 4), ([(392, 346), (398, 326), (400, 306)], 4)]


def tinted(image, colour):
    return milim.coloured(colour, image.getchannel("A"))


def horns(colour, grow=1.12, rise=40):
    drawn = Image.open(ASSETS / "horns/1.png").convert("RGBA")
    size = round(CELL * grow)
    big = tinted(drawn, colour).resize((size, size), Image.LANCZOS)
    out = Image.new("RGBA", (CELL, CELL))
    out.paste(big, ((CELL - size) // 2, -round(96 * grow) + 96 - rise))
    return out


def back():
    image = blank()
    fill(image, BACK, HAIR_BACK)
    for points, width in BACK_LINES:
        stroke(image, points, width, STRAND, 0.1, 0.1)
    return down(image)


def skin():
    image = blank()
    fill(image, FACE, SKIN)
    return down(image)


def hair(kind):
    """(colour, lines, streaks)"""
    shape, lines, red, gold, loose = HAIRS[kind]
    colour, drawn, streaks = blank(), blank(), blank()
    fill(colour, shape, HAIR)
    for points, width in lines:
        stroke(drawn, points, width, STRAND, 0.1, 0.5)
    if loose:
        fill(colour, loose, HAIR)
        stroke(drawn, [(247, 190), (270, 204), (279, 224), (274, 243)], 4, EDGE, 0.2, 0.2)
    stroke(streaks, red[0], red[1], RED, 0.15, 0.1)
    stroke(streaks, gold[0], gold[1], GOLD, 0.15, 0.1)
    return down(colour), down(drawn), down(streaks)


# ---- eyes: left at x 190, right at 322, on y 262 -------------------------------------------
LEFT, RIGHT, LEVEL = 192, 320, 262


def eye(image, side, lid=0.45, low=1.0, look=(0, 0), slant=0.0):
    """A dark almond with a golden iris: `lid` is how far the upper lid is down, `slant` how much it falls to the nose."""
    x0, sign = (LEFT, -1) if side == "left" else (RIGHT, 1)
    at = lambda u, y: (x0 + sign * u, LEVEL + y)
    top = -26 + 24 * lid
    outer, inner = at(36, -5 - 5 * slant), at(-32, 6 + 8 * slant)
    upper = [outer, at(20, top + 1 - 5 * slant), at(-8, top + 2 + 5 * slant), inner]
    white = blank()
    fill(white, [(*outer, 1), *upper[1:3], (*inner, 1), at(-12, 15 * low + 1), at(14, 14 * low)], INK)
    iris = blank()
    draw = ImageDraw.Draw(iris)
    cx, cy, r = x0 + look[0], LEVEL + look[1] - 2, 15.5
    disc = [K * (cx - r), K * (cy - r), K * (cx + r), K * (cy + r)]
    draw.ellipse(disc, fill=(*IRIS, 255))
    draw.chord(disc, 25, 155, fill=(*IRIS_LOW, 255))
    draw.ellipse([K * (cx - 4), K * (cy - 12), K * (cx + 4), K * (cy + 12)], fill=(*INK, 255))
    inside = np.asarray(white.getchannel("A").filter(ImageFilter.MinFilter(9)))
    shown = np.asarray(iris).copy()
    shown[..., 3] = np.minimum(shown[..., 3], inside)
    white.alpha_composite(Image.fromarray(shown))
    stroke(white, upper, 11, INK, 0.45, 0.3, 0.4)
    image.alpha_composite(white)


def shut(image, side, smile=False, width=9):
    x0, sign = (LEFT, -1) if side == "left" else (RIGHT, 1)
    bow = -15 if smile else 12
    stroke(image, [(x0 + sign * 33, LEVEL + (6 if smile else -2)), (x0 + sign * 2, LEVEL + bow), (x0 - sign * 29, LEVEL + (8 if smile else 0))], width, INK, 0.4, 0.4)


def brow(image, side, rise=0, slant=0.0, arch=5):
    """`rise` lifts it, `slant` drops the end by the nose."""
    x0, sign = (LEFT, -1) if side == "left" else (RIGHT, 1)
    y = 226 - rise
    stroke(image, [(x0 - sign * 27, y + 5 + 10 * slant), (x0 + sign * 2, y + 1 - arch / 2), (x0 + sign * 20, y - arch), (x0 + sign * 38, y + 6 - 5 * slant)], 10.5, INK, 0.65, 0.12, 0.35)


def eyes(**how):
    """One picture of both eyes, one of both brows."""
    look, lines = blank(), blank()
    for side in ("left", "right"):
        this = {**{k: v for k, v in how.items() if k not in ("left", "right")}, **how.get(side, {})}
        kind = this.pop("kind", "eye")
        arc = {k: this.pop(k) for k in ("rise", "arch") if k in this}
        arc["slant"] = this.pop("brow", 0.2)
        if kind == "eye":
            eye(look, side, **this)
        else:
            shut(look, side, kind == "smile")
        brow(lines, side, **arc)
    return down(look), down(lines)


# ---- mouths: his own where he drew one ------------------------------------------------------
def his(path, top=300, bold=0.8, size=1.0, at=(256, 346), turn=0):
    """The mouth of one of his drawings, a hair bolder so a thin line survives on pale skin."""
    image = Image.open(ASSETS / path).convert("RGBA")
    ink = np.asarray(image.getchannel("A")).copy()
    ink[:top] = 0
    part = Image.fromarray(ink)
    part = part.crop(part.getbbox())
    part = part.resize((round(part.width * size * K), round(part.height * size * K)), Image.LANCZOS).rotate(turn, Image.BICUBIC, expand=True)
    big = Image.new("L", (CELL * K, CELL * K))
    big.paste(part, (round(at[0] * K - part.width / 2), round(at[1] * K - part.height / 2)))
    return milim.coloured(INK, milim.bolder(np.asarray(big) > 110, bold * K / 2).resize((CELL, CELL), Image.LANCZOS))


def lined(*strokes):
    image = blank()
    for points, width in strokes:
        stroke(image, points, width, INK, 0.35, 0.3)
    return down(image)


def filled(points):
    image = blank()
    fill(image, points, INK)
    return down(image)


MOUTHS = {
    "smile": lambda: his("resting/1.png", size=0.86),
    "knowing": lambda: lined(([(210, 342), (240, 355), (276, 349), (304, 326)], 8.5), ([(296, 325), (305, 323), (311, 331)], 6)),
    "flat": lambda: lined(([(226, 346), (256, 343), (288, 345)], 8)),
    "doubt": lambda: lined(([(222, 350), (252, 342), (296, 336)], 8)),
    "down": lambda: lined(([(222, 354), (256, 340), (290, 354)], 8)),
    "small": lambda: filled([(244, 349), (256, 336), (268, 350), (256, 363)]),
}
FACES = {
    "calm": (dict(lid=.36, brow=.05, left=dict(rise=1), right=dict(rise=8, arch=8)), "smile"),
    "raised brow": (dict(lid=.42, left=dict(lid=.55, brow=.5, rise=-4), right=dict(lid=.15, rise=24, arch=12, brow=-.1)), "smile"),
    "listening": (dict(lid=.1, rise=9, brow=.05, arch=7), "smile"),
    "thinking": (dict(lid=.3, look=(9, -7), left=dict(rise=-2, brow=.5), right=dict(rise=14, arch=9)), "flat"),
    "knowing": (dict(lid=.62, left=dict(rise=-4, brow=.5), right=dict(rise=12, arch=10)), "knowing"),
    "pleased": (dict(kind="smile", rise=4), "smile"),
    "wink": (dict(lid=.3, left=dict(kind="smile", rise=-4), right=dict(rise=16, arch=10)), "knowing"),
    "asleep": (dict(kind="shut", rise=-2, arch=3), "smile"),
    "doubting": (dict(lid=.5, look=(-9, 0), left=dict(rise=18, arch=12, brow=-.1), right=dict(lid=.62, rise=-6, brow=.7)), "doubt"),
    "displeased": (dict(lid=.55, slant=.5, rise=-8, brow=1.1, arch=0), "flat"),
    "regret": (dict(lid=.4, slant=-.45, look=(0, 4), rise=4, brow=-1, arch=2), "down"),
    "surprised": (dict(lid=-.15, low=1.15, rise=22, arch=10, brow=0), "small"),
}


def head(kind="loose", horn="violet"):
    """(everything behind the features, everything in front of them)"""
    behind = back()
    behind.alpha_composite(skin())
    front = Image.new("RGBA", (CELL, CELL))
    for image in (*hair(kind), horns(HORNS[horn])):
        front.alpha_composite(image)
    return behind, front


def whole(face, kind="loose", horn="violet", state=(127, 179, 212), mouth=None, shared={}):
    """The face as the orb lays it: haze, rim, back, eyes, mouth, hair, brows."""
    key = kind, horn
    if key not in shared:
        behind, front = head(kind, horn)
        shared[key] = behind, front, milim.glow(behind, front)
    behind, front, (rim, haze, _) = shared[key]
    how, said = FACES[face]
    look, brows = eyes(**how)
    pad = (milim.GLOW - CELL) // 2
    out = Image.new("RGBA", (milim.GLOW, milim.GLOW))
    for mask in (haze, rim):
        out.alpha_composite(milim.coloured(state, mask.getchannel("A")))
    for image in (behind, look, mouth or MOUTHS[said](), front, brows):
        out.alpha_composite(image, (pad, pad))
    return out


# ---- the sheet to draw on -------------------------------------------------------------------
SHEET = 4 * CELL
BIG = 2 * CELL


def at_double(draw_it):
    """The pictures `draw_it` makes, for the big head: twice the size, as sharp."""
    global down
    once, down = down, lambda image: image.resize((BIG, BIG), Image.LANCZOS)
    try:
        return draw_it()
    finally:
        down = once


def sheet(path, kind="loose", horn="violet"):
    """A new OpenRaster sheet: the head large, then every face once. What another face already shows is locked."""
    import io
    import zipfile
    from PIL import ImageFont

    path = Path(path)
    if path.exists():
        sys.exit(f"{path} exists: never written over")
    empty = lambda: Image.new("RGBA", (SHEET, SHEET))
    names = ["add-ons", "eyebrows", "eyes", "mouths", "horns", "hair streaks", "hair lines", "hair colour", "same mouth again", "hair and horns", "face", "hair behind",
             "hair behind, small", "labels", "lines", "paper"]
    open_ones = {"add-ons", "eyebrows", "eyes", "mouths", "hair streaks", "hair lines", "hair colour", "hair behind"}
    made = {name: empty() for name in names}
    colour, lines, streaks = at_double(lambda: hair(kind))
    for name, image in {"hair colour": colour, "hair lines": lines, "hair streaks": streaks, "hair behind": at_double(back), "face": at_double(skin),
                        "horns": horns(HORNS[horn]).resize((BIG, BIG), Image.LANCZOS)}.items():
        made[name].paste(image, (0, 0))
    _, front = head(kind, horn)
    spots = [(x, y) for y in range(4) for x in range(4) if x > 1 or y > 1]
    font = ImageFont.load_default(30)
    write, rule = ImageDraw.Draw(made["labels"]), ImageDraw.Draw(made["lines"])
    made["paper"].paste((244, 242, 240, 255), (0, 0, SHEET, SHEET))
    write.text((24, 18), "hair", fill=(90, 90, 100, 255), font=font)
    rule.rectangle([0, 0, BIG, BIG], outline=(190, 190, 196, 255), width=2)
    used = set()
    for (x, y), (face, (how, said)) in zip(spots, FACES.items()):
        spot = (x * CELL, y * CELL)
        look, brows = eyes(**how)
        made["eyes"].paste(look, spot)
        made["eyebrows"].paste(brows, spot)
        made["same mouth again" if said in used else "mouths"].paste(MOUTHS[said](), spot)
        used.add(said)
        made["face"].paste(skin(), spot)
        made["hair behind, small"].paste(back(), spot)
        made["hair and horns"].paste(front, spot)
        write.text((spot[0] + 20, spot[1] + 14), face, fill=(90, 90, 100, 255), font=font)
        rule.rectangle([*spot, spot[0] + CELL, spot[1] + CELL], outline=(190, 190, 196, 255), width=2)
    merged = empty()
    for name in reversed(names):
        merged.alpha_composite(made[name])
    png = lambda image: (image.save(data := io.BytesIO(), "PNG"), data.getvalue())[1]
    rows = "".join(f'  <layer composite-op="svg:src-over" name="{name}" opacity="1" src="data/l{i}.png" visibility="visible" x="0" y="0"'
                   + (' selected="true"' if name == "eyes" else "") + ("" if name in open_ones else ' edit-locked="true"') + "/>\n" for i, name in enumerate(names))
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "x", zipfile.ZIP_DEFLATED) as ora:
        ora.writestr(zipfile.ZipInfo("mimetype"), "image/openraster")
        for i, name in enumerate(names):
            ora.writestr(f"data/l{i}.png", png(made[name]))
        ora.writestr("stack.xml", f'<?xml version="1.0" encoding="UTF-8"?>\n<image w="{SHEET}" h="{SHEET}" version="0.0.1" xres="300" yres="300">\n <stack>\n{rows} </stack>\n</image>\n')
        ora.writestr("mergedimage.png", png(merged))
        ora.writestr("Thumbnails/thumbnail.png", png(merged.resize((256, 256), Image.LANCZOS)))
    return merged


if __name__ == "__main__":
    sheet(*sys.argv[1:])
