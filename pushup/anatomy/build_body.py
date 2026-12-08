"""Build body.glb, the see-through body the "It hurts" screen shows.

Run with Blender 4.2 or newer, after fetch.sh has put the Z-Anatomy system models in SRC:

    blender -b --python pushup/anatomy/build_body.py -- SRC pushup/anatomy/web/body.glb

Every muscle the card knows about becomes one mesh per side, named "<spot>|<side>|muscle", with
the spot name taken from catalog.SUB_MUSCLES. Each tendon in catalog.TENDONS becomes
"<spot>|<side>|tendon", built from the model's attachment patches and real tendons. Everything
else (deep and small muscles, bones, the skin) comes along as unpickable context. The muscles get
a vertex colour that whitens toward their attachments, so the tendon end of each muscle reads as
tendon.
"""

import math
import os
import re
import sys

import bpy
import bmesh
from mathutils import Vector
from mathutils.kdtree import KDTree

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
SRC = os.path.abspath(argv[0] if argv else "za")
OUT = os.path.abspath(argv[1] if len(argv) > 1 else "body.glb")

# Anatomical muscle (without side) -> the card's spot. Unlisted muscles stay as context.
MUSCLE_SPOTS = {
    "upper chest": ["Clavicular head of pectoralis major muscle"],
    "mid chest": ["Sternocostal head of pectoralis major muscle"],
    "lower chest": ["(Abdominal part of pectoralis major muscle)"],
    "front delts": ["Clavicular part of deltoid muscle"],
    "side delts": ["Acromial part of deltoid muscle"],
    "rear delts": ["Scapular spinal part of deltoid muscle"],
    "triceps long head": ["Long head of triceps brachii"],
    "triceps lateral head": ["Lateral head of triceps brachii", "Medial head of triceps brachii", "Anconeus muscle"],
    "biceps": ["Long head of biceps brachii", "Short head of biceps brachii", "Coracobrachialis muscle"],
    "brachialis": ["Brachialis muscle", "Brachioradialis muscle"],
    "forearm flexors": [
        "Flexor carpi radialis", "Humeral head of flexor carpi ulnaris", "Ulnar head of flexor carpi ulnaris",
        "Humero-ulnar head of flexor digitorum superficialis", "Radial head of flexor digitorum superficialis",
        "Flexor digitorum profundus", "Flexor pollicis longus", "Palmaris longus muscle",
        "Superficial head of pronator teres", "Deep head of pronator teres", "Pronator quadratus",
    ],
    "forearm extensors": [
        "Extensor carpi radialis longus", "Extensor carpi radialis brevis", "Extensor digitorum",
        "Extensor digiti minimi", "Humeral head of extensor carpi ulnaris", "Ulnar head of extensor carpi ulnaris",
        "Abductor pollicis longus", "Extensor pollicis brevis", "Extensor pollicis longus", "Extensor indicis",
        "Supinator",
    ],
    "upper traps": ["Descending part of trapezius muscle", "Levator scapulae"],
    "mid traps": ["Transverse part of trapezius muscle", "Ascending part of trapezius muscle",
                  "Rhomboid major muscle", "Rhomboid minor muscle"],
    "lats": ["Latissimus dorsi muscle", "Teres major muscle"],
    "serratus": ["Serratus anterior muscle"],
    "upper abs": ["Rectus abdominis muscle@upper"],
    "lower abs": ["Rectus abdominis muscle@lower", "Pyramidalis muscle"],
    "obliques": ["External abdominal oblique muscle", "Internal abdominal oblique muscle"],
    "lower back": ["Iliocostalis lumborum muscle", "Iliocostalis thoracis muscle", "Longissimus thoracis muscle",
                   "Multifidus lumborum muscle", "Multifidus thoracis muscle", "Quadratus lumborum muscle",
                   "Spinalis thoracis muscle", "Serratus posterior inferior muscle"],
    "hip flexors": ["Psoas major", "Iliacus muscle", "Sartorius muscle"],
    "glutes": ["Gluteus maximus muscle"],
    "glute medius": ["Gluteus medius muscle", "Gluteus minimus muscle", "Tensor fasciae latae", "Piriformis muscle"],
    "quads": ["Rectus femoris muscle", "Vastus lateralis muscle", "Vastus medialis muscle", "Vastus intermedius muscle"],
    "adductors": ["Adductor longus", "Adductor brevis", "Adductor magnus", "(Adductor minimus)", "Gracilis muscle",
                  "Pectineus muscle"],
    "hamstrings": ["Long head of biceps femoris", "Short head of biceps femoris", "Semitendinosus muscle",
                   "Semimembranosus muscle"],
    "calves": ["Lateral head of gastrocnemius", "Medial head of gastrocnemius", "Soleus muscle", "Plantaris muscle"],
    "tibialis": ["Tibialis anterior muscle", "Extensor digitorum longus", "Extensor hallucis longus",
                 "Fibularis longus muscle", "Fibularis brevis muscle", "Fibularis tertius muscle"],
}

# Tendon spot -> sources. "Muscle:o" is that muscle's origin patch, "Muscle:e" its insertion patch,
# a bare name is a whole mesh (a real tendon, a retinaculum, or a rotator cuff muscle).
TENDON_SPOTS = {
    "finger pulleys": ["Flexor digitorum superficialis:e", "Flexor digitorum profundus:e"],
    "wrist tendons": ["Flexor retinaculum of wrist", "Extensor retinaculum of wrist", "Flexor carpi radialis:e",
                      "Flexor carpi ulnaris:e", "Extensor carpi radialis longus:e", "Extensor carpi radialis brevis:e"],
    "medial elbow": ["Flexor digitorum superficialis:o", "Flexor carpi radialis:o", "Palmaris longus muscle:o",
                     "Humeral head of flexor carpi ulnaris:o", "Superficial head of pronator teres:o"],
    "lateral elbow": ["Extensor carpi radialis brevis:o", "Extensor carpi radialis longus:o", "Extensor digitorum:o",
                      "Humeral head of extensor carpi ulnaris:o", "Supinator:o"],
    "biceps tendon": ["Long head of biceps brachii:e", "Short head of biceps brachii:e", "Biceps brachii muscle:e"],
    "triceps tendon": ["Long head of triceps brachii:e", "Lateral head of triceps brachii:e",
                       "Medial head of triceps brachii:e", "Triceps brachii muscle:e"],
    "shoulder tendon": ["Supraspinatus muscle", "Infraspinatus muscle", "Teres minor muscle", "Subscapularis muscle",
                        "Supraspinatus muscle:e", "Infraspinatus muscle:e", "Long head of biceps brachii:o"],
    "hip flexor tendon": ["Psoas major:e", "Iliacus muscle:e", "Iliopsoas:e", "Inguinal ligament"],
    "patellar tendon": ["Rectus femoris muscle:e", "Vastus lateralis muscle:e", "Vastus medialis muscle:e",
                        "Quadriceps femoris muscle:e", "Medial patellar retinaculum", "Lateral patellar retinaculum",
                        "Patellar ligament"],
    "hamstring tendon": ["Long head of biceps femoris:o", "Semitendinosus muscle:o", "Semimembranosus muscle:o",
                         "Biceps femoris muscle:e"],
    "achilles tendon": ["Calcaneal tendon", "Triceps surae muscle:e"],
}

CONTEXT_SKIP = re.compile(
    r"bursa|sheath|pharyn|laryn|arytenoid|tongue|glossus|palat|uvula|oculi|tarsus|crico|thyro|stapedius|tympani|"
    r"palpebr|common tendinous ring|rectus muscle$|oblique muscle$|anal|coccyg|pubo|levator ani|iliococcyg|"
    r"diaphragm|intercostal|transversus thoracis|rotatores|interspinales|intertransvers|levatores", re.I)

SIDES = {"l": "left", "r": "right"}


def side_split(name):
    m = re.match(r"^(.*)\.([lr])$", name)
    return (m.group(1), SIDES[m.group(2)]) if m else (name, None)


def patch_split(name):
    """'Supraspinatus muscle.e2l' -> ('Supraspinatus muscle', 'e', 'left')."""
    m = re.match(r"^(.*)\.([oe])\d*([lr])$", name)
    return (m.group(1), m.group(2), SIDES[m.group(3)]) if m else None


def import_glb(path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    for o in new:
        if o.type == "MESH":
            o.data = o.data.copy()  # instanced meshes would share edits
    return [o for o in new if o.type == "MESH"]


def flatten(objs):
    for o in objs:
        mw = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = mw
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)


def join(objs, name):
    objs = [o for o in objs if o and o.name in bpy.data.objects]
    if not objs:
        return None
    if len(objs) > 1:
        bpy.ops.object.select_all(action="DESELECT")
        for o in objs:
            o.select_set(True)
        bpy.context.view_layer.objects.active = objs[0]
        bpy.ops.object.join()
    o = objs[0]
    o.name = name
    o.data.name = name
    return o


def copy(o):
    c = o.copy()
    c.data = o.data.copy()
    bpy.context.scene.collection.objects.link(c)
    return c


def decimate(o, ratio):
    if ratio >= 1 or len(o.data.polygons) < 400:
        return
    mod = o.modifiers.new("dec", "DECIMATE")
    mod.ratio = ratio
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.modifier_apply(modifier=mod.name)


def split_rectus(o):
    """Upper and lower abs: cut rectus abdominis at the navel, a little above the middle."""
    zs = [v.co.z for v in o.data.vertices]
    cut = min(zs) + (max(zs) - min(zs)) * 0.45
    up = copy(o)
    for ob, keep_above in ((up, True), (o, False)):
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        geom = bm.verts[:] + bm.edges[:] + bm.faces[:]
        bmesh.ops.bisect_plane(bm, geom=geom, plane_co=(0, 0, cut), plane_no=(0, 0, 1),
                               clear_inner=keep_above, clear_outer=not keep_above)
        bm.to_mesh(ob.data)
        bm.free()
    return up, o


def trim_sheath(o, rectus):
    """The obliques' meshes carry the sheet that wraps the front of the abs. Cut what lies over
    rectus abdominis, so the abs underneath show and can be clicked."""
    xs = [abs(v.co.x) for r in rectus for v in r.data.vertices]
    zs = [v.co.z for r in rectus for v in r.data.vertices]
    ys = [v.co.y for r in rectus for v in r.data.vertices]
    if not xs:
        return
    edge, lo, hi, back = max(xs) + 0.004, min(zs), max(zs), sum(ys) / len(ys) + 0.01
    bm = bmesh.new()
    bm.from_mesh(o.data)
    cut = [f for f in bm.faces if abs(f.calc_center_median().x) < edge and lo < f.calc_center_median().z < hi
           and f.calc_center_median().y < back]
    bmesh.ops.delete(bm, geom=cut, context="FACES")
    bm.to_mesh(o.data)
    bm.free()


def tendon_tint(o, kd, reach):
    """A vertex colour that goes from muscle (0) to tendon (1) near the attachment patches."""
    mesh = o.data
    attr = mesh.color_attributes.new("tendon", "FLOAT_COLOR", "POINT")
    for i, v in enumerate(mesh.vertices):
        if kd is None:
            attr.data[i].color = (0.0, 0.0, 0.0, 1.0)
            continue
        _, _, d = kd.find(v.co)
        t = 0.0 if d is None else max(0.0, min(1.0, 1.0 - (d - 0.002) / reach)) ** 1.5
        attr.data[i].color = (t, t, t, 1.0)


def material(name):
    return bpy.data.materials.get(name) or bpy.data.materials.new(name)


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    muscles = []
    for f in ("muscular-1", "muscular-2", "muscular-3", "muscular-4"):
        muscles += import_glb(os.path.join(SRC, f + ".glb"))
    patches = import_glb(os.path.join(SRC, "insertions.glb"))
    skin = import_glb(os.path.join(SRC, "regions.glb"))
    bones = import_glb(os.path.join(SRC, "skeletal.glb"))
    every = muscles + patches + skin + bones
    flatten(every)
    for o in list(bpy.data.objects):
        if o.type != "MESH":
            bpy.data.objects.remove(o)

    muscle_names = [o.name for o in muscles]
    patch_names = [o.name for o in patches]
    skin_names = [o.name for o in skin]
    bone_names = [o.name for o in bones]
    by_name = {o.name: o for o in muscles}
    patch_of = {}
    for o in patches:
        p = patch_split(o.name)
        if p:
            patch_of.setdefault((p[0], p[1], p[2]), []).append(o)

    # Each muscle whitens toward its own attachment patches, so the tendon end reads as tendon.
    # Long-tendon muscles (forearm, shin, fingers, toes) reach further along themselves.
    for o in muscles:
        base, side = side_split(o.name)
        own = [p for kind in "oe" for p in patch_of.get((base, kind, side), [])]
        pts = [v.co.copy() for p in own for v in p.data.vertices]
        kd = None
        if pts:
            kd = KDTree(len(pts))
            for i, co in enumerate(pts):
                kd.insert(co, i)
            kd.balance()
        far = re.search(r"extensor|flexor|tibialis|fibularis|palmaris|plantaris|pollicis|hallucis|digitorum|"
                        r"carpi|biceps brachii|semitendinosus|gracilis|sartorius|gastrocnemius|soleus", base, re.I)
        tendon_tint(o, kd, 0.05 if far else 0.018)

    used = set()
    out = []
    rectus = {}
    for side_key in ("l", "r"):
        o = bpy.data.objects.get(f"Rectus abdominis muscle.{side_key}")
        if o:
            used.add(o.name)
            rectus[SIDES[side_key]] = dict(zip(("upper", "lower"), split_rectus(o)))

    rect = [p for side in rectus.values() for p in side.values()]
    for n in ("External abdominal oblique muscle", "Internal abdominal oblique muscle", "Transversus abdominis muscle"):
        for k in "lr":
            o = bpy.data.objects.get(f"{n}.{k}")
            if o:
                trim_sheath(o, rect)

    for spot, names in MUSCLE_SPOTS.items():
        for side in ("left", "right"):
            parts = []
            for n in names:
                if "@" in n:
                    piece = rectus.get(side, {}).get(n.split("@")[1])
                    if piece:
                        parts.append(piece)
                    continue
                o = None if f"{n}.{side[0]}" in used else bpy.data.objects.get(f"{n}.{side[0]}")
                if o and o.name not in used:
                    used.add(o.name)
                    parts.append(o)
            ob = join(parts, f"{spot}|{side}|muscle")
            if ob:
                out.append(ob)

    tendon_objs = []
    for spot, srcs in TENDON_SPOTS.items():
        for side in ("left", "right"):
            parts = []
            for s in srcs:
                if ":" in s:
                    base, kind = s.split(":")
                    parts += [copy(p) for p in patch_of.get((base, kind, side), [])]
                else:
                    o = None if f"{s}.{side[0]}" in used else bpy.data.objects.get(f"{s}.{side[0]}")
                    if o and o.name not in used:
                        used.add(o.name)
                        parts.append(o)
            ob = join(parts, f"{spot}|{side}|tendon")
            if ob:
                tendon_objs.append(ob)
    out += tendon_objs

    live = lambda names: [bpy.data.objects[n] for n in names if n in bpy.data.objects]
    context = [o for o in live(muscle_names) if o.name not in used
               and not CONTEXT_SKIP.search(side_split(o.name)[0])]
    keep = {o.name for o in context}
    for o in live(muscle_names):
        if o.name not in keep and o.name not in used:
            bpy.data.objects.remove(o)
    for o in live(patch_names):
        bpy.data.objects.remove(o)

    ctx = join(context, "context|none|muscle")
    if ctx:
        ctx.data.materials.clear()
        ctx.data.materials.append(material("context"))
        decimate(ctx, 0.12)
    sk = join(live(skin_names), "skin|none|skin")
    sk.data.materials.clear()
    sk.data.materials.append(material("skin"))
    bpy.context.view_layer.objects.active = sk
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.remove_doubles(threshold=0.002)
    bpy.ops.object.mode_set(mode="OBJECT")
    decimate(sk, 0.15)
    bn = join(live(bone_names), "bones|none|bone")
    bn.data.materials.clear()
    bn.data.materials.append(material("bone"))
    decimate(bn, 0.08)

    for o in out:
        o.data.materials.clear()
        o.data.materials.append(material("tendon" if o.name.endswith("|tendon") else "muscle"))
        decimate(o, 0.3 if o.name.endswith("|tendon") else 0.16)

    for o in bpy.data.objects:
        if o.type == "MESH":
            bpy.context.view_layer.objects.active = o
            for p in o.data.polygons:
                p.use_smooth = True
    print("MESHES", len([o for o in bpy.data.objects if o.type == "MESH"]),
          "TRIS", sum(len(o.data.polygons) for o in bpy.data.objects if o.type == "MESH"))
    missing = [f"{s}|{side}" for s in list(MUSCLE_SPOTS) + list(TENDON_SPOTS) for side in ("left", "right")
               if not any(o.name.startswith(f"{s}|{side}|") for o in bpy.data.objects)]
    print("MISSING", missing)
    bpy.ops.export_scene.gltf(filepath=OUT, export_format="GLB", export_draco_mesh_compression_enable=True,
                              export_draco_mesh_compression_level=7, export_draco_position_quantization=14,
                              export_draco_normal_quantization=8, export_draco_color_quantization=8,
                              export_materials="PLACEHOLDER", export_vertex_color="ACTIVE",
                              export_all_vertex_colors=True, export_texcoords=False, export_apply=True)
    print("WROTE", OUT, os.path.getsize(OUT))


main()
