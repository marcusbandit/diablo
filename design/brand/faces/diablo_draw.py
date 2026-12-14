"""Diablo's own head, drawn: hair, skin, eyes and brows as strokes, his own drawn horns and mouths kept."""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).parent))
import milim

CELL, K = 512, 4
ASSETS = Path(__file__).resolve().parents[3] / "assets/faces"
SKIN, INK, SHINE = (250, 233, 224), (43, 27, 46), (255, 255, 255)
SKIN_LINE = (214, 170, 158)
BONE, COAL = (246, 238, 222), (58, 52, 74)
# the hair, its lines, the horns
LOOKS = {
    "charcoal": ((50, 47, 62), (108, 103, 132), BONE),
    "midnight": ((66, 52, 112), (126, 108, 186), BONE),
    "oxblood": ((112, 26, 42), (186, 70, 84), BONE),
}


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
SKULL = [(402, 240), (380, 170), (320, 120), (256, 106), (192, 120), (132, 170), (110, 240)]
JAWS = {
    "pointed": [(112, 288), (128, 336), (166, 378), (214, 408), (256, 422), (298, 408), (346, 378), (384, 336), (400, 288)],
    "sharp": [(113, 284), (130, 326), (174, 374), (222, 414), (256, 434, 1), (290, 414), (338, 374), (382, 326), (399, 284)],
}
EAR = [(116, 252), (96, 246), (82, 262), (84, 290), (98, 310), (118, 310)]
EAR_LINE = [(106, 266), (96, 272), (98, 290)]
# The two cuts are short at the sides: a fringe of blunt points, or everything brushed up.
CUTS = {
    "fringe": ([(116, 292, 1), (104, 262), (96, 226), (72, 206, 1), (96, 186), (104, 150), (98, 116, 1), (132, 122), (160, 94), (166, 64, 1), (196, 82),
                (236, 74), (262, 46, 1), (276, 74), (318, 80), (352, 66, 1), (356, 96), (384, 122), (418, 120, 1), (408, 152), (416, 188), (440, 208, 1), (416, 228), (408, 262), (396, 292, 1),
                (388, 252), (376, 210, 1), (350, 220), (326, 212, 1), (322, 190), (308, 176, 1), (298, 206), (268, 228, 1), (262, 204), (246, 182, 1), (238, 208), (206, 226, 1),
                (202, 204), (190, 188, 1), (176, 208), (144, 218, 1), (130, 246)],
               [([(308, 176), (300, 146), (280, 120)], 6), ([(246, 182), (246, 148), (264, 116)], 6), ([(190, 188), (192, 152), (214, 122)], 6), ([(374, 208), (370, 170), (350, 134)], 6),
                ([(120, 238), (124, 204), (138, 178)], 6)]),
    "points": ([(114, 296, 1), (104, 262), (96, 226), (70, 208, 1), (95, 186), (103, 150), (94, 116, 1), (130, 120), (158, 92), (166, 58, 1), (198, 80),
                (238, 72), (268, 40, 1), (280, 73), (320, 79), (358, 62, 1), (358, 95), (386, 122), (422, 118, 1), (409, 152), (417, 188), (444, 212, 1), (416, 228), (408, 262), (398, 296, 1),
                (388, 256), (384, 224), (368, 262, 1), (362, 222), (344, 194, 1), (340, 208), (326, 226, 1), (318, 198), (302, 168, 1), (302, 214), (272, 270, 1), (268, 224), (254, 188, 1),
                (246, 216), (222, 234, 1), (222, 206), (208, 180, 1), (200, 206), (174, 226, 1), (174, 206), (164, 192, 1), (158, 232), (138, 266, 1), (130, 248)],
               [([(302, 168), (294, 138), (272, 112)], 5), ([(254, 188), (254, 150), (272, 116)], 5), ([(208, 180), (210, 146), (234, 116)], 5), ([(164, 192), (170, 156), (194, 126)], 5),
                ([(344, 194), (340, 156), (318, 124)], 5), ([(384, 224), (384, 190), (372, 156)], 5), ([(118, 240), (120, 206), (134, 174)], 5), ([(240, 206), (238, 180), (240, 160)], 4)]),
    "up": ([(116, 292, 1), (104, 262), (98, 222), (76, 196, 1), (98, 180), (102, 144), (90, 104, 1), (128, 114), (146, 84), (146, 46, 1), (186, 70), (214, 54), (224, 20, 1), (254, 52),
            (290, 46), (318, 22, 1), (324, 62), (350, 74), (388, 56, 1), (382, 100), (404, 124), (432, 124, 1), (412, 154), (416, 188), (438, 206, 1), (414, 228), (406, 262), (396, 292, 1),
            (390, 250), (380, 208), (352, 178), (310, 166), (268, 184, 1), (226, 166), (170, 172), (136, 204), (124, 250)],
           [([(268, 182), (272, 140), (258, 100)], 6), ([(222, 168), (210, 130), (186, 106)], 6), ([(314, 168), (328, 132), (326, 100)], 6), ([(166, 174), (148, 154), (130, 144)], 6), ([(356, 180), (376, 158), (388, 140)], 6)]),
}


def horns(colour, grow=1.3, rise=46):
    drawn = Image.open(ASSETS / "horns/1.png").convert("RGBA")
    size = round(CELL * grow)
    big = milim.coloured(colour, drawn.getchannel("A")).resize((size, size), Image.LANCZOS)
    out = Image.new("RGBA", (CELL, CELL))
    out.paste(big, ((CELL - size) // 2, -round(96 * grow) + 96 - rise))
    return out


def skin(jaw="pointed"):
    """His head without hair: ears and face."""
    image = blank()
    for points, line in ((EAR, EAR_LINE), (flip(EAR), flip(EAR_LINE))):
        fill(image, points, SKIN)
        stroke(image, line, 6, SKIN_LINE, 0.6, 0.5)
    fill(image, SKULL + JAWS[jaw], SKIN)
    return down(image)


def hair(look, kind):
    """(colour, lines)"""
    colour, drawn = blank(), blank()
    fill(colour, CUTS[kind][0], LOOKS[look][0])
    for points, width in CUTS[kind][1]:
        stroke(drawn, points, width, LOOKS[look][1], 0.9, 0.2, 0.2)
    return down(colour), down(drawn)


# ---- eyes: plain dark ovals, as simple as Milim's but smaller, under heavy brows --------------
LEFT, RIGHT, LEVEL = 192, 320, 280


def eye(image, side, lid=0.0, size=1.0, look=(0, 0), slant=0.0, shine=SHINE):
    """`lid` is how far the flat upper lid is down, `slant` how much it falls to the nose, `look` where he looks."""
    x0, sign = (LEFT, -1) if side == "left" else (RIGHT, 1)
    x, y, wide, tall = x0 + look[0], LEVEL + look[1], 17 * size, 24 * size
    drawn = blank()
    fill(drawn, [(x, y - tall), (x + wide * .76, y - tall * .66), (x + wide, y + 1), (x + wide * .7, y + tall * .7),
                 (x - 1, y + tall), (x - wide * .74, y + tall * .68), (x - wide, y - 2), (x - wide * .72, y - tall * .7)], INK)
    top = y - tall + 2 * tall * lid
    if shine:
        at = max(y - tall * .4, top + 10) if lid else y - tall * .4
        ImageDraw.Draw(drawn).ellipse([K * (x - 9), K * (at - 6), K * (x - 1), K * (at + 5)], fill=(*shine, 255))
    if lid:
        edge = [(x + sign * (wide + 3), top - 1 - 6 * slant), (x - sign * (wide + 3), top + 1 + 6 * slant)]
        pixels = np.asarray(drawn).copy()
        rows, columns = np.indices(pixels.shape[:2]) / K
        pixels[..., 3] = np.where(rows < np.interp(columns, *zip(*sorted(edge))), 0, pixels[..., 3])
        drawn = Image.fromarray(pixels)
    image.alpha_composite(drawn)


def shut(image, side, smile=False):
    x0, sign = (LEFT, -1) if side == "left" else (RIGHT, 1)
    bow = -14 if smile else 13
    stroke(image, [(x0 + sign * 26, LEVEL + (8 if smile else -2)), (x0, LEVEL + bow), (x0 - sign * 25, LEVEL + (8 if smile else -1))], 10, INK, 0.6, 0.6)


def brow(image, side, rise=0, slant=0.15):
    """A heavy, nearly straight stroke; `rise` lifts it, `slant` drops the end by the nose."""
    x0, sign = (LEFT, -1) if side == "left" else (RIGHT, 1)
    y = 244 - rise
    stroke(image, [(x0 - sign * 27, y + 1 + 11 * slant), (x0 + sign * 4, y - 3), (x0 + sign * 32, y + 3 - 8 * slant)], 17, INK, 0.75, 0.3, 0.25)


def eyes(shine=SHINE, **how):
    """One picture of both eyes, one of the brows."""
    drawn, lines = blank(), blank()
    for side in ("left", "right"):
        this = {**{k: v for k, v in how.items() if k not in ("left", "right")}, **how.get(side, {})}
        kind, rise, lean = this.pop("kind", "eye"), this.pop("rise", 0), this.pop("brow", 0.15)
        if kind == "eye":
            eye(drawn, side, shine=shine, **this)
        else:
            shut(drawn, side, kind == "smile")
        brow(lines, side, rise, lean)
    return down(drawn), down(lines)


# ---- mouths: his own where he drew one ------------------------------------------------------
def his(path, top=300, bold=0.8, size=1.0, at=(256, 342), turn=0):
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
    "calm": (dict(lid=.22, right=dict(rise=5)), "smile"),
    "raised brow": (dict(left=dict(lid=.3, rise=-3), right=dict(lid=.05, rise=22, brow=-.1)), "smile"),
    "listening": (dict(rise=7, brow=0), "smile"),
    "thinking": (dict(look=(5, -6), left=dict(rise=2), right=dict(rise=18, brow=0)), "flat"),
    "knowing": (dict(lid=.4, left=dict(rise=-5, brow=.3), right=dict(rise=8)), "knowing"),
    "pleased": (dict(kind="smile", rise=5, brow=0), "smile"),
    "wink": (dict(left=dict(kind="smile", rise=-2), right=dict(lid=.1, rise=16, brow=0)), "knowing"),
    "asleep": (dict(kind="shut", rise=-2, brow=0), "smile"),
    "doubting": (dict(lid=.35, look=(-6, 0), left=dict(rise=16, brow=0), right=dict(rise=-7, brow=.5)), "doubt"),
    "displeased": (dict(lid=.3, slant=.9, rise=-7, brow=1), "flat"),
    "regret": (dict(look=(0, 3), rise=4, brow=-.9), "down"),
    "surprised": (dict(size=1.15, rise=20, brow=-.1), "small"),
}


def head(look="charcoal", kind="points", jaw="pointed", horn=True):
    """(everything behind the features, everything in front of them)"""
    front = Image.new("RGBA", (CELL, CELL))
    for image in hair(look, kind):
        front.alpha_composite(image)
    if horn:
        front.alpha_composite(horns(LOOKS[look][2] if horn is True else horn))
    return skin(jaw), front


def whole(face, look="charcoal", kind="points", jaw="pointed", horn=True, state=(127, 179, 212), mouth=None, shine=SHINE, shared={}):
    """The face as the orb lays it: haze, rim, head, eyes, mouth, hair, brows."""
    key = look, kind, jaw, horn
    if key not in shared:
        behind, front = head(*key)
        shared[key] = behind, front, milim.glow(behind, front)
    behind, front, (rim, haze, _) = shared[key]
    how, said = FACES[face]
    drawn, brows = eyes(shine, **how)
    pad = (milim.GLOW - CELL) // 2
    out = Image.new("RGBA", (milim.GLOW, milim.GLOW))
    for mask in (haze, rim):
        out.alpha_composite(milim.coloured(state, mask.getchannel("A")))
    for image in (behind, drawn, mouth or MOUTHS[said](), front, brows):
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


def sheet(path, look="charcoal", kind="points", jaw="pointed"):
    """A new OpenRaster sheet: the head large, then every face once. What another face already shows is locked."""
    import io
    import zipfile
    from PIL import ImageFont

    path = Path(path)
    if path.exists():
        sys.exit(f"{path} exists: never written over")
    empty = lambda: Image.new("RGBA", (SHEET, SHEET))
    names = ["add-ons", "eyebrows", "eyes", "mouths", "horns", "hair lines", "hair colour", "same mouth again", "hair and horns", "face",
             "labels", "lines", "paper"]
    open_ones = {"add-ons", "eyebrows", "eyes", "mouths", "hair lines", "hair colour"}
    made = {name: empty() for name in names}
    colour, lines = at_double(lambda: hair(look, kind))
    for name, image in {"hair colour": colour, "hair lines": lines, "face": at_double(lambda: skin(jaw)),
                        "horns": horns(LOOKS[look][2]).resize((BIG, BIG), Image.LANCZOS)}.items():
        made[name].paste(image, (0, 0))
    _, front = head(look, kind, jaw)
    spots = [(x, y) for y in range(4) for x in range(4) if x > 1 or y > 1]
    font = ImageFont.load_default(30)
    write, rule = ImageDraw.Draw(made["labels"]), ImageDraw.Draw(made["lines"])
    made["paper"].paste((244, 242, 240, 255), (0, 0, SHEET, SHEET))
    write.text((24, 18), "hair", fill=(90, 90, 100, 255), font=font)
    rule.rectangle([0, 0, BIG, BIG], outline=(190, 190, 196, 255), width=2)
    used = set()
    for (x, y), (face, (how, said)) in zip(spots, FACES.items()):
        spot = (x * CELL, y * CELL)
        drawn, brows = eyes(**how)
        made["eyes"].paste(drawn, spot)
        made["eyebrows"].paste(brows, spot)
        made["same mouth again" if said in used else "mouths"].paste(MOUTHS[said](), spot)
        used.add(said)
        made["face"].paste(skin(jaw), spot)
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
