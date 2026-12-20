#!/usr/bin/env python3
"""Milim's face: Marcus's 35 hand-drawn faces, his hair and his talking mouths, cut into the few
pictures her orb lays over each other.

    milim.py cut <faces.ora> <hair.ora> <assets-dir>
        faces.ora is the sheet of faces: layers eyes, mouths and add-ons, 4 columns of 512 px cells,
        one row per name in ROWS; an empty cell is skipped. hair.ora has the layers "hair lines",
        "hair behind" and "mouths". Neither is ever written. Everything goes to <assets-dir>/milim:

            back.png, front.png   the hair behind her head with her face on it, and the hair over it
            rim.png, haze.png     the outline of the whole head as a white mask, for her state's
                                  colour: a crisp rim, and the soft haze outside it
            halo.png              a thin line further out, for speech control and dictation. These
                                  three are GLOW px square, so they have room; the rest CELL px
            talk/<shape>-<n>.png  the mouth for each sound (voice/mouth.py names the shapes), TAKES of
                                  each: 1 is his drawing, the others the same one wobbled by a hair
            <part>/<face>.png     eyes, brows, mouths, addons (blush, sparkles, sweat drop, marks),
                                  and through: the eyes where hair covers them, at half strength
            faces.json            the parts, the head tilt, whether it blinks and whether its mouth is
                                  shut, for every face. A drawing used by several faces is stored once,
                                  under the first

    milim.py sheet <assets-dir> <out.png>
        All the faces put together from those pictures, for a look.

From back to front: haze, rim, back, eyes, mouth, front, addons, through, brows. The lines are his
pixels, in the colours he chose; the hair's are a little bolder so they survive at 100 px, and the
question mark gets a white outline, since its thin black stroke is lost on her hair. Every
picture is level except the parts of a face, which he drew leaning, so whoever draws her turns the
head, the lids of a blink and the talking mouth by the tilt.
"""
import hashlib
import json
import math
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage

CELL = 512
GLOW = 600
COLUMNS = 4
ROWS = ["my look", "big grin", "proud", "curious tilt", "pout", "sleepy", "worried", "wink", "excited"]
SOUNDS = ["open", "mid", "ee", "oo", "l", "fv", "h"]
CLOSED = "my-look-1"
SKIN = (255, 232, 220)
INK = (43, 27, 46)
TALK_BLACK = 20
SHINE = (255, 255, 255)
HAIR = (238, 130, 166)
HAIR_LINE = (184, 62, 112)
CENTRE, HEAD = 256, 150
GROWN, GROWN_FROM = 1.05, (256, 285)
BROW_HEIGHT, BROW_WIDTH, BROW_LOW = 34, 22, 212
NO_BLINK = ("big-grin-2", "big-grin-3", "big-grin-4", "proud-3", "sleepy-2", "sleepy-4", "excited-1", "excited-4")
# Faces whose own mouth is closed lips, so it also says the sounds that close them.
SHUT = ("my-look-1", "curious-tilt-3", "pout-1", "pout-3", "sleepy-3", "sleepy-4", "worried-1", "worried-4")
OUTLINED, OUTLINE = ("curious-tilt-1",), 9
# A take is the drawing pushed about by a smooth field: how far at most, and how far apart its bumps are.
TAKES, WOBBLE, WOBBLE_WIDE = 3, 5, 17
# The hair over her face, as a shape to fill under his lines: points in a 2048 px square.
HAIR_SHAPE = [
    (920, 80), (1000, 55), (1060, 50), (1130, 60), (1200, 95), (1300, 152), (1370, 250), (1430, 350),
    (1500, 450), (1570, 525), (1660, 590), (1762, 655), (1700, 655), (1630, 635), (1560, 595), (1532, 580),
    (1555, 670), (1574, 780), (1570, 900), (1550, 1010), (1524, 1098), (1518, 1000), (1510, 900), (1505, 985),
    (1480, 1060), (1428, 1186), (1450, 1080), (1450, 1000), (1442, 942), (1400, 1040), (1318, 1186),
    (1350, 1050), (1370, 900), (1368, 830), (1355, 758), (1290, 825), (1194, 896), (1250, 800), (1295, 690),
    (1305, 610), (1290, 570), (1262, 530), (1250, 590), (1224, 656), (1232, 580), (1210, 490), (1180, 425),
    (1142, 362), (1142, 480), (1130, 600), (1120, 520), (1100, 430), (1075, 375), (1078, 480), (1060, 580),
    (1013, 732), (1030, 650), (1018, 585), (960, 690), (906, 850), (905, 760), (884, 672), (830, 725),
    (746, 772), (820, 680), (875, 600), (872, 510), (865, 440), (780, 545), (670, 662), (740, 575), (755, 540),
    (765, 440), (795, 335), (720, 440), (628, 615), (645, 520), (665, 425), (650, 395), (600, 470), (575, 590),
    (572, 725), (545, 630), (528, 530), (524, 470), (510, 450), (485, 470), (470, 540), (478, 660), (510, 790),
    (560, 890), (612, 968), (520, 910), (525, 1050), (540, 1130), (590, 1220), (510, 1140), (447, 1080),
    (400, 1145), (345, 1190), (378, 1085), (368, 1085), (320, 980), (290, 840), (283, 740), (300, 600),
    (318, 555), (250, 640), (190, 750), (140, 950), (140, 850), (175, 680), (240, 500), (325, 375), (220, 410),
    (84, 437), (250, 355), (400, 280), (520, 185), (650, 110), (750, 72), (850, 60)]
HAIR_BOX = (0, 1024, 1024, 2048)
HAIR_RISE = 23
SHAPE_AT = (120, 340)


def layers(path):
    out = {}
    with zipfile.ZipFile(path) as ora:
        root = ElementTree.fromstring(ora.read("stack.xml"))
        for layer in root.iter("layer"):
            with ora.open(layer.get("src")) as handle:
                drawn = Image.open(handle).convert("RGBA")
            whole = Image.new("RGBA", (int(root.get("w")), int(root.get("h"))))
            whole.paste(drawn, (int(layer.get("x", 0)), int(layer.get("y", 0))))
            out[layer.get("name")] = whole
    return out


def cell(layer, row, column):
    return layer.crop((column * CELL, row * CELL, (column + 1) * CELL, (row + 1) * CELL))


def alpha(image):
    return np.asarray(image)[..., 3]


def mask(values):
    return Image.fromarray(np.clip(np.round(values), 0, 255).astype(np.uint8))


def coloured(colour, shape):
    out = Image.new("RGBA", shape.size, (*colour, 0))
    out.putalpha(shape)
    return out


def tilt(hair):
    """How far the head leans, in degrees clockwise, from the two gold ties in its hair."""
    red, green, blue, seen = np.moveaxis(np.asarray(hair).astype(int), 2, 0)
    gold, count = ndimage.label((seen > 200) & (red > 180) & (green > 120) & (blue < 90))
    sizes = ndimage.sum_labels(np.ones(gold.shape), gold, range(1, count + 1))
    ties = [int(i) + 1 for i in np.argsort(sizes)[-2:]]
    (left, high), (right, low) = sorted((x, y) for y, x in ndimage.center_of_mass(gold, gold, ties))
    return round(math.degrees(math.atan2(low - high, right - left)))


def inked(drawn, black=0):
    """His black in her ink, his white as shine; other paint keeps its colour. `black` is how light his
    black is: the talking mouths are drawn in a dark grey."""
    pixels = np.asarray(drawn).astype(float)
    rgb = pixels[..., :3]
    light = rgb.max(axis=2)
    paint = np.clip((light - rgb.min(axis=2) - 40) / 40, 0, 1)[..., None]
    white = (np.clip(light - black, 0, None) / (255 - black))[..., None]
    plain = np.array(INK) * (1 - white) + np.array(SHINE) * white
    return Image.fromarray(np.dstack([rgb * paint + plain * (1 - paint), pixels[..., 3]]).clip(0, 255).astype(np.uint8))


def shone(eyes):
    """The shine of some eyes is a hole in the drawing, which would show her skin: it is filled white."""
    solid = ndimage.binary_fill_holes(ndimage.binary_closing(alpha(eyes) > 120, iterations=2))
    out = coloured(SHINE, mask(solid * 255))
    out.alpha_composite(eyes)
    return out


def outlined(drawn):
    away = ndimage.distance_transform_edt(alpha(drawn) <= 128)
    out = coloured(SHINE, mask(np.clip(OUTLINE + 0.5 - away, 0, 1) * 255))
    out.alpha_composite(drawn)
    return out


def wobbled(drawn, seed):
    """Another take of a drawing: the same lines, bent a little as a hand does drawing them again."""
    noise = np.random.default_rng(seed).normal(size=(2, CELL, CELL))
    push = np.stack([ndimage.gaussian_filter(field, WOBBLE_WIDE) for field in noise])
    (top, left), (low, right) = (np.argwhere(alpha(drawn)).min(0), np.argwhere(alpha(drawn)).max(0))
    push -= push[:, top:low, left:right].mean(axis=(1, 2), keepdims=True)
    push *= WOBBLE / np.abs(push[:, top:low, left:right]).max()
    at = np.indices((CELL, CELL)) + push
    pixels = np.asarray(drawn).astype(float)
    solid = pixels[..., 3] / 255
    moved = np.dstack([ndimage.map_coordinates(pixels[..., i] * solid, at, order=1) for i in range(3)]
                      + [ndimage.map_coordinates(pixels[..., 3], at, order=1)])
    moved[..., :3] /= np.maximum(moved[..., 3:] / 255, 1e-6)
    return Image.fromarray(np.where(moved[..., 3:] >= 1, moved, 0).clip(0, 255).round().astype(np.uint8))


def split_brows(eyes):
    """(brows, the rest) of the eyes layer: the low, wide strokes above the eyes."""
    pixels = np.asarray(eyes)
    found, _ = ndimage.label(pixels[..., 3] > 20)
    brows = np.zeros(found.shape, bool)
    for index, (tall, wide) in enumerate(ndimage.find_objects(found), 1):
        if wide.stop - wide.start > BROW_WIDTH and tall.stop - tall.start < BROW_HEIGHT and (tall.start + tall.stop) / 2 < BROW_LOW:
            brows |= found == index
    return Image.fromarray(pixels * brows[..., None]), Image.fromarray(pixels * ~brows[..., None])


def bolder(lines, reach):
    grown = mask((ndimage.distance_transform_edt(~lines) <= reach) * 255).filter(ImageFilter.GaussianBlur(3))
    return grown.point(lambda v: max(0, min(255, (v - 96) * 4)))


def hair(sheet):
    """(behind, over): his hair as two pictures of one cell, level, grown round the top of her head."""
    size = (2 * CELL, 2 * CELL)
    double = (2 * size[0], 2 * size[1])
    lines = np.asarray(sheet["hair lines"].crop(HAIR_BOX).getchannel("A").resize(double, Image.LANCZOS)) > 60
    lines = ndimage.binary_closing(lines, iterations=3)
    found, count = ndimage.label(lines)
    lines &= (ndimage.sum_labels(lines, found, range(count + 1)) > 60)[found]
    fill = Image.new("L", double)
    ImageDraw.Draw(fill).polygon([(x + SHAPE_AT[0], y + SHAPE_AT[1]) for x, y in HAIR_SHAPE], fill=255)
    over = coloured(HAIR, fill.resize(size, Image.LANCZOS))
    over_lines = coloured(HAIR_LINE, bolder(lines, 3.2).resize(size, Image.LANCZOS))
    behind = sheet["hair behind"].crop(HAIR_BOX)
    red = np.asarray(behind)[..., 0]
    outline = (alpha(behind) > 120) & (red < 185) & (red > 90)
    behind.alpha_composite(coloured(HAIR_LINE, mask(ndimage.binary_dilation(outline) * 255).filter(ImageFilter.GaussianBlur(1))))

    def placed(image):
        small = image.crop((0, HAIR_RISE, size[0], size[1] + HAIR_RISE)).resize((CELL, CELL), Image.LANCZOS)
        (x, y), k = GROWN_FROM, GROWN
        return small.transform((CELL, CELL), Image.AFFINE, (1 / k, 0, x - x / k, 0, 1 / k, y - y / k), Image.BICUBIC)

    front = placed(over)
    front.alpha_composite(placed(over_lines))
    return placed(behind), front


def on_face(behind):
    big = Image.new("L", (2 * CELL, 2 * CELL))
    ImageDraw.Draw(big).ellipse([2 * (CENTRE - HEAD), 2 * (CENTRE - HEAD), 2 * (CENTRE + HEAD), 2 * (CENTRE + HEAD)], fill=255)
    out = behind.copy()
    out.alpha_composite(coloured(SKIN, big.resize((CELL, CELL), Image.LANCZOS)))
    return out


def glow(back, front):
    """(rim, haze, halo) round the outline of the whole head."""
    pad = (GLOW - CELL) // 2
    solid = np.pad(np.maximum(alpha(back), alpha(front)) > 100, pad + 20)
    solid = ndimage.binary_fill_holes(ndimage.binary_closing(solid, iterations=8))[20:-20, 20:-20]
    away = ndimage.distance_transform_edt(~solid)
    soft = ImageFilter.GaussianBlur(0.8)
    rim = np.clip(9 - away, 0, 1)
    haze = 0.75 * np.clip(1 - (away - 8) / 30, 0, 1) ** 1.6
    # The halo follows a smoother outline, so it runs past the tips of her hair instead of into them.
    round_about = ndimage.gaussian_filter(away, 9)
    halo = np.clip(5 - np.abs(round_about - 33), 0, 1)
    return tuple(coloured(SHINE, mask(part * 255).filter(soft)) for part in (rim, haze, halo))


def cut(faces_ora, hair_ora, assets):
    out, seen, faces = Path(assets) / "milim", {}, {}
    drawn, extra = layers(faces_ora), layers(hair_ora)

    def keep(image, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        image.save(path, optimize=True)

    def keep_takes(image, shape):
        for take in range(1, TAKES + 1):
            keep(image if take == 1 else wobbled(image, [take, *shape.encode()]), out / "talk" / f"{shape}-{take}.png")

    behind, front = hair(extra)
    back = on_face(behind)
    for name, image in zip(("back", "front", "rim", "haze", "halo"), (back, front, *glow(back, front))):
        keep(image, out / f"{name}.png")
    for index, shape in enumerate(SOUNDS):
        keep_takes(inked(cell(extra["mouths"], index // COLUMNS, index % COLUMNS), TALK_BLACK), shape)

    for row, name in enumerate(ROWS):
        for column in range(COLUMNS):
            if not alpha(cell(drawn["eyes"], row, column)).any():
                continue
            face = f"{name.replace(' ', '-')}-{column + 1}"
            lean = tilt(cell(drawn["hair and horns"], row, column))
            brows, eyes = split_brows(cell(drawn["eyes"], row, column))
            eyes = shone(inked(eyes))
            covered = alpha(front.rotate(-lean, Image.BICUBIC, center=(CENTRE, CENTRE))) / 255
            through = np.asarray(eyes).copy()
            through[..., 3] = np.round(through[..., 3] * covered * 0.5)
            mouth = inked(cell(drawn["mouths"], row, column))
            if face == CLOSED:
                keep_takes(mouth, "rest")
            addons = cell(drawn["add-ons"], row, column)
            if face in OUTLINED:
                addons = outlined(addons)
            faces[face] = {"tilt": lean, "blinks": face not in NO_BLINK}
            for part, image in {"eyes": eyes, "brows": inked(brows), "mouths": mouth, "addons": addons,
                                "through": Image.fromarray(through)}.items():
                if not alpha(image).any():
                    continue
                key = part, hashlib.sha256(np.where(alpha(image)[..., None] > 0, np.asarray(image), 0).tobytes()).hexdigest()
                if key not in seen:
                    seen[key] = face
                    keep(image, out / part / f"{face}.png")
                faces[face][part] = seen[key]
            faces[face]["shut"] = faces[face]["mouths"] in SHUT
    (out / "faces.json").write_text("{\n" + ",\n".join(f"  {json.dumps(k)}: {json.dumps(v)}" for k, v in faces.items()) + "\n}\n")


def built(folder, entry, state=(159, 224, 255)):
    """One face, put together the way the orbs do it."""
    folder, pad = Path(folder), (GLOW - CELL) // 2
    canvas = Image.new("RGBA", (GLOW, GLOW))
    for name in ("haze", "rim"):
        shape = Image.open(folder / f"{name}.png").rotate(-entry["tilt"], Image.BICUBIC)
        canvas.alpha_composite(coloured(state, shape.getchannel("A")))
    for name in ("back", "eyes", "mouths", "front", "addons", "through", "brows"):
        if name in ("back", "front"):
            image = Image.open(folder / f"{name}.png").rotate(-entry["tilt"], Image.BICUBIC)
        elif name in entry:
            image = Image.open(folder / name / f"{entry[name]}.png").convert("RGBA")
        else:
            continue
        canvas.alpha_composite(image, (pad, pad))
    return canvas


def picture(assets, out, size=300):
    faces = json.loads((Path(assets) / "milim/faces.json").read_text())
    whole = Image.new("RGBA", (size * COLUMNS, size * len(ROWS)), (27, 30, 36, 255))
    for face, entry in faces.items():
        name, column = face.rsplit("-", 1)
        whole.alpha_composite(built(Path(assets) / "milim", entry).resize((size, size), Image.LANCZOS),
                              ((int(column) - 1) * size, ROWS.index(name.replace("-", " ")) * size))
    whole.convert("RGB").save(out)


if __name__ == "__main__":
    commands = {"cut": (cut, 3), "sheet": (picture, 2)}
    if len(sys.argv) < 2 or sys.argv[1] not in commands or len(sys.argv) != 2 + commands[sys.argv[1]][1]:
        sys.exit(__doc__)
    commands[sys.argv[1]][0](*sys.argv[2:])
