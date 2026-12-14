"""Diablo's own head, drawn: hair, horns, skin, eyes and mouth as strokes."""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).parent))
import milim

CELL, K = 512, 4
ASSETS = Path(__file__).resolve().parents[3] / "assets/faces"
SKIN, INK, SHINE, GOLD = (248, 233, 228), (36, 26, 42), (255, 255, 255), (246, 190, 66)
HAIR, STRAND = (44, 41, 56), (98, 92, 122)
BONE, COAL, BLOOD = (236, 227, 210), (84, 72, 112), (142, 28, 44)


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
FACE = [(398, 240), (380, 170), (320, 120), (256, 106), (192, 120), (132, 170), (114, 240), (117, 292), (134, 338), (172, 380), (218, 410), (256, 424),
        (294, 410), (340, 380), (378, 338), (395, 292)]
# Hair that lies back in layers and ends in points, short enough to leave the jaw free.
SLEEK = [(126, 322, 1), (112, 298), (106, 280), (74, 288, 1), (90, 258), (90, 236), (58, 230, 1), (84, 202), (94, 170), (116, 134), (152, 104), (204, 86), (238, 84), (250, 92, 1),
         (270, 80), (316, 84), (362, 104), (398, 136), (420, 172), (430, 204), (456, 232, 1), (422, 238), (422, 260), (438, 290, 1), (406, 282), (400, 298), (386, 322, 1),
         (388, 280), (384, 250), (374, 222, 1), (366, 234), (352, 250, 1), (350, 218), (338, 190, 1), (332, 212), (314, 232, 1), (312, 198), (300, 168, 1),
         (298, 222), (262, 286, 1), (264, 228), (250, 184, 1), (242, 212), (216, 234, 1), (216, 204), (202, 178, 1), (192, 206), (160, 232, 1), (162, 206), (154, 192, 1),
         (148, 230), (132, 266, 1), (126, 250), (122, 286)]
LINES = [([(300, 168), (292, 132), (268, 104)], 5), ([(250, 184), (246, 142), (250, 106)], 5), ([(202, 178), (200, 140), (218, 108)], 5), ([(154, 192), (156, 154), (180, 122)], 5),
         ([(338, 190), (332, 148), (302, 110)], 5), ([(374, 222), (374, 176), (348, 132)], 5), ([(106, 280), (110, 244), (106, 212)], 5), ([(406, 282), (404, 248), (410, 214)], 5),
         ([(122, 212), (126, 180), (142, 152)], 4), ([(396, 206), (394, 176), (380, 152)], 4)]
# The right horn's middle line and its width at the root; the left one is its mirror.
HORNS = {
    "upright": ([(336, 132), (382, 92), (404, 48), (388, 4)], 62),
    "swept": ([(338, 138), (392, 88), (440, 54), (486, 50)], 62),
    "curled": ([(336, 136), (382, 62), (450, 62), (474, 122), (448, 172), (470, 200)], 62),
    "blades": ([(330, 138), (368, 86), (402, 42), (440, 6)], 54),
}

def horns(kind, colour):
    """Grown from under the hair, so the root never shows."""
    image = blank()
    if kind in HORNS:
        middle, wide = HORNS[kind]
        for points in (middle, flip(middle)):
            line = curve(points, steps=30)
            along = np.linspace(0, 1, len(line))
            n = np.gradient(line, axis=0)
            n = np.stack([-n[:, 1], n[:, 0]], 1) / np.maximum(np.hypot(*n.T), 1e-6)[:, None]
            half = (wide / 2 * (1 - along ** 1.5))[:, None]
            ImageDraw.Draw(image).polygon([tuple(q * K) for q in np.vstack([line + n * half, (line - n * half)[::-1]])], fill=(*colour, 255))
    return down(image)


def skin():
    image = blank()
    fill(image, FACE, SKIN)
    return down(image)


def hair():
    """(colour, lines)"""
    colour, drawn = blank(), blank()
    fill(colour, SLEEK, HAIR)
    for points, width in LINES:
        stroke(drawn, points, width, STRAND, 0.9, 0.15, 0.2)
    return down(colour), down(drawn)


# ---- eyes: a straight heavy lid with the eye hanging under it, never round and open ------------
LEFT, RIGHT, LEVEL = 190, 322, 284


def eye(image, side, show=11, look=0, tilt=1.0, glint=SHINE):
    """`show` is how far the eye hangs below the lid, `look` where it looks, `tilt` how much the lid falls to the nose."""
    x0, sign = (LEFT, -1) if side == "left" else (RIGHT, 1)
    edge = [(x0 + sign * 31, LEVEL - 7 * tilt), (x0 + sign * 8, LEVEL - 3 * tilt), (x0 - sign * 27, LEVEL + 6 * tilt)]
    drawn = blank()
    draw = ImageDraw.Draw(drawn)
    x, y, wide, tall = x0 + look + sign * 1, LEVEL, 19, show + 8
    draw.ellipse([K * (x - wide), K * (y - tall), K * (x + wide), K * (y + tall)], fill=(*INK, 255))
    if glint:
        gx, gy = x - 5, y + 5 + show * .18
        draw.ellipse([K * (gx - 4.5), K * (gy - 4), K * (gx + 4.5), K * (gy + 4)], fill=(*glint, 255))
    pixels = np.asarray(drawn).copy()
    rows, columns = np.indices(pixels.shape[:2]) / K
    pixels[..., 3] = np.where(rows < np.interp(columns, *zip(*sorted(edge))), 0, pixels[..., 3])
    image.alpha_composite(Image.fromarray(pixels))
    stroke(image, edge, 9, INK, 0.55, 0.45, 0.45)


def shut(image, side, bow=7):
    x0, sign = (LEFT, -1) if side == "left" else (RIGHT, 1)
    stroke(image, [(x0 + sign * 31, LEVEL - 5), (x0 + sign * 4, LEVEL + bow), (x0 - sign * 27, LEVEL + 5)], 9, INK, 0.55, 0.45)


def brow(image, side, rise=0, slant=0.5):
    """A thin straight blade; `rise` lifts it, `slant` drops the end by the nose."""
    x0, sign = (LEFT, -1) if side == "left" else (RIGHT, 1)
    y = 256 - rise
    stroke(image, [(x0 - sign * 26, y + 9 * slant), (x0 + sign * 8, y - 3 * slant - 1), (x0 + sign * 34, y - 6 * slant + 2)], 10, INK, 0.75, 0.15, 0.3)


def eyes(glint=SHINE, **how):
    """One picture of both eyes, one of the brows."""
    drawn, lines = blank(), blank()
    for side in ("left", "right"):
        this = {**{k: v for k, v in how.items() if k not in ("left", "right")}, **how.get(side, {})}
        closed, rise, slant = this.pop("closed", None), this.pop("rise", 0), this.pop("brow", 0.5)
        if closed is None:
            eye(drawn, side, glint=glint, **this)
        else:
            shut(drawn, side, closed)
        brow(lines, side, rise, slant)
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
    "raised brow": (dict(left=dict(rise=-3, brow=.7), right=dict(rise=17, brow=.1, show=13)), "hint"),
    "listening": (dict(show=16, rise=3, brow=.35), "hint"),
    "thinking": (dict(look=8, show=9, left=dict(rise=-3), right=dict(rise=8)), "even"),
    "knowing": (dict(show=7, rise=-3, right=dict(rise=3)), "both"),
    "amused": (dict(closed=-5, rise=2, brow=.2), "both"),
    "interested": (dict(show=15, rise=5, brow=.5, look=-3), "parted"),
    "eyes closed": (dict(closed=8, rise=-2, brow=.3), "hint"),
    "doubting": (dict(look=-8, show=8, left=dict(rise=11, brow=.2), right=dict(rise=-5, brow=.9)), "even"),
    "displeased": (dict(show=9, rise=-8, brow=1.25, tilt=1.5), "even"),
    "regret": (dict(closed=8, rise=3, brow=-.5), "thin"),
    "surprised": (dict(show=20, rise=15, brow=.1, tilt=.4), "even"),
}
BEST = dict(horn="upright", colour=BONE, glint=GOLD)


def head(horn, colour):
    """(everything behind the features, everything in front of them)"""
    behind = horns(horn, colour)
    behind.alpha_composite(skin())
    shape, lines = hair()
    shape.alpha_composite(lines)
    return behind, shape


def whole(face, horn=BEST["horn"], colour=BEST["colour"], glint=BEST["glint"], state=(127, 179, 212), mouth=None, shared={}):
    """The face as the orb lays it: haze, rim, head, eyes, mouth, hair, brows."""
    key = horn, colour
    if key not in shared:
        behind, front = head(*key)
        shared[key] = behind, front, milim.glow(behind, front)
    behind, front, (rim, haze, _) = shared[key]
    how, said = FACES[face]
    drawn, brows = eyes(glint, **how)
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


def sheet(path, horn=BEST["horn"], colour=BEST["colour"], glint=BEST["glint"]):
    """A new OpenRaster sheet: the head large, then every face once. What another face already shows is locked."""
    import io
    import zipfile
    from PIL import ImageFont

    path = Path(path)
    if path.exists():
        sys.exit(f"{path} exists: never written over")
    empty = lambda: Image.new("RGBA", (SHEET, SHEET))
    names = ["add-ons", "eyebrows", "eyes", "mouths", "hair lines", "hair colour", "same mouth again", "hair", "face", "horns", "horns again",
             "labels", "lines", "paper"]
    open_ones = {"add-ons", "eyebrows", "eyes", "mouths", "hair lines", "hair colour", "horns"}
    made = {name: empty() for name in names}
    shape, lines = at_double(hair)
    for name, image in {"hair colour": shape, "hair lines": lines, "face": at_double(skin), "horns": at_double(lambda: horns(horn, colour))}.items():
        made[name].paste(image, (0, 0))
    _, front = head(horn, colour)
    spots = [(x, y) for y in range(4) for x in range(4) if x > 1 or y > 1]
    font = ImageFont.load_default(30)
    write, rule = ImageDraw.Draw(made["labels"]), ImageDraw.Draw(made["lines"])
    made["paper"].paste((244, 242, 240, 255), (0, 0, SHEET, SHEET))
    write.text((24, BIG - 50), "hair and horns", fill=(90, 90, 100, 255), font=font)
    rule.rectangle([0, 0, BIG, BIG], outline=(190, 190, 196, 255), width=2)
    used = set()
    for (x, y), (face, (how, said)) in zip(spots, FACES.items()):
        spot = (x * CELL, y * CELL)
        drawn, brows = eyes(glint, **how)
        made["eyes"].paste(drawn, spot)
        made["eyebrows"].paste(brows, spot)
        made["same mouth again" if said in used else "mouths"].paste(MOUTHS[said](), spot)
        used.add(said)
        made["face"].paste(skin(), spot)
        made["horns again"].paste(horns(horn, colour), spot)
        made["hair"].paste(front, spot)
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
    return merged


if __name__ == "__main__":
    sheet(*sys.argv[1:])
