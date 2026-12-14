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
HAIR, LIGHT, SHAVED = (48, 45, 61), (66, 62, 84), (86, 80, 102)
BEHIND, BEHIND_LIGHT, EDGE = (30, 28, 40), (38, 35, 50), (20, 18, 27)
SKIN_LINE = (214, 176, 170)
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
EAR = [(120, 252), (98, 244), (84, 260), (88, 290), (102, 312), (122, 312)]
EAR_LINE = [(106, 262), (98, 272), (104, 292)]
CAP = [(112, 268, 1), (98, 214), (103, 160), (134, 110), (188, 78), (256, 66), (326, 76), (382, 110), (412, 160), (416, 214), (402, 268, 1),
       (392, 226), (370, 194), (320, 176), (256, 170), (192, 178), (146, 200), (124, 232)]
PEAK = CAP[:11] + [(394, 226), (368, 190), (320, 168), (284, 170), (256, 192, 1), (228, 170), (192, 168), (146, 192), (120, 230)]
NAPE = [([(138, 250), (104, 300), (104, 344), (78, 378)], 54), ([(170, 280), (134, 340), (140, 376), (124, 410)], 50),
        ([(374, 250), (410, 300), (404, 340), (430, 372)], 54), ([(342, 280), (378, 340), (370, 380), (392, 404)], 50)]
# The front, lock by lock, the last on top: each is the middle line from root to tip, and its width. They all
# leave from one place and run one way, which is what keeps it from being a bowl.
HAIRS = {
    "swept": (CAP, NAPE, [
        ([(322, 104), (292, 64), (244, 58), (184, 96)], 52), ([(312, 100), (344, 74), (374, 80), (402, 112)], 40),
        ([(150, 130), (104, 178), (84, 214), (46, 224)], 44), ([(120, 190), (96, 244), (82, 276), (54, 296)], 40),
        ([(376, 124), (420, 172), (436, 208), (470, 216)], 44), ([(398, 186), (416, 240), (430, 274), (456, 288)], 38),
        ([(262, 80), (158, 112), (112, 190), (118, 296)], 62), ([(322, 82), (386, 112), (408, 190), (394, 294)], 58),
        ([(276, 78), (194, 124), (146, 188), (154, 258)], 60), ([(318, 84), (364, 130), (380, 180), (374, 232)], 40),
        ([(290, 78), (226, 130), (188, 184), (204, 242)], 56), ([(306, 80), (262, 136), (226, 200), (252, 288)], 66), ([(314, 84), (294, 134), (272, 178), (292, 226)], 36)]),
    "wild": (CAP, NAPE, [
        ([(300, 116), (276, 66), (236, 50), (178, 70)], 60), ([(272, 110), (304, 70), (334, 62), (366, 84)], 46),
        ([(160, 110), (104, 140), (74, 170), (30, 168)], 56), ([(130, 170), (90, 208), (66, 240), (26, 246)], 54), ([(118, 226), (96, 280), (78, 308), (44, 322)], 50),
        ([(352, 110), (408, 140), (440, 166), (482, 160)], 56), ([(382, 170), (424, 208), (446, 236), (486, 238)], 54), ([(394, 226), (416, 276), (436, 306), (466, 314)], 50),
        ([(206, 84), (134, 130), (122, 200), (140, 282)], 60), ([(310, 84), (382, 130), (392, 200), (378, 286)], 60),
        ([(232, 78), (170, 130), (160, 194), (186, 254)], 60), ([(290, 78), (346, 130), (350, 190), (326, 248)], 60), ([(258, 74), (232, 136), (232, 212), (268, 298)], 74)]),
    "back": (PEAK, NAPE, [
        ([(150, 190), (112, 176), (82, 186), (48, 214)], 46), ([(362, 190), (400, 176), (430, 186), (464, 214)], 46),
        ([(134, 222), (106, 226), (84, 244), (58, 278)], 40), ([(378, 222), (406, 226), (428, 244), (454, 278)], 40),
        ([(140, 184), (126, 154), (136, 122), (176, 88)], 44), ([(166, 168), (156, 136), (172, 104), (216, 74)], 46), ([(202, 154), (196, 124), (212, 92), (258, 62)], 48),
        ([(372, 180), (388, 154), (380, 120), (346, 88)], 44), ([(344, 164), (362, 136), (350, 102), (310, 74)], 46), ([(308, 152), (324, 124), (312, 92), (268, 62)], 48),
        ([(254, 176), (240, 134), (246, 96), (288, 58)], 50),
        ([(258, 182), (292, 206), (302, 246), (280, 300)], 24), ([(250, 182), (226, 206), (222, 236), (238, 264)], 15)]),
    "undercut": (None, [], [
        ([(330, 92), (362, 70), (388, 76), (408, 104)], 34), ([(318, 84), (298, 44), (256, 22), (206, 30)], 46), ([(296, 82), (242, 50), (192, 48), (144, 74)], 54),
        ([(326, 88), (376, 96), (404, 124), (416, 168)], 46),
        ([(316, 86), (208, 78), (122, 120), (84, 206)], 78), ([(322, 88), (222, 98), (142, 148), (126, 244)], 72), ([(326, 92), (246, 118), (176, 170), (182, 254)], 66), ([(330, 94), (280, 132), (228, 186), (246, 282)], 60),
        ([(334, 96), (314, 136), (286, 170), (298, 214)], 34)]),
}
# The right horn's middle line and its width at the root; the left one is its mirror.
HORNS = {
    "upright": ([(344, 132), (396, 92), (422, 48), (408, 2)], 64),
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
    for points, line in ((EAR, EAR_LINE), (flip(EAR), flip(EAR_LINE))):
        fill(image, points, SKIN)
        stroke(image, line, 6, SKIN_LINE, 0.6, 0.5)
    fill(image, FACE, SKIN)
    return down(image)


def lock(image, middle, wide, colour):
    """One lock of hair: two curves that leave a root together, swell and meet in a point, with a thin dark edge."""
    line = curve(middle, steps=30)
    along = np.linspace(0, 1, len(line))
    n = np.gradient(line, axis=0)
    n = np.stack([-n[:, 1], n[:, 0]], 1) / np.maximum(np.hypot(*n.T), 1e-6)[:, None]
    body = np.interp(along, [0, .18, .45, .7, 1], [.25, .72, 1, .74, 0])[:, None] * wide / 2
    for half, paint in ((body + 2.2 * np.minimum(1, along * 4)[:, None], EDGE), (body, colour)):
        ImageDraw.Draw(image).polygon([tuple(q * K) for q in np.vstack([line + n * half, (line - n * half)[::-1]])], fill=(*paint, 255))


def back(kind):
    image = blank()
    for i, (middle, wide) in enumerate(HAIRS[kind][1]):
        lock(image, middle, wide, (BEHIND, BEHIND_LIGHT)[i % 2])
    return down(image)


def hair(kind):
    """(the hair, the shine on it)"""
    cap, _, locks = HAIRS[kind]
    drawn, shine = blank(), blank()
    fill(drawn, cap or CAP, HAIR if cap else SHAVED)
    for i, (middle, wide) in enumerate(locks):
        lock(drawn, middle, wide, HAIR)
        if wide >= 54:
            line = curve(middle, steps=30)
            a, b = int(len(line) * .34), int(len(line) * .6)
            stroke(shine, [tuple(line[a]), tuple(line[(a + b) // 2]), tuple(line[b])], wide * .2, LIGHT, 0.1, 0.1)
    return down(drawn), down(shine)


# ---- eyes: tall dark ovals cut flat by a lid, as Marcus drew Milim's proud ones ----------------
LEFT, RIGHT, LEVEL = 192, 320, 276


def eye(image, side, lid=0.42, look=0, lean=0.35, glint=GOLD):
    """`lid` is how far the lid is down, `look` where it looks, `lean` how much the lid drops to the nose."""
    x0, sign = (LEFT, -1) if side == "left" else (RIGHT, 1)
    x, y, wide, tall = x0 + look, LEVEL, 20, 29
    top = y - tall + 2 * tall * lid
    edge = [(x + sign * (wide + 2), top - 5 * lean), (x - sign * (wide + 2), top + 5 * lean)]
    drawn = blank()
    fill(drawn, [(x, y - tall), (x + wide * .76, y - tall * .66), (x + wide, y + 1), (x + wide * .7, y + tall * .7),
                 (x - 1, y + tall), (x - wide * .74, y + tall * .68), (x - wide, y - 2), (x - wide * .72, y - tall * .7)], INK)
    if glint:
        at = max(y - 3, top + 14)
        ImageDraw.Draw(drawn).ellipse([K * (x - 10), K * (at - 5.5), K * (x - 1), K * (at + 5.5)], fill=(*glint, 255))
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


def eyes(glint=SHINE, **how):
    """One picture of both eyes, one of the brows."""
    drawn, lines = blank(), blank()
    for side in ("left", "right"):
        this = {**{k: v for k, v in how.items() if k not in ("left", "right")}, **how.get(side, {})}
        closed, rise, slant = this.pop("closed", None), this.pop("rise", 0), this.pop("brow", 0.7)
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
BEST = dict(kind="undercut", horn="upright", colour=BONE, glint=GOLD)


def head(kind, horn, colour):
    """(everything behind the features, everything in front of them)"""
    behind = back(kind)
    behind.alpha_composite(horns(horn, colour))
    behind.alpha_composite(skin())
    shape, lines = hair(kind)
    shape.alpha_composite(lines)
    return behind, shape


def whole(face, kind=BEST["kind"], horn=BEST["horn"], colour=BEST["colour"], glint=BEST["glint"], state=(127, 179, 212), mouth=None, shared={}):
    """The face as the orb lays it: haze, rim, head, eyes, mouth, hair, brows."""
    key = kind, horn, colour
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


def sheet(path, kind=BEST["kind"], horn=BEST["horn"], colour=BEST["colour"], glint=BEST["glint"]):
    """A new OpenRaster sheet: the head large, then every face once. What another face already shows is locked."""
    import io
    import zipfile
    from PIL import ImageFont

    path = Path(path)
    if path.exists():
        sys.exit(f"{path} exists: never written over")
    empty = lambda: Image.new("RGBA", (SHEET, SHEET))
    names = ["add-ons", "eyebrows", "eyes", "mouths", "hair shine", "hair", "same mouth again", "hair again", "face", "horns", "hair behind", "horns and hair behind",
             "labels", "lines", "paper"]
    open_ones = {"add-ons", "eyebrows", "eyes", "mouths", "hair shine", "hair", "horns", "hair behind"}
    made = {name: empty() for name in names}
    shape, lines = at_double(lambda: hair(kind))
    for name, image in {"hair": shape, "hair shine": lines, "face": at_double(skin), "horns": at_double(lambda: horns(horn, colour)), "hair behind": at_double(lambda: back(kind))}.items():
        made[name].paste(image, (0, 0))
    _, front = head(kind, horn, colour)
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
        rest = back(kind)
        rest.alpha_composite(horns(horn, colour))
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
    return merged


if __name__ == "__main__":
    sheet(*sys.argv[1:])
