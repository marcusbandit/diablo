#!/usr/bin/env python3
"""Diablo's own head, cut into the few pictures his orb lays over each other, the way milim.py cuts hers.

    diablo.py cut <faces.ora> <assets-dir>
        faces.ora is the sheet diablo_draw.py writes, drawn over by Marcus or not: his hair and horns
        large in the first corner, then one 512 px cell for each of FACES. It is never written.
        Everything goes to <assets-dir>/diablo, with the names and layers of <assets-dir>/milim:

            back.png, front.png               the hair behind, the horns and his skin, and the hair over them
            rim.png, haze.png, halo.png       the white masks of the glow around his outline
            talk/<shape>-<n>.png              the mouth for each sound: the three takes Marcus drew in
                                              <assets-dir>/mouths, small and in his ink. rest is his calm mouth
            eyes, brows, mouths, addons       one picture a face
            faces.json                        which parts make each face, whether it blinks, whether its
                                              mouth is shut

    diablo.py sheet <assets-dir> <out.png>
        All the faces put together from those pictures, on dark and on light.

A mouth several faces share is drawn once, under the first of them; one drawn in a later cell is that
face's own. Nothing on his head is drawn leaning, so every tilt is 0. The pictures sit DROP px lower than
on the sheet: the horns fill its cells to the top, and the middle of a head goes where Milim's is.
"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

import diablo_draw
import milim
from milim import CELL, GLOW, TAKES, alpha, bolder, cell, coloured, glow, layers, wobbled

FACES = [face.replace(" ", "-") for face in diablo_draw.FACES]
SPOTS = [(row, column) for row in range(4) for column in range(4) if row > 1 or column > 1]
BIG = (0, 0, 2 * CELL, 2 * CELL)
NO_BLINK = ("amused", "eyes-closed", "regret")
OPEN = ("interested",)
CALM = "calm"
DROP = 28
TALK_FROM, TALK_SIZE, TALK_AT, TALK_BOLD = 300, 0.62, (258, 355), 0.4
PARTS = {"eyes": "eyes", "brows": "eyebrows", "mouths": "mouths", "addons": "add-ons"}


def lowered(image):
    out = Image.new("RGBA", image.size)
    out.paste(image, (0, DROP))
    return out


def sharing():
    """Each face, and the first one with the same mouth on the sheet."""
    first = {}
    return {face: first.setdefault(mouth, face) for face, (_, mouth) in zip(FACES, diablo_draw.FACES.values())}


def head(sheet):
    """(behind, over): his hair, horns and skin as two pictures of one cell."""
    def flat(*names):
        out = Image.new("RGBA", (2 * CELL, 2 * CELL))
        for name in names:
            out.alpha_composite(sheet[name].crop(BIG))
        return lowered(out.resize((CELL, CELL), Image.LANCZOS))
    return flat("hair behind", "horns", "face"), flat("hair", "hair shine")


def said(drawing, fine=4):
    """One of Marcus's talking mouths, at the size and in the ink of this head, a hair bolder on pale skin."""
    ink = np.asarray(Image.open(drawing).convert("RGBA").getchannel("A")).copy()
    ink[:TALK_FROM] = 0
    mouth = Image.fromarray(ink)
    mouth = mouth.crop(mouth.getbbox())
    mouth = mouth.resize([round(side * TALK_SIZE * fine) for side in mouth.size], Image.LANCZOS)
    big = Image.new("L", (CELL * fine, CELL * fine))
    big.paste(mouth, [round(at * fine - side / 2) for at, side in zip(TALK_AT, mouth.size)])
    lines = bolder(np.asarray(big) > 110, TALK_BOLD * fine / 2)
    return lowered(coloured(diablo_draw.INK, lines.resize((CELL, CELL), Image.LANCZOS)))


def cut(faces_ora, assets):
    assets = Path(assets)
    out, sheet, faces = assets / "diablo", layers(faces_ora), {}

    def keep(image, name):
        path = out / f"{name}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        image.save(path, optimize=True)

    behind, front = head(sheet)
    for name, image in zip(("back", "front", "rim", "haze", "halo"), (behind, front, *glow(behind, front))):
        keep(image, name)
    for shape in milim.SOUNDS:
        for take in range(1, TAKES + 1):
            keep(said(assets / "mouths" / shape / f"{take}.png"), f"talk/{shape}-{take}")

    same = sharing()
    for face, spot in zip(FACES, SPOTS):
        faces[face] = {"tilt": 0, "blinks": face not in NO_BLINK}
        for part, layer in PARTS.items():
            image = lowered(cell(sheet[layer], *spot))
            if alpha(image).any():
                keep(image, f"{part}/{face}")
                faces[face][part] = face
            elif part == "mouths":
                faces[face][part] = faces[same[face]][part]
        faces[face]["shut"] = face not in OPEN
    calm = lowered(cell(sheet["mouths"], *SPOTS[FACES.index(CALM)]))
    for take in range(1, TAKES + 1):
        keep(calm if take == 1 else wobbled(calm, [take, *b"rest"]), f"talk/rest-{take}")
    (out / "faces.json").write_text("{\n" + ",\n".join(f"  {json.dumps(k)}: {json.dumps(v)}" for k, v in faces.items()) + "\n}\n")


def picture(assets, out, size=300):
    folder = Path(assets) / "diablo"
    faces = json.loads((folder / "faces.json").read_text())
    whole = Image.new("RGB", (size * 4, size * 6))
    for half, paper in enumerate(((27, 30, 36, 255), (241, 242, 244, 255))):
        for i, entry in enumerate(faces.values()):
            one = Image.new("RGBA", (GLOW, GLOW), paper)
            one.alpha_composite(milim.built(folder, entry, (127, 179, 212)))
            whole.paste(one.convert("RGB").resize((size, size), Image.LANCZOS), (i % 4 * size, (i // 4 + 3 * half) * size))
    whole.save(out)


if __name__ == "__main__":
    commands = {"cut": (cut, 2), "sheet": (picture, 2)}
    if len(sys.argv) < 2 or sys.argv[1] not in commands or len(sys.argv) != 2 + commands[sys.argv[1]][1]:
        sys.exit(__doc__)
    commands[sys.argv[1]][0](*sys.argv[2:])
