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
BONE, COAL = (246, 238, 222), (58, 52, 74)
# hair, the hair behind, its lines, the horns and the brows
LOOKS = {
    "violet": ((128, 100, 216), (98, 73, 180), (72, 48, 148), BONE, INK),
    "ember": ((50, 47, 62), (236, 92, 58), (104, 99, 128), BONE, (104, 99, 128)),
    "silver": ((216, 218, 232), (172, 175, 200), (132, 135, 168), COAL, INK),
    "wine": ((164, 40, 62), (124, 26, 48), (92, 14, 36), BONE, INK),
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
FACE = [(107, 250), (112, 300), (134, 350), (172, 388), (216, 405), (256, 408), (296, 405), (340, 388), (378, 350), (400, 300), (405, 250),
        (380, 170), (320, 120), (256, 106), (192, 120), (132, 170)]
BACK = [(98, 190), (98, 262), (94, 316), (74, 346, 1), (104, 344), (112, 356), (110, 384, 1), (146, 372), (180, 340), (256, 320),
        (332, 340), (366, 372), (402, 384, 1), (400, 356), (410, 344), (438, 344, 1), (418, 314), (414, 262), (414, 190), (340, 110), (256, 90), (172, 110)]
# A messy cap with a cowlick, parted over his left eye so the eyebrow that does the work has room.
HAIR = [(124, 340, 1), (102, 308), (94, 290), (64, 294, 1), (80, 264), (80, 242), (50, 232, 1), (78, 202), (90, 160), (126, 112), (178, 82), (230, 75),
        (238, 52), (270, 34, 1), (264, 56), (278, 75, 1), (332, 81), (386, 111), (420, 158), (434, 202), (462, 230, 1), (434, 243), (432, 266),
        (450, 294, 1), (420, 294), (412, 312), (388, 342, 1), (391, 296), (380, 256), (366, 244, 1), (354, 198), (336, 168, 1), (346, 198), (338, 224, 1), (324, 182), (306, 148, 1),
        (306, 200), (280, 256, 1), (274, 220), (262, 190, 1), (258, 232), (226, 282, 1), (226, 234), (214, 196, 1), (204, 236), (166, 268, 1), (168, 230), (160, 206, 1),
        (152, 244), (134, 268, 1), (136, 290)]
LINES = [([(306, 148), (294, 122), (270, 102)], 5), ([(262, 190), (262, 152), (282, 120)], 5), ([(214, 196), (218, 154), (246, 116)], 5),
         ([(160, 206), (166, 158), (200, 118)], 5), ([(336, 168), (332, 138), (314, 110)], 5), ([(366, 244), (376, 196), (360, 142)], 5), ([(240, 226), (244, 196), (242, 172)], 4),
         ([(188, 232), (190, 200), (186, 176)], 4), ([(94, 290), (104, 262), (106, 230)], 5), ([(124, 216), (120, 184), (130, 154)], 4),
         ([(420, 294), (410, 266), (408, 238)], 5), ([(398, 222), (400, 190), (390, 160)], 4)]

def horns(colour, grow=1.12, rise=40):
    drawn = Image.open(ASSETS / "horns/1.png").convert("RGBA")
    size = round(CELL * grow)
    big = milim.coloured(colour, drawn.getchannel("A")).resize((size, size), Image.LANCZOS)
    out = Image.new("RGBA", (CELL, CELL))
    out.paste(big, ((CELL - size) // 2, -round(96 * grow) + 96 - rise))
    return out


def back(look):
    image = blank()
    fill(image, BACK, LOOKS[look][1])
    return down(image)


def skin():
    image = blank()
    fill(image, FACE, SKIN)
    return down(image)


def hair(look):
    """(colour, lines)"""
    colour, drawn = blank(), blank()
    fill(colour, HAIR, LOOKS[look][0])
    for points, width in LINES:
        stroke(drawn, points, width, LOOKS[look][2], 0.9, 0.2, 0.2)
    return down(colour), down(drawn)


# ---- eyes: plain dark ovals with one shine, as simple as Milim's ----------------------------
LEFT, RIGHT, LEVEL = 190, 322, 272


def eye(image, side, lid=0.0, size=1.0, look=(0, 0), slant=0.0, shine=SHINE):
    """`lid` is how far the flat upper lid is down, `slant` how much it falls to the nose, `look` where he looks."""
    x0, sign = (LEFT, -1) if side == "left" else (RIGHT, 1)
    x, y, wide, tall = x0 + look[0], LEVEL + look[1], 21 * size, 31 * size
    drawn = blank()
    fill(drawn, [(x, y - tall), (x + wide * .76, y - tall * .66), (x + wide, y + 1), (x + wide * .7, y + tall * .7),
                 (x - 1, y + tall), (x - wide * .74, y + tall * .68), (x - wide, y - 2), (x - wide * .72, y - tall * .7)], INK)
    top = y - tall + 2 * tall * lid
    if shine:
        at = max(y - tall * .42, top + 15) if lid else y - tall * .42
        ImageDraw.Draw(drawn).ellipse([K * (x - 13 + look[0] * .4), K * (at - 10), K * (x + look[0] * .4), K * (at + 8)], fill=(*shine, 255))
    if lid:
        edge = [(x + sign * (wide + 7), top - 2 - 8 * slant), (x, top), (x - sign * (wide + 3), top + 1 + 8 * slant)]
        pixels = np.asarray(drawn).copy()
        rows, columns = np.indices(pixels.shape[:2]) / K
        pixels[..., 3] = np.where(rows < np.interp(columns, *zip(*sorted(edge))), 0, pixels[..., 3])
        drawn = Image.fromarray(pixels)
        stroke(drawn, edge, 9, INK, 0.5, 0.6)
    image.alpha_composite(drawn)


def shut(image, side, smile=False):
    x0, sign = (LEFT, -1) if side == "left" else (RIGHT, 1)
    bow = -14 if smile else 13
    stroke(image, [(x0 + sign * 26, LEVEL + (8 if smile else -2)), (x0, LEVEL + bow), (x0 - sign * 25, LEVEL + (8 if smile else -1))], 10, INK, 0.6, 0.6)


def brow(image, side, rise=0, slant=0.0, colour=INK):
    """A short stroke; `rise` lifts it, `slant` drops the end by the nose."""
    x0, sign = (LEFT, -1) if side == "left" else (RIGHT, 1)
    y = 222 - rise
    stroke(image, [(x0 - sign * 20, y + 2 + 9 * slant), (x0 + sign * 3, y - 4), (x0 + sign * 24, y + 2 - 8 * slant)], 10, colour, 0.75, 0.5)


def eyes(colours="violet", shine=SHINE, **how):
    """One picture of both eyes, one of the brows; a side without `rise` has no brow."""
    drawn, lines = blank(), blank()
    for side in ("left", "right"):
        this = {**{k: v for k, v in how.items() if k not in ("left", "right")}, **how.get(side, {})}
        kind, rise, lean = this.pop("kind", "eye"), this.pop("rise", None), this.pop("brow", 0)
        if kind == "eye":
            eye(drawn, side, shine=shine, **this)
        else:
            shut(drawn, side, kind == "smile")
        if rise is not None:
            brow(lines, side, rise, lean, LOOKS[colours][4])
    return down(drawn), down(lines)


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
    "calm": (dict(lid=.3), "smile"),
    "raised brow": (dict(left=dict(lid=.42), right=dict(lid=.12, rise=20)), "smile"),
    "listening": (dict(), "smile"),
    "thinking": (dict(look=(6, -8), right=dict(rise=14)), "flat"),
    "knowing": (dict(lid=.46, right=dict(rise=6, brow=.2)), "knowing"),
    "pleased": (dict(kind="smile"), "smile"),
    "wink": (dict(left=dict(kind="smile"), right=dict(lid=.2, rise=14)), "knowing"),
    "asleep": (dict(kind="shut"), "smile"),
    "doubting": (dict(lid=.42, look=(-7, 0), right=dict(rise=0, brow=.7, lid=.5)), "doubt"),
    "displeased": (dict(lid=.4, slant=.9, rise=-2, brow=1), "flat"),
    "regret": (dict(look=(0, 4), size=.92, rise=8, brow=-.9), "down"),
    "surprised": (dict(size=1.1, rise=22), "small"),
}


def head(look="violet", horn=True):
    """(everything behind the features, everything in front of them)"""
    behind = back(look)
    behind.alpha_composite(skin())
    front = Image.new("RGBA", (CELL, CELL))
    for image in hair(look):
        front.alpha_composite(image)
    if horn:
        front.alpha_composite(horns(LOOKS[look][3] if horn is True else horn))
    return behind, front


def whole(face, look="violet", horn=True, state=(127, 179, 212), mouth=None, shine=SHINE, shared={}):
    """The face as the orb lays it: haze, rim, back, eyes, mouth, hair, the eyes faintly through it, brows."""
    if (look, horn) not in shared:
        behind, front = head(look, horn)
        shared[look, horn] = behind, front, milim.glow(behind, front)
    behind, front, (rim, haze, _) = shared[look, horn]
    how, said = FACES[face]
    drawn, brows = eyes(look, shine, **how)
    through = np.asarray(drawn).copy()
    through[..., 3] = through[..., 3] * (np.asarray(front)[..., 3] / 255) * .5
    pad = (milim.GLOW - CELL) // 2
    out = Image.new("RGBA", (milim.GLOW, milim.GLOW))
    for mask in (haze, rim):
        out.alpha_composite(milim.coloured(state, mask.getchannel("A")))
    for image in (behind, drawn, mouth or MOUTHS[said](), front, Image.fromarray(through), brows):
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


def sheet(path, look="violet"):
    """A new OpenRaster sheet: the head large, then every face once. What another face already shows is locked."""
    import io
    import zipfile
    from PIL import ImageFont

    path = Path(path)
    if path.exists():
        sys.exit(f"{path} exists: never written over")
    empty = lambda: Image.new("RGBA", (SHEET, SHEET))
    names = ["add-ons", "eyebrows", "eyes", "mouths", "horns", "hair lines", "hair colour", "same mouth again", "hair and horns", "face", "hair behind",
             "hair behind, small", "labels", "lines", "paper"]
    open_ones = {"add-ons", "eyebrows", "eyes", "mouths", "hair lines", "hair colour", "hair behind"}
    made = {name: empty() for name in names}
    colour, lines = at_double(lambda: hair(look))
    for name, image in {"hair colour": colour, "hair lines": lines, "hair behind": at_double(lambda: back(look)), "face": at_double(skin),
                        "horns": horns(LOOKS[look][3]).resize((BIG, BIG), Image.LANCZOS)}.items():
        made[name].paste(image, (0, 0))
    _, front = head(look)
    spots = [(x, y) for y in range(4) for x in range(4) if x > 1 or y > 1]
    font = ImageFont.load_default(30)
    write, rule = ImageDraw.Draw(made["labels"]), ImageDraw.Draw(made["lines"])
    made["paper"].paste((244, 242, 240, 255), (0, 0, SHEET, SHEET))
    write.text((24, 18), "hair", fill=(90, 90, 100, 255), font=font)
    rule.rectangle([0, 0, BIG, BIG], outline=(190, 190, 196, 255), width=2)
    used = set()
    for (x, y), (face, (how, said)) in zip(spots, FACES.items()):
        spot = (x * CELL, y * CELL)
        drawn, brows = eyes(look, **how)
        made["eyes"].paste(drawn, spot)
        made["eyebrows"].paste(brows, spot)
        made["same mouth again" if said in used else "mouths"].paste(MOUTHS[said](), spot)
        used.add(said)
        made["face"].paste(skin(), spot)
        made["hair behind, small"].paste(back(look), spot)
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
