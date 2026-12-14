#!/usr/bin/env python3
"""Diablo's own head, drawn as strokes: the sheet Marcus's own drawing of him takes over.

    diablo_draw.py <new.ora>

writes a 2048 px OpenRaster sheet of 4 by 4 cells: his hair and horns large over the first four, then
the twelve FACES, one layer per part and the parts that repeat locked. It never writes over a file.
diablo.py cuts the sheet, drawn on or not, into the pictures his orb lays over each other."""
import io
import sys
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

CELL, K = 512, 4
SKIN, INK, GOLD = (248, 233, 228), (36, 26, 42), (246, 190, 66)
HAIR, LIGHT = (48, 45, 61), (66, 62, 84)
BEHIND, BEHIND_LIGHT, EDGE = (30, 28, 40), (38, 35, 50), (20, 18, 27)
SKIN_LINE = (214, 176, 170)
BONE = (236, 227, 210)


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


# ---- the head ------------------------------------------------------------------------------------
FACE = [(398, 240), (380, 170), (320, 120), (256, 106), (192, 120), (132, 170), (114, 240), (117, 292), (134, 338), (172, 380), (218, 410), (256, 424),
        (294, 410), (340, 380), (378, 338), (395, 292)]
EAR = [(120, 252), (98, 244), (84, 260), (88, 290), (102, 312), (122, 312)]
EAR_LINE = [(106, 262), (98, 272), (104, 292)]
CAP = [(112, 268, 1), (98, 214), (103, 160), (134, 110), (188, 78), (256, 66), (326, 76), (382, 110), (412, 160), (416, 214), (402, 268, 1),
       (392, 226), (370, 194), (320, 176), (256, 170), (192, 178), (146, 200), (124, 232)]
NAPE = [([(138, 250), (104, 300), (104, 344), (78, 378)], 54), ([(170, 280), (134, 340), (140, 376), (124, 410)], 50),
        ([(374, 250), (410, 300), (404, 340), (430, 372)], 54), ([(342, 280), (378, 340), (370, 380), (392, 404)], 50)]
# The front, lock by lock, the last on top: each is the middle line from root to tip, and its width. They all
# leave from one place and run one way, which is what keeps it from being a bowl.
LOCKS = [
    ([(300, 116), (276, 66), (236, 50), (178, 70)], 60), ([(272, 110), (304, 70), (334, 62), (366, 84)], 46),
    ([(160, 110), (104, 140), (74, 170), (30, 168)], 56), ([(130, 170), (90, 208), (66, 240), (26, 246)], 54), ([(118, 226), (96, 280), (78, 308), (44, 322)], 50),
    ([(352, 110), (408, 140), (440, 166), (482, 160)], 56), ([(382, 170), (424, 208), (446, 236), (486, 238)], 54), ([(394, 226), (416, 276), (436, 306), (466, 314)], 50),
    ([(206, 84), (134, 130), (122, 200), (140, 282)], 60), ([(310, 84), (382, 130), (392, 200), (378, 286)], 60),
    ([(232, 78), (170, 130), (160, 194), (186, 254)], 60), ([(290, 78), (346, 130), (350, 190), (326, 248)], 60), ([(258, 74), (232, 136), (232, 212), (268, 298)], 74)]
# The right horn's middle line and its width at the root; the left one is its mirror.
HORN, HORN_WIDE = [(344, 132), (396, 92), (422, 48), (408, 2)], 64


def ribbon(middle, half):
    """The shape `half` wide on each side of a middle line; `half` takes how far along, 0 to 1."""
    line = curve(middle, steps=30)
    n = np.gradient(line, axis=0)
    n = np.stack([-n[:, 1], n[:, 0]], 1) / np.maximum(np.hypot(*n.T), 1e-6)[:, None]
    wide = half(np.linspace(0, 1, len(line)))[:, None]
    return line, [tuple(q * K) for q in np.vstack([line + n * wide, (line - n * wide)[::-1]])]


def horns():
    """Grown from under the hair, so the root never shows."""
    image = blank()
    for middle in (HORN, flip(HORN)):
        ImageDraw.Draw(image).polygon(ribbon(middle, lambda along: HORN_WIDE / 2 * (1 - along ** 1.5))[1], fill=(*BONE, 255))
    return down(image)


def skin():
    image = blank()
    for points, line in ((EAR, EAR_LINE), (flip(EAR), flip(EAR_LINE))):
        fill(image, points, SKIN)
        stroke(image, line, 6, SKIN_LINE, 0.6, 0.5)
    fill(image, FACE, SKIN)
    return down(image)


def lock(image, middle, wide, colour):
    """One lock of hair: two curves that leave a root together, swell and meet in a point, with a thin dark edge."""
    def body(along):
        return np.interp(along, [0, .18, .45, .7, 1], [.25, .72, 1, .74, 0]) * wide / 2

    ImageDraw.Draw(image).polygon(ribbon(middle, lambda along: body(along) + 2.2 * np.minimum(1, along * 4))[1], fill=(*EDGE, 255))
    line, shape = ribbon(middle, body)
    ImageDraw.Draw(image).polygon(shape, fill=(*colour, 255))
    return line


def nape():
    image = blank()
    for i, (middle, wide) in enumerate(NAPE):
        lock(image, middle, wide, (BEHIND, BEHIND_LIGHT)[i % 2])
    return down(image)


def hair():
    """(the hair, the shine on it)"""
    drawn, shine = blank(), blank()
    fill(drawn, CAP, HAIR)
    for middle, wide in LOCKS:
        line = lock(drawn, middle, wide, HAIR)
        if wide >= 54:
            a, b = int(len(line) * .34), int(len(line) * .6)
            stroke(shine, [tuple(line[a]), tuple(line[(a + b) // 2]), tuple(line[b])], wide * .2, LIGHT, 0.1, 0.1)
    return down(drawn), down(shine)


# ---- eyes: tall dark ovals cut flat by a lid, as Marcus drew Milim's proud ones ----------------
LEFT, RIGHT, LEVEL = 192, 320, 276


def eye(image, side, lid=0.42, look=0, lean=0.35):
    """`lid` is how far the lid is down, `look` where it looks, `lean` how much the lid drops to the nose."""
    x0, sign = (LEFT, -1) if side == "left" else (RIGHT, 1)
    x, y, wide, tall = x0 + look, LEVEL, 20, 29
    top = y - tall + 2 * tall * lid
    edge = [(x + sign * (wide + 2), top - 5 * lean), (x - sign * (wide + 2), top + 5 * lean)]
    drawn = blank()
    fill(drawn, [(x, y - tall), (x + wide * .76, y - tall * .66), (x + wide, y + 1), (x + wide * .7, y + tall * .7),
                 (x - 1, y + tall), (x - wide * .74, y + tall * .68), (x - wide, y - 2), (x - wide * .72, y - tall * .7)], INK)
    at = max(y - 3, top + 14)
    ImageDraw.Draw(drawn).ellipse([K * (x - 10), K * (at - 5.5), K * (x - 1), K * (at + 5.5)], fill=(*GOLD, 255))
    pixels = np.asarray(drawn).copy()
    rows, columns = np.indices(pixels.shape[:2]) / K
    pixels[..., 3] = np.where(rows < np.interp(columns, *zip(*sorted(edge))), 0, pixels[..., 3])
    image.alpha_composite(Image.fromarray(pixels))
    stroke(image, edge, 8, INK, 0.8, 0.8)


def shut(image, side, bow=9):
    x0, sign = (LEFT, -1) if side == "left" else (RIGHT, 1)
    stroke(image, [(x0 + sign * 23, LEVEL + 4), (x0, LEVEL + 4 + bow), (x0 - sign * 23, LEVEL + 4)], 9, INK, 0.7, 0.7)


def brow(image, side, rise=0, slant=0.5):
    """A straight stroke close over the eye; `rise` lifts it, `slant` drops the end by the nose."""
    x0, sign = (LEFT, -1) if side == "left" else (RIGHT, 1)
    y = 246 - rise
    stroke(image, [(x0 - sign * 24, y + 9 * slant), (x0 + sign * 6, y - 2 * slant), (x0 + sign * 30, y - 5 * slant + 1)], 11, INK, 0.8, 0.3, 0.3)


def eyes(**how):
    """One picture of both eyes, one of the brows."""
    drawn, lines = blank(), blank()
    for side in ("left", "right"):
        this = {**{k: v for k, v in how.items() if k not in ("left", "right")}, **how.get(side, {})}
        closed, rise, slant = this.pop("closed", None), this.pop("rise", 0), this.pop("brow", 0.7)
        if closed is None:
            eye(drawn, side, **this)
        else:
            shut(drawn, side, closed)
        brow(lines, side, rise, slant)
    return down(drawn), down(lines)


# ---- mouths -----------------------------------------------------------------------------------
def lined(*strokes):
    image = blank()
    for points, width in strokes:
        stroke(image, points, width, INK, 0.35, 0.3)
    return down(image)


# Small and thin, all close to each other: he gives nothing away.
MOUTHS = {
    "hint": lambda: lined(([(228, 358), (254, 360), (278, 355), (292, 347)], 7.5)),
    "both": lambda: lined(([(220, 351), (238, 358), (262, 359), (284, 355), (296, 348)], 7.5)),
    "even": lambda: lined(([(230, 357), (256, 356), (284, 357)], 7.5)),
    "thin": lambda: lined(([(236, 359), (258, 355), (282, 359)], 7.5)),
    "parted": lambda: lined(([(228, 355), (254, 361), (276, 358), (292, 348)], 13)),
}
FACES = {
    "calm": (dict(right=dict(rise=3)), "hint"),
    "raised brow": (dict(left=dict(lid=.48, rise=-3), right=dict(rise=17, brow=.1, lid=.34)), "hint"),
    "listening": (dict(lid=.28, rise=5, brow=.3), "hint"),
    "thinking": (dict(look=7, lid=.4, right=dict(rise=9, brow=.3)), "even"),
    "knowing": (dict(lid=.54, rise=-4, right=dict(rise=2)), "both"),
    "amused": (dict(closed=-9, rise=3, brow=.2), "both"),
    "interested": (dict(lid=.3, rise=3, right=dict(rise=12, brow=.2)), "parted"),
    "eyes closed": (dict(closed=9, rise=0, brow=.3), "hint"),
    "doubting": (dict(look=-7, lid=.48, left=dict(rise=11, brow=.2), right=dict(rise=-5, brow=.8)), "even"),
    "displeased": (dict(lid=.46, lean=.9, rise=-6, brow=1.2), "even"),
    "regret": (dict(closed=9, rise=3, brow=-.5), "thin"),
    "surprised": (dict(lid=.14, rise=15, brow=.1), "even"),
}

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


def sheet(path):
    """A new OpenRaster sheet: the head large, then every face once. What another face already shows is locked."""
    path = Path(path)
    if path.exists():
        sys.exit(f"{path} exists: never written over")
    empty = lambda: Image.new("RGBA", (SHEET, SHEET))
    names = ["add-ons", "eyebrows", "eyes", "mouths", "hair shine", "hair", "same mouth again", "hair again", "face", "horns", "hair behind", "horns and hair behind",
             "labels", "lines", "paper"]
    open_ones = {"add-ons", "eyebrows", "eyes", "mouths", "hair shine", "hair", "horns", "hair behind"}
    made = {name: empty() for name in names}
    shape, lines = at_double(hair)
    for name, image in {"hair": shape, "hair shine": lines, "face": at_double(skin), "horns": at_double(horns), "hair behind": at_double(nape)}.items():
        made[name].paste(image, (0, 0))
    front, shine = hair()
    front.alpha_composite(shine)
    rest = nape()
    rest.alpha_composite(horns())
    spots = [(x, y) for y in range(4) for x in range(4) if x > 1 or y > 1]
    font = ImageFont.load_default(30)
    write, rule = ImageDraw.Draw(made["labels"]), ImageDraw.Draw(made["lines"])
    made["paper"].paste((244, 242, 240, 255), (0, 0, SHEET, SHEET))
    write.text((24, BIG - 50), "hair and horns", fill=(90, 90, 100, 255), font=font)
    rule.rectangle([0, 0, BIG, BIG], outline=(190, 190, 196, 255), width=2)
    used = set()
    for (x, y), (face, (how, said)) in zip(spots, FACES.items()):
        spot = (x * CELL, y * CELL)
        drawn, brows = eyes(**how)
        made["eyes"].paste(drawn, spot)
        made["eyebrows"].paste(brows, spot)
        made["same mouth again" if said in used else "mouths"].paste(MOUTHS[said](), spot)
        used.add(said)
        made["face"].paste(skin(), spot)
        made["horns and hair behind"].paste(rest, spot)
        made["hair again"].paste(front, spot)
        write.text((spot[0] + 20, spot[1] + CELL - 50), face, fill=(90, 90, 100, 255), font=font)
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


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sheet(sys.argv[1])
