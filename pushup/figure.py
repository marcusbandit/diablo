import functools
import math

try:
    import cairo
except ImportError:
    cairo = None

W, H = 96, 64
GROUND = 6

THIGH, SHIN, FOOT = 11, 11, 4
STEP = 1.5
LIMB = 1.5
TORSO, NECK, HEAD = 15, 2, 4
UPPER, FORE = 9, 9
ARM, LEG = UPPER + FORE, THIGH + SHIN
SHOULDER_HALF = 4.2
HIP_HALF = 2.8

FG = (0.933, 0.949, 0.961)
FAR = (0.520, 0.565, 0.615)
PROP = (0.329, 0.365, 0.404)
PROP_TOP = (0.415, 0.455, 0.502)
FLOOR = (0.227, 0.255, 0.286)
SHADOW = (0.145, 0.165, 0.190)
HOLD = (0.610, 0.655, 0.705)
HOLD_EDGE = (0.235, 0.262, 0.292)
HARNESS = (0.090, 0.104, 0.120)
ROPE = (0.760, 0.790, 0.820)

ISO_YAW = math.radians(30)
ISO_PITCH = math.radians(22)
COS_Y, SIN_Y = math.cos(ISO_YAW), math.sin(ISO_YAW)
COS_P, SIN_P = math.cos(ISO_PITCH), math.sin(ISO_PITCH)


def rgb(hexcolor):
    h = hexcolor.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def mix(a, b, t):
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def polar(p, length, deg):
    a = math.radians(deg)
    return (p[0] + length * math.cos(a), p[1] + length * math.sin(a))


def vadd(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def vsub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def vscale(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def vdot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def vlen(a):
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def vnorm(a):
    n = vlen(a)
    return (a[0] / n, a[1] / n, a[2] / n) if n > 1e-6 else (0.0, 1.0, 0.0)


def project(pt, yaw=ISO_YAW, pitch=ISO_PITCH):
    x, y, z = pt[0] - 48.0, pt[1], pt[2]
    cy, sy = (COS_Y, SIN_Y) if yaw == ISO_YAW else (math.cos(yaw), math.sin(yaw))
    cp, sp = (COS_P, SIN_P) if pitch == ISO_PITCH else (math.cos(pitch), math.sin(pitch))
    u = x * cy - z * sy
    depth = x * sy + z * cy
    v = y * cp - depth * sp
    return (48.0 + u, H - GROUND - 6.0 - v), depth


def two_bone(root, target, l1, l2, bend):
    dx, dy = target[0] - root[0], target[1] - root[1]
    d = max(abs(l1 - l2) + 1e-3, min(l1 + l2 - 1e-3, math.hypot(dx, dy)))
    base = math.atan2(dy, dx)
    off = math.acos(max(-1.0, min(1.0, (l1 * l1 + d * d - l2 * l2) / (2 * l1 * d))))
    mid = (root[0] + l1 * math.cos(base + bend * off), root[1] + l1 * math.sin(base + bend * off))
    end = polar(mid, l2, math.degrees(math.atan2(target[1] - mid[1], target[0] - mid[0])))
    return mid, end


def two_bone_3d(root, target, l1, l2, pole):
    diff = vsub(target, root)
    dist = vlen(diff)
    d = max(abs(l1 - l2) + 1e-3, min(l1 + l2 - 1e-3, dist))
    dir_v = vnorm(diff)
    proj = vdot(pole, dir_v)
    perp = vsub(pole, vscale(dir_v, proj))
    if vlen(perp) < 1e-4:
        perp = (0.0, 1.0, 0.0) if abs(dir_v[1]) < 0.9 else (1.0, 0.0, 0.0)
        perp = vsub(perp, vscale(dir_v, vdot(perp, dir_v)))
    perp = vnorm(perp)
    along = (l1 * l1 + d * d - l2 * l2) / (2.0 * d)
    h = math.sqrt(max(0.0, l1 * l1 - along * along))
    mid = vadd(root, vadd(vscale(dir_v, along), vscale(perp, h)))
    end_dir = vnorm(vsub(target, mid))
    end = vadd(mid, vscale(end_dir, l2))
    return mid, end


def ease(t):
    return 0.5 - 0.5 * math.cos(math.pi * t)


def lerp(a, b, t):
    if isinstance(a, (tuple, list)):
        return tuple(lerp(x, y, t) for x, y in zip(a, b))
    return a + (b - a) * t


def angle_lerp(a, b, t):
    return a + ((b - a + 180) % 360 - 180) * t


UPRIGHT = {"elbows": (-1, -1), "knees": (1, 1)}
SUPINE = {"elbows": (1, 1), "knees": (-1, -1)}
BASE = {
    "head": None, "toes": (0, 0), "far": (1.5, 0), "fold": 0, "curl": 0,
    "hand_z": (SHOULDER_HALF, -SHOULDER_HALF),
    "foot_z": (HIP_HALF, -HIP_HALF),
    "elbow_flare": 0.28,
    "knee_flare": 0.12,
}


def pose(supine=False, **kw):
    p = dict(BASE)
    p.update(SUPINE if supine else UPRIGHT)
    p.update(kw)
    return p


def blend(a, b, t, lift=0.45):
    out = {}
    for k in a:
        if k in ("elbows", "knees", "far"):
            out[k] = a[k] if t < 0.5 else b[k]
        elif k == "torso":
            out[k] = angle_lerp(a[k], b[k], t)
        elif k == "head":
            ha = a[k] if a[k] is not None else a["torso"]
            hb = b[k] if b[k] is not None else b["torso"]
            out[k] = angle_lerp(ha, hb, t)
        elif k == "toes":
            out[k] = tuple(angle_lerp(x, y, t) for x, y in zip(a[k], b[k]))
        elif k == "hands":
            out[k] = tuple(blend_target(x, y, t) for x, y in zip(a[k], b[k]))
        elif k == "feet":
            out[k] = tuple(lifted(x, y, t, lift) if lift else blend_target(x, y, t) for x, y in zip(a[k], b[k]))
        else:
            out[k] = lerp(a[k], b[k], t)
    return out


def blend_target(a, b, t):
    if isinstance(a[0], str) and a[0] == b[0]:
        if a[0] in ("arm", "leg"):
            return (a[0], angle_lerp(a[1], b[1], t), lerp(a[2], b[2], t))
        return (a[0], lerp(a[1], b[1], t), lerp(a[2], b[2], t))
    if isinstance(a[0], str) or isinstance(b[0], str):
        return ("mix", a, b, t)
    return lerp(a, b, t)


def lifted(a, b, t, lift=0.45):
    if isinstance(a[0], str) or isinstance(b[0], str) or abs(b[0] - a[0]) < STEP:
        return blend_target(a, b, t)
    out = lerp(a, b, ease(min(1, max(0, (t - 0.2) / 0.6))))
    return (out[0], out[1] + min(6, lift * abs(b[0] - a[0])) * math.sin(math.pi * t))


def tip(x, angle, y=0):
    return polar((x, y), FOOT, angle + 180)


def resolve(target, root, hip, shoulder, torso):
    if target[0] == "mix":
        _, a, b, t = target
        return lerp(resolve(a, root, hip, shoulder, torso), resolve(b, root, hip, shoulder, torso), t)
    if isinstance(target[0], str):
        kind, a, b = target
        if kind == "torso":
            return polar(lerp(hip, shoulder, a), b, torso - 90)
        return polar(root, b, a)
    return target


class Move:
    def __init__(self, frames, work=(), view="side", props=(), plate=False, glide=False, lift=0.45, yaw=None, pitch=ISO_PITCH):
        self.frames, self.work, self.view, self.props, self.plate = frames, set(work), view, props, plate
        self.glide, self.lift, self.yaw, self.pitch = glide, lift, yaw, pitch
        self.period = sum(h + m for _, h, m in frames)

    def at(self, t):
        t %= self.period
        for i, (p, hold, move) in enumerate(self.frames):
            if t < hold:
                return p
            t -= hold
            if t < move:
                return blend(p, self.frames[(i + 1) % len(self.frames)][0], ease(t / move), 0 if self.glide else self.lift)
            t -= move
        return self.frames[0][0]

    def body(self, t):
        return skeleton_3d(self.at(t), self.view == "front")


class Route(Move):
    """A climb. Each frame is (body, hold, move): hands and feet are spots on the wall, named or free.

    A hand or foot whose spot is the same in two frames stays on it, the others swing off the wall and over.
    rise is how far the climber gets in one loop; the camera goes up with them, so the loop has no seam."""

    def __init__(self, frames, wall, spots, spare=(), rise=0, floor=True, rope=None, **kw):
        super().__init__(frames, **kw)
        self.hold_size = (5, 2) if rise else (5, 3)
        self.wall, self.spots, self.spare, self.rise, self.floor, self.rope = wall, spots, spare, rise, floor, rope

    def point(self, spot):
        if isinstance(spot, str):
            spot = (spot, 0)
        if isinstance(spot[0], str):
            name, up = spot
            y, z = self.spots[name]
            return (wall_face(self.wall, y + up * self.rise), y + up * self.rise, z)
        return spot

    def lifted_by(self, t):
        return self.rise * (t % self.period) / self.period

    def holds(self, t):
        """Every hold in view, and whether this climb uses it."""
        low = self.lifted_by(t)
        rounds = range(-3, 7) if self.rise else (0,)
        for used, spots in ((False, self.spare), (True, self.spots.values())):
            for y, z in spots:
                for up in rounds:
                    at = y + up * self.rise
                    yield (wall_face(self.wall, at), at - low, z), used

    def step(self, t):
        """The frame in play, the next one, and how far between them."""
        t %= self.period
        for i, (frame, hold, move) in enumerate(self.frames):
            last = i + 1 == len(self.frames)
            nxt = self.frames[0][0] if last else self.frames[i + 1][0]
            if t < hold:
                return frame, nxt, 0.0, last
            t -= hold
            if t < move:
                return frame, nxt, (t / move) ** 2 if nxt.get("fall") else ease(t / move), last
            t -= move
        return self.frames[0][0], self.frames[0][0], 0.0, False

    def limb_ends(self, t):
        a, b, u, last = self.step(t)
        low, climbed = self.lifted_by(t), self.rise if last else 0
        out = {}
        for part in ("hands", "feet"):
            for side in (0, 1):
                p, q = self.point(a[part][side]), self.point(b[part][side])
                q = (q[0], q[1] + climbed, q[2])
                moving = vlen(vsub(p, q)) > 0.01 and 0 < u < 1
                at = lerp(p, q, u)
                if moving and not b.get("fall"):
                    at = (at[0] - (3 if part == "hands" else 2) * math.sin(math.pi * u), at[1], at[2])
                out[part, side] = ((at[0], at[1] - low, at[2]), moving)
        return out

    def body(self, t):
        a, b, u, last = self.step(t)
        low, climbed = self.lifted_by(t), self.rise if last else 0

        def now(key):
            return lerp(a.get(key, ROUTE_BASE[key]), b.get(key, ROUTE_BASE[key]), u)

        hx, hy, hz = a["hip"]
        nx, ny, nz = b["hip"]
        hip = lerp((hx, hy, hz), (nx, ny + climbed, nz), u)
        hip = (hip[0], hip[1] - low, hip[2])
        ends_now = self.limb_ends(t)
        flat, bend, knees = now("flat"), now("bend"), now("knees")
        hands = [ends_now["hands", side][0] for side in (0, 1)]
        toes = [ends_now["feet", side][0] for side in (0, 1)]
        ankles = [vadd(toe, vscale(vnorm((-1.0, 0.15 * (1 - flat), -0.35 * sign)), FOOT))
                  for toe, sign in zip(toes, (1, -1))]
        return figure_in_space(hip, [now(k) for k in ("back", "side", "turn", "look")], hands, ankles, toes,
                               [(-0.35, -1.0, 0.7 * sign) for sign in (1, -1)],
                               [(*bend, knees * sign) for sign in (1, -1)])


def figure_in_space(hip, angles, hands, ankles, toes, elbows, knees):
    """The figure from points in space. Angles in degrees: back leans away from the way it faces, side leans
    to its right, turn swings the shoulders, look tips the head forward. Elbows and knees point at their poles."""
    back, side_lean, turn, look = map(math.radians, angles)
    up = (-math.sin(back), math.cos(back) * math.cos(side_lean), math.cos(back) * math.sin(side_lean))
    right = (-math.sin(turn), -math.sin(side_lean), math.cos(turn) * math.cos(side_lean))
    right = vnorm(vsub(right, vscale(up, vdot(right, up))))
    ahead = (up[1] * right[2] - up[2] * right[1], up[2] * right[0] - up[0] * right[2],
             up[0] * right[1] - up[1] * right[0])
    shoulder = vadd(hip, vscale(up, TORSO))
    gaze = vnorm(vadd(vscale(up, math.cos(look)), vscale(ahead, math.sin(look))))
    neck = vadd(shoulder, vscale(gaze, NECK))
    limbs = {}
    for side, sign in ((0, 1), (1, -1)):
        sh = vadd(shoulder, vscale(right, sign * SHOULDER_HALF))
        hp = vadd(hip, vscale(right, sign * HIP_HALF))
        elbow, wrist = two_bone_3d(sh, hands[side], UPPER, FORE, elbows[side])
        knee, ankle = two_bone_3d(hp, ankles[side], THIGH, SHIN, knees[side])
        limbs[side] = {"arm": [sh, elbow, wrist], "leg": [hp, knee, ankle, toes[side]]}
    return {"hip": hip, "shoulder": shoulder, "neck": neck, "head": vadd(neck, vscale(gaze, HEAD)), "limbs": limbs}


class Posed(Move):
    """A move posed in space, for what a side view cannot show. The figure faces +x; right is +z.

    Frames are space(...) shapes. A pair of points is (right, left); foot is (out, up) in degrees."""

    def at(self, t):
        t %= self.period
        for i, (a, hold, move) in enumerate(self.frames):
            if t < hold:
                return a
            t -= hold
            if t < move:
                b, u = self.frames[(i + 1) % len(self.frames)][0], ease(t / move)
                return {k: lerp(a[k], b[k], u) for k in a}
            t -= move
        return self.frames[0][0]

    def body(self, t):
        p = self.at(t)
        toes = []
        for (x, y, z), (out, lift), sign in zip(p["ankles"], p["foot"], (1, -1)):
            out, lift = math.radians(out), math.radians(lift)
            toes.append((x + FOOT * math.cos(out) * math.cos(lift), y + FOOT * math.sin(lift),
                         z + sign * FOOT * math.sin(out) * math.cos(lift)))
        return figure_in_space(p["hip"], p["lean"], p["hands"], p["ankles"], toes, p["elbows"], p["knees"])


def both(x, y, z):
    return (x, y, z), (x, y, -z)


def space(hip, ankles, hands, lean=(0, 0, 0, 0), foot=(20, -10), elbows=both(-0.5, -1, 0.6), knees=both(1, 0.4, 0.5)):
    foot = foot if isinstance(foot[0], tuple) else (foot, foot)
    return {"hip": hip, "ankles": ankles, "hands": hands, "lean": lean, "foot": foot, "elbows": elbows, "knees": knees}


ROUTE_BASE = {"back": 0, "side": 0, "turn": 0, "look": 0, "knees": 1.1, "bend": (0.5, 0.35), "flat": 0}


def wall_face(wall, y):
    return wall[0] - wall[1] * y


def skeleton(p, front=False):
    hip, torso = p["hip"], p["torso"]
    squash = math.cos(math.radians(p["fold"])) if front else 1
    shoulder = polar(hip, TORSO * squash, torso)
    head_angle = p["head"] if p["head"] is not None else torso
    neck = polar(shoulder, NECK * squash, head_angle)
    head = polar(neck, HEAD * max(squash, 0.6), head_angle)
    limbs = {}
    for side in (0, 1):
        spread = (-1 if side == 0 else 1) if front else 0
        sh = polar(shoulder, 3 * spread, torso - 90) if front else shoulder
        hp = polar(hip, 2 * spread, torso - 90) if front else hip
        hand = resolve(p["hands"][side], sh, hip, shoulder, torso)
        foot = resolve(p["feet"][side], hp, hip, shoulder, torso)
        elbow, wrist = two_bone(sh, hand, UPPER, FORE, p["elbows"][side])
        knee, ankle = two_bone(hp, foot, THIGH, SHIN, p["knees"][side])
        toe = polar(ankle, FOOT, p["toes"][side])
        limbs[side] = {"arm": [sh, elbow, wrist], "leg": [hp, knee, ankle, toe]}
    return {"hip": hip, "shoulder": shoulder, "neck": neck, "head": head, "limbs": limbs}


def skeleton_3d(p, front=False):
    sk2 = skeleton(p, front)
    if front:
        hip3 = (sk2["hip"][0], sk2["hip"][1], 0.0)
        sh3 = (sk2["shoulder"][0], sk2["shoulder"][1], 0.0)
        neck3 = (sk2["neck"][0], sk2["neck"][1], 0.0)
        head3 = (sk2["head"][0], sk2["head"][1], 0.0)
        limbs3 = {}
        for side in (0, 1):
            arm2 = sk2["limbs"][side]["arm"]
            leg2 = sk2["limbs"][side]["leg"]
            limbs3[side] = {
                "arm": [(q[0], q[1], 0.0) for q in arm2],
                "leg": [(q[0], q[1], 0.0) for q in leg2],
            }
        return {"hip": hip3, "shoulder": sh3, "neck": neck3, "head": head3, "limbs": limbs3}

    hip3 = (sk2["hip"][0], sk2["hip"][1], 0.0)
    sh3 = (sk2["shoulder"][0], sk2["shoulder"][1], 0.0)
    neck3 = (sk2["neck"][0], sk2["neck"][1], 0.0)
    head3 = (sk2["head"][0], sk2["head"][1], 0.0)
    hand_z = p.get("hand_z", (SHOULDER_HALF, -SHOULDER_HALF))
    foot_z = p.get("foot_z", (HIP_HALF, -HIP_HALF))
    ef = float(p.get("elbow_flare", 0.28))
    kf = float(p.get("knee_flare", 0.12))
    limbs3 = {}
    for side in (0, 1):
        z_sign = 1.0 if side == 0 else -1.0
        sh_s = (sh3[0], sh3[1], SHOULDER_HALF * z_sign)
        hp_s = (hip3[0], hip3[1], HIP_HALF * z_sign)
        arm2 = sk2["limbs"][side]["arm"]
        leg2 = sk2["limbs"][side]["leg"]
        hand3 = (arm2[2][0], arm2[2][1], hand_z[side])
        foot3 = (leg2[2][0], leg2[2][1], foot_z[side])
        toe3 = (leg2[3][0], leg2[3][1], foot_z[side])

        e_mid2 = lerp(arm2[0], arm2[2], 0.5)
        e_vec2 = (arm2[1][0] - e_mid2[0], arm2[1][1] - e_mid2[1])
        if math.hypot(*e_vec2) < 1e-3:
            ang = math.atan2(arm2[2][1] - arm2[0][1], arm2[2][0] - arm2[0][0]) + p["elbows"][side] * math.pi / 2
            e_vec2 = (math.cos(ang), math.sin(ang))
        el_len = max(1.0, math.hypot(*e_vec2))
        e_pole = (e_vec2[0] / el_len, e_vec2[1] / el_len, z_sign * ef)
        elbow3, wrist3 = two_bone_3d(sh_s, hand3, UPPER, FORE, e_pole)

        k_mid2 = lerp(leg2[0], leg2[2], 0.5)
        k_vec2 = (leg2[1][0] - k_mid2[0], leg2[1][1] - k_mid2[1])
        if math.hypot(*k_vec2) < 1e-3:
            ang = math.atan2(leg2[2][1] - leg2[0][1], leg2[2][0] - leg2[0][0]) + p["knees"][side] * math.pi / 2
            k_vec2 = (math.cos(ang), math.sin(ang))
        kn_len = max(1.0, math.hypot(*k_vec2))
        k_pole = (k_vec2[0] / kn_len, k_vec2[1] / kn_len, z_sign * kf)
        knee3, ankle3 = two_bone_3d(hp_s, foot3, THIGH, SHIN, k_pole)

        limbs3[side] = {"arm": [sh_s, elbow3, wrist3], "leg": [hp_s, knee3, ankle3, toe3]}
    waist = polar(lerp(sk2["hip"], sk2["shoulder"], 0.45), p.get("curl", 0), p["torso"] + 90)
    return {"hip": hip3, "waist": (*waist, 0.0), "shoulder": sh3, "neck": neck3, "head": head3, "limbs": limbs3}


def fill_disc(c, cx, cy, r2, reach):
    for dy in range(-reach, reach + 1):
        for dx in range(-reach, reach + 1):
            if dx * dx + dy * dy <= r2:
                c.rectangle(cx + dx, cy + dy, 1, 1)
    c.fill()


def solids(props):
    out = []
    for kind, *a in props:
        if kind in ("box", "pad"):
            x0, x1, h = a
            out.append((x0, x1, 0, h, -10, 10))
        elif kind in ("chair", "table"):
            x0, x1, h = a[:3]
            z0, z1 = a[3:] or ((-9, 9) if kind == "chair" else (-12, 12))
            out.append((x0, x1, h - 2, h, z0, z1))
            for lx in (x0, x1 - 2) if kind == "chair" else (x0,):
                for lz in (z0, z1 - 2):
                    out.append((lx, lx + 2, 0, h - 2, lz, lz + 2))
            if kind == "chair":
                out.append((x0, x0 + 2, h, h + 13, z0, z1))
        elif kind == "rails":
            x0, x1, h, z = a
            for side in (-z, z):
                for lx in (x0, x1 - 2):
                    out.append((lx, lx + 2, 0, h - 2, side - 1, side + 1))
                out.append((x0, x1, h - 2, h, side - 1, side + 1))
        elif kind == "pull-up bar":
            x, h, z = a
            for side in (-z, z):
                out.append((x - 1, x + 1, h, h + 16, side - 1, side + 1))
            out.append((x - 1, x + 1, h - 2, h, -z - 1, z + 1))
        elif kind == "wall":
            out.append((a[0] - 3, a[0], 0, 50, -12, 12))
    return out


def wall_faces(wall, yaw):
    """A climbing wall: foot x, lean toward the climber per unit up, bottom, top, half its width, thickness."""
    _, _, low, high, half, thick = wall
    a, b = wall_face(wall, low), wall_face(wall, high)
    shown = 0 if yaw < 0 else thick
    return (
        ([(a, low, half), (a + thick, low, half), (b + thick, high, half), (b, high, half)], PROP),
        ([(a + shown, low, -half), (a + shown, low, half), (b + shown, high, half), (b + shown, high, -half)],
         mix(PROP, SHADOW, 0.25)),
        ([(b, high, -half), (b + thick, high, -half), (b + thick, high, half), (b, high, half)], PROP_TOP),
    )


def box_faces(box, yaw):
    x0, x1, y0, y1, z0, z1 = box
    side = x1 if yaw >= 0 else x0
    return (
        ([(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], PROP),
        ([(side, y0, z0), (side, y0, z1), (side, y1, z1), (side, y1, z0)], mix(PROP, SHADOW, 0.25)),
        ([(x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1)], PROP_TOP),
    )


def nearness(pt, yaw, pitch):
    return project(pt, yaw, pitch)[1] * math.cos(pitch) + pt[1] * math.sin(pitch)


def face_plane(corners, yaw, pitch):
    """How near the camera a flat face is at each pixel, as (per x, per y, constant, lowest, highest)."""
    (ox, oy), (ax, ay), (bx, by) = (project(corners[i], yaw, pitch)[0] for i in (0, 1, 3))
    near = [nearness(q, yaw, pitch) for q in corners]
    ux, uy, vx, vy = ax - ox, ay - oy, bx - ox, by - oy
    det = ux * vy - uy * vx
    if abs(det) < 1e-6:
        return None
    du, dv = near[1] - near[0], near[3] - near[0]
    gx, gy = (du * vy - dv * uy) / det, (dv * ux - du * vx) / det
    return gx, gy, near[0] - gx * ox - gy * oy, min(near), max(near)


@functools.lru_cache(maxsize=64)
def prop_layer(props, yaw, pitch):
    """The solid equipment as one picture, and how near the camera each of its pixels is."""
    picture = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    paint = cairo.Context(picture)
    near = [None] * (W * H)
    walls = [a for kind, *a in props if kind == "climbing wall"]
    for faces in [box_faces(box, yaw) for box in solids(props)] + [wall_faces(wall, yaw) for wall in walls]:
        for corners, color in faces:
            mask, c = blank_mask()
            for q in corners:
                (px, py), _ = project(q, yaw, pitch)
                c.line_to(round(px), round(py))
            c.close_path()
            c.fill()
            plane = face_plane(corners, yaw, pitch)
            if plane is None:
                continue
            gx, gy, k, low, high = plane

            def hidden(i, x, y):
                d = max(low, min(high, gx * x + gy * y + k))
                if near[i] is not None and near[i] > d + 0.5:
                    return True
                near[i] = d
                return False

            cut(mask, (0, 0, W, H), hidden)
            paint.set_source_rgb(*color)
            paint.mask_surface(mask, 0, 0)
    return picture, near


def blank_mask():
    mask = cairo.ImageSurface(cairo.FORMAT_A8, W, H)
    c = cairo.Context(mask)
    c.set_antialias(cairo.ANTIALIAS_NONE)
    c.set_line_cap(cairo.LINE_CAP_ROUND)
    c.set_line_join(cairo.LINE_JOIN_ROUND)
    return mask, c


def cut(mask, area, hidden):
    mask.flush()
    data, stride = mask.get_data(), mask.get_stride()
    x0, y0, x1, y1 = area
    for y in range(max(0, y0), min(H, y1)):
        for x in range(max(0, x0), min(W, x1)):
            if data[y * stride + x] and hidden(y * W + x, x + 0.5, y + 0.5):
                data[y * stride + x] = 0
    mask.mark_dirty()


def behind_props(near, area, at):
    """Whether any equipment pixel in this area sits in front of the nearest of these points."""
    x0, y0, x1, y1 = area
    closest = min(d for _, _, d in at)
    return any(d is not None and d > closest + LIMB
               for y in range(max(0, y0), min(H, y1)) for d in near[y * W + max(0, x0):y * W + min(W, x1)])


def limb_nearness(at, x, y):
    best = None
    for (ax, ay, ad), (bx, by, bd) in zip(at, at[1:] or at):
        dx, dy = bx - ax, by - ay
        span = dx * dx + dy * dy
        t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / span)) if span else 0.0
        off = (ax + t * dx - x) ** 2 + (ay + t * dy - y) ** 2
        if best is None or off < best[0]:
            best = (off, ad + (bd - ad) * t)
    return best[1]


def draw_floor_3d(c, to3, front=False):
    c.set_source_rgb(*FLOOR)
    if front:
        for x in range(6, W - 6, 4):
            px, py = to3((x, 0, 0))
            c.rectangle(px, py, 2, 1)
        c.fill()
        return
    c.set_line_width(1)
    for z in (-14, 0, 14):
        p0, p1 = to3((16, 0, z)), to3((80, 0, z))
        c.move_to(*p0)
        c.line_to(*p1)
    for x in (16, 48, 80):
        p0, p1 = to3((x, 0, -14)), to3((x, 0, 14))
        c.move_to(*p0)
        c.line_to(*p1)
    c.stroke()


def draw_props_3d(cr, props, to3):
    for kind, *a in props:
        if kind == "bike":
            x0, x1, r = a
            cr.set_source_rgb(*PROP)
            cr.set_line_width(1)
            for x in (x0, x1):
                px, py = to3((x, r, 0))
                cr.arc(px, py, r, 0, 2 * math.pi)
                cr.stroke()
            pts = [(x0, r, 0), (x0 + 13, r, 0), (x0 + 9, 21, 0), (x0, r, 0)]
            cr.move_to(*to3(pts[0]))
            for q in pts[1:]:
                cr.line_to(*to3(q))
            cr.move_to(*to3((x0 + 13, r, 0)))
            cr.line_to(*to3((x1 - 4, 20, 0)))
            cr.line_to(*to3((x1, r, 0)))
            cr.move_to(*to3((x0 + 9, 21, 0)))
            cr.line_to(*to3((x1 - 4, 20, 0)))
            cr.line_to(*to3((x1 - 4, 23, 0)))
            cr.move_to(*to3((x1 - 4, 23, SHOULDER_HALF)))
            cr.line_to(*to3((x1 - 4, 23, -SHOULDER_HALF)))
            cr.move_to(*to3((x0 + 7, 21, 0)))
            cr.line_to(*to3((x0 + 12, 21, 0)))
            cr.stroke()
        elif kind == "water":
            h = a[0]
            cr.set_source_rgb(*PROP)
            for x in range(10, W - 10, 6):
                px, py = to3((x, h, 0))
                cr.rectangle(px, py, 3, 1)
                cr.rectangle(px + 3, py + 1, 3, 1)
            cr.fill()


def draw_route(c, move, t, sk, to3):
    for spot, used in move.holds(t):
        px, py = to3(spot)
        w, h = move.hold_size
        c.set_source_rgb(*(HOLD if used else PROP_TOP))
        c.rectangle(px - w // 2, py - h // 2, w, h)
        c.fill()
        c.set_source_rgb(*HOLD_EDGE)
        c.rectangle(px - w // 2, py - h // 2 + h - 1, w, 1)
        c.fill()
    if move.rope:
        waist = vadd(sk["hip"], (1.5, 1.5, 0))
        c.set_source_rgb(*ROPE)
        c.set_line_width(1)
        c.move_to(*to3(waist))
        c.line_to(*to3(move.rope))
        c.stroke()


def draw(cr, move, t, accent, scale=3, floor=True):
    small = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    c = cairo.Context(small)
    c.set_antialias(cairo.ANTIALIAS_NONE)
    c.set_line_cap(cairo.LINE_CAP_ROUND)
    c.set_line_join(cairo.LINE_JOIN_ROUND)

    front, route = move.view == "front", isinstance(move, Route)
    yaw = move.yaw if move.yaw is not None else (0.0 if front else ISO_YAW)
    floor = floor and (not route or move.floor)
    pitch = 0.0 if front else move.pitch

    def to3(pt):
        if front:
            return (round(pt[0]), round(H - GROUND - pt[1]))
        (px, py), _ = project(pt, yaw=yaw, pitch=pitch)
        return (round(px), round(py))

    def depth_of(pt):
        if front:
            return 0.0
        return project(pt, yaw=yaw, pitch=pitch)[1]

    if floor and not front and not route:
        # A camera that looks down more steeply pushes the near corner of the floor out of the picture.
        c.translate(0, min(0, H - 2 - to3((80, 0, 14))[1]))

    sk = move.body(t)
    hot = rgb(accent)
    hot_far = mix(hot, (0.08, 0.09, 0.1), 0.42)

    if floor:
        draw_floor_3d(c, to3, front)
    if not front and floor:
        c.set_source_rgb(*SHADOW)
        for side in (0, 1):
            w_pt = sk["limbs"][side]["arm"][2]
            f_pt = sk["limbs"][side]["leg"][2]
            for pt in (w_pt, f_pt):
                sx, sy = to3((pt[0], 0.0, pt[2]))
                c.rectangle(sx - 1, sy, 3, 1)
        c.fill()

    prop_near = None
    if solids(move.props) or route:
        picture, prop_near = prop_layer(move.props, yaw, pitch)
        c.set_source_surface(picture, 0, 0)
        c.paint()
    draw_props_3d(c, move.props, to3)
    if route:
        draw_route(c, move, t, sk, to3)

    def lit(part, back=False):
        if part in move.work:
            return hot_far if back else hot
        return FAR if back else FG

    segments = []

    def add_seg(points, color, width):
        d = sum(depth_of(q) for q in points) / len(points)
        segments.append((d, "line", points, color, width))

    near, far = sk["limbs"][0], sk["limbs"][1]
    core = lit("core")
    for side, limb, back in ((1, far, not front), (0, near, False)):
        add_seg([limb["leg"][0], limb["leg"][1]], lit("legs", back), 2)
        add_seg([limb["leg"][1], limb["leg"][2]], lit("legs", back), 2)
        add_seg([limb["leg"][2], limb["leg"][3]], lit("legs", back), 2)
        add_seg([limb["arm"][0], limb["arm"][1]], lit("arms", back), 2)
        add_seg([limb["arm"][1], limb["arm"][2]], lit("arms", back), 2)

    add_seg([sk["hip"], *([sk["waist"]] if "waist" in sk else []), sk["shoulder"], sk["neck"]], core, 3)
    add_seg([near["arm"][0], far["arm"][0]], core, 2)
    add_seg([near["leg"][0], far["leg"][0]], HARNESS if route and move.rope else core, 2)
    segments.append((depth_of(sk["head"]) + 0.5, "disc", sk["head"], FG, (10, 3)))
    if move.plate:
        mid = lerp(near["arm"][2], far["arm"][2], 0.5)
        segments.append((depth_of(mid), "disc", mid, PROP, (27, 5)))
    for kind, *a in move.props:
        if kind == "ball":
            segments.append((depth_of(a[0]), "disc", a[0], PROP_TOP, (5, 2)))

    if isinstance(move, Posed):
        arms = [limb["arm"] for limb in (near, far)]
        depths = [(depth_of(arm[1]) + depth_of(arm[2])) / 2 for arm in arms]
        if vlen(vsub(arms[0][2], arms[1][2])) < GRIP:
            depths = [min(depths)] * 2
        for arm, d in zip(arms, depths):
            segments.append((d - 0.01, "gap", [lerp(arm[1], arm[2], 0.4), arm[2]], FG, 4))

    body = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    behind, c = c, cairo.Context(body)
    c.set_antialias(cairo.ANTIALIAS_NONE)
    c.set_line_cap(cairo.LINE_CAP_ROUND)
    c.set_line_join(cairo.LINE_JOIN_ROUND)
    segments.sort(key=lambda item: item[0])
    for _, kind, payload, color, size in segments:
        points = [payload] if kind == "disc" else payload

        def trace(ctx):
            if kind == "disc":
                fill_disc(ctx, *to3(payload), *size)
                return
            ctx.set_line_width(size)
            ctx.move_to(*to3(points[0]))
            for q in points[1:]:
                ctx.line_to(*to3(q))
            ctx.stroke()

        if kind == "gap":
            c.set_operator(cairo.OPERATOR_CLEAR)
            trace(c)
            c.set_operator(cairo.OPERATOR_OVER)
            continue
        c.set_source_rgb(*color)
        if prop_near:
            at = [(*to3(q), nearness(q, yaw, pitch)) for q in points]
            reach = 4 if kind == "line" else size[1] + 1
            area = (min(p[0] for p in at) - reach, min(p[1] for p in at) - reach,
                    max(p[0] for p in at) + reach, max(p[1] for p in at) + reach)
            if behind_props(prop_near, area, at):
                mask, ctx = blank_mask()
                trace(ctx)
                cut(mask, area, lambda i, x, y: prop_near[i] is not None
                    and prop_near[i] > limb_nearness(at, x, y) + LIMB)
                c.mask_surface(mask, 0, 0)
                continue
        trace(c)
    behind.set_source_surface(body, 0, 0)
    behind.paint()

    cr.save()
    cr.scale(scale, scale)
    cr.set_source_surface(small, 0, 0)
    cr.get_source().set_filter(cairo.FILTER_NEAREST)
    cr.paint()
    cr.restore()


def plank_line(shoulder_y, ankle=(22, 3)):
    dy = shoulder_y - ankle[1]
    dx = math.sqrt((LEG + TORSO) ** 2 - dy * dy)
    k = LEG / (LEG + TORSO)
    hip = (ankle[0] + k * dx, ankle[1] + k * dy)
    return hip, math.degrees(math.atan2(dy, dx)), ankle[0] + dx


_hip, _tor, _sx = plank_line(ARM)
PUSH_UP_TOP = pose(hip=_hip, torso=_tor, head=_tor + 8, hands=((_sx, 0), (_sx, 0)), feet=((22, 3), (22, 3)),
                   toes=(-55, -55), hand_z=(6.5, -6.5), foot_z=(2.8, -2.8), elbow_flare=0.7)
_hip, _tor, _ = plank_line(8)
PUSH_UP_LOW = pose(hip=_hip, torso=_tor, head=_tor + 8, hands=((_sx, 0), (_sx, 0)), feet=((22, 3), (22, 3)),
                   toes=(-55, -55), hand_z=(6.5, -6.5), foot_z=(2.8, -2.8), elbow_flare=0.95)

_hip, _tor, _ = plank_line(15.8)
WIDE_PUSH_UP_TOP = pose(**{**PUSH_UP_TOP, "hip": _hip, "torso": _tor, "head": _tor + 8, "hand_z": (12.5, -12.5), "elbow_flare": 1.6})
WIDE_PUSH_UP_LOW = pose(**{**PUSH_UP_LOW, "hand_z": (12.5, -12.5), "elbow_flare": 2.6})

DIAMOND_PUSH_UP_TOP = pose(**{**PUSH_UP_TOP, "hand_z": (1.3, -1.3), "elbow_flare": 0.1})
DIAMOND_PUSH_UP_LOW = pose(**{**PUSH_UP_LOW, "hand_z": (1.3, -1.3), "elbow_flare": 0.2})

_ih_top, _it_top, _isx = plank_line(30, ankle=(20, 3))
INCLINE_TOP = pose(hip=_ih_top, torso=_it_top, head=_it_top + 6, hands=((_isx + 5, 14), (_isx + 5, 14)),
                   feet=((20, 3), (20, 3)), toes=(-45, -45), hand_z=(6.5, -6.5), elbow_flare=0.7)
_ih_low, _it_low, _ = plank_line(21, ankle=(20, 3))
INCLINE_LOW = pose(hip=_ih_low, torso=_it_low, head=_it_low + 6, hands=((_isx + 5, 14), (_isx + 5, 14)),
                   feet=((20, 3), (20, 3)), toes=(-45, -45), hand_z=(6.5, -6.5), elbow_flare=0.85)

_DECLINE_FEET = (27, 21.3)
_hip, _tor, _dsx = plank_line(ARM, _DECLINE_FEET)
DECLINE_TOP = pose(hip=_hip, torso=_tor, head=_tor + 8, hands=((_dsx, 0), (_dsx, 0)),
                   feet=(_DECLINE_FEET, _DECLINE_FEET), toes=(-55, -55), hand_z=(6.5, -6.5), elbow_flare=0.4)
_hip, _tor, _ = plank_line(8, _DECLINE_FEET)
DECLINE_LOW = pose(hip=_hip, torso=_tor, head=_tor + 8, hands=((_dsx, 0), (_dsx, 0)),
                   feet=(_DECLINE_FEET, _DECLINE_FEET), toes=(-55, -55), hand_z=(6.5, -6.5), elbow_flare=0.4)

_pl_h, _pl_t, _pl_sx = plank_line(17, ankle=(26, 3))
PLANCHE_LEAN_A = pose(hip=_pl_h, torso=_pl_t, head=_pl_t + 6, hands=((_pl_sx - 5, 0), (_pl_sx - 5, 0)),
                      feet=((26, 3), (26, 3)), toes=(-55, -55), hand_z=(6.0, -6.0), elbow_flare=0.15)
_pl_h2, _pl_t2, _ = plank_line(14.5, ankle=(26, 3))
PLANCHE_LEAN_B = pose(hip=_pl_h2, torso=_pl_t2, head=_pl_t2 + 6, hands=((_pl_sx - 5, 0), (_pl_sx - 5, 0)),
                      feet=((26, 3), (26, 3)), toes=(-55, -55), hand_z=(6.0, -6.0), elbow_flare=0.15)

_pp_h1, _pp_t1, _pp_sx = plank_line(17, ankle=(28, 3))
PPPU_TOP = pose(hip=_pp_h1, torso=_pp_t1, head=_pp_t1 + 6, hands=((_pp_sx - 7, 0), (_pp_sx - 7, 0)),
                feet=((28, 3), (28, 3)), toes=(-55, -55), hand_z=(5, -5), elbow_flare=0.15)
_pp_h2, _pp_t2, _ = plank_line(7.5, ankle=(28, 3))
PPPU_LOW = pose(hip=_pp_h2, torso=_pp_t2, head=_pp_t2 + 6, hands=((_pp_sx - 7, 0), (_pp_sx - 7, 0)),
                feet=((28, 3), (28, 3)), toes=(-55, -55), hand_z=(5, -5), elbow_flare=0.2)

_fhip, _ftor, _fsx = plank_line(9)
FOREARM_PLANK = pose(hip=_fhip, torso=_ftor, head=_ftor + 6, hands=((_fsx + 9, 0), (_fsx + 9, 0)),
                     feet=((22, 3), (22, 3)), toes=(-55, -55), hand_z=(4.5, -4.5), elbow_flare=0.15)

HANG = ("arm", -95, ARM)
HIPS = ("torso", 0.12, 2)


def stand(x=48, hands=(HANG, HANG), **kw):
    return pose(**{**dict(hip=(x, 23), torso=90, hands=hands, feet=((x, 1), (x, 1))), **kw})


def squat_low(x=46, hands=(("arm", 0, ARM), ("arm", 0, ARM))):
    return pose(hip=(x - 9, 12), torso=62, hands=hands, feet=((x, 1), (x, 1)), foot_z=(4.5, -4.5), knee_flare=0.35)


def jack(t):
    return pose(hip=(48, 23 + 2 * t), torso=90, hands=(("arm", -100 - 135 * t, ARM), ("arm", -80 + 135 * t, ARM)),
                feet=((46 - 9 * t, 1 + 2 * t), (50 + 9 * t, 1 + 2 * t)), toes=(180, 0), knees=(-1, 1))


def held(p, **wobble):
    deeper = dict(p)
    for k, v in wobble.items():
        deeper[k] = v
    return [(p, 1.2, 1.6), (pose(**{k: v for k, v in deeper.items() if k not in ("elbows", "knees")},
                                 elbows=p["elbows"], knees=p["knees"]), 1.4, 1.6)]


def lunge(side):
    back = tip(48, -50)
    at = lambda front, rear, toes: pose(**{**front, "feet": rear[::1 - 2 * side], "toes": toes[::1 - 2 * side]})
    up = stand(44, hands=(HIPS, HIPS))
    planted = ((66, 1), back)
    toes = (0, -50)
    return [
        (up, 0.25, 0.55),
        (at(pose(hip=(54, 19), torso=90, hands=(HIPS, HIPS)), planted, toes), 0.05, 0.5),
        (at(pose(hip=(56, 12), torso=90, hands=(HIPS, HIPS)), planted, toes), 0.2, 0.5),
        (at(pose(hip=(54, 19), torso=90, hands=(HIPS, HIPS)), planted, toes), 0.05, 0.55),
    ]


class Swing(Move):
    def __init__(self, at_u, low, up, top, down, **kw):
        super().__init__([], **kw)
        self.at_u, self.phases = at_u, (low, up, top, down)
        self.period = low + up + top + down

    def at(self, t):
        low, up, top, down = self.phases
        t %= self.period
        if t < low:
            return self.at_u(0)
        t -= low
        if t < up:
            return self.at_u(ease(t / up))
        t -= up
        if t < top:
            return self.at_u(1)
        return self.at_u(1 - ease((t - top) / down))


_ROW_ANKLE = (30, 2)
_ROW_KNEE = polar(_ROW_ANKLE, SHIN, 65)
_ROW_HAND = (60.5, 25)
_ROW_LOW, _ROW_TOP = -10.2, 13.3


def row(u, hand_z=(5.5, -5.5), flare=0.35, low=_ROW_LOW):
    angle = lerp(low, _ROW_TOP, u)
    hip = polar(_ROW_KNEE, THIGH, angle)
    return pose(supine=True, hip=hip, torso=angle, head=angle - 8 * u, hands=(_ROW_HAND, _ROW_HAND),
                feet=(_ROW_ANKLE, _ROW_ANKLE), toes=(180, 180), hand_z=hand_z, elbow_flare=flare)


def wide_row(u):
    return row(u, hand_z=(11.5, -11.5), flare=2.2, low=-6.5)


_BAR_ROW_ANKLE = (30, 1.5)
_BAR_ROW_KNEE = polar(_BAR_ROW_ANKLE, SHIN, 90)
_BAR_ROW_HAND = (48, 26.5)
_BAR_ROW_LOW, _BAR_ROW_TOP = -3.5, 28


def bar_row(u):
    """Between the dip bars: knees to shoulders stay one line that tips up from the planted feet."""
    angle = lerp(_BAR_ROW_LOW, _BAR_ROW_TOP, u)
    return pose(supine=True, hip=polar(_BAR_ROW_KNEE, THIGH, angle), torso=angle, head=angle + 6 * u,
                hands=(_BAR_ROW_HAND, _BAR_ROW_HAND), feet=(_BAR_ROW_ANKLE, _BAR_ROW_ANKLE), toes=(180, 180),
                hand_z=(DIP_BARS, -DIP_BARS), elbow_flare=0.15)


def scap_row(u):
    angle = lerp(_ROW_LOW, _ROW_LOW + 5.5, u)
    hip = polar(_ROW_KNEE, THIGH, angle)
    return pose(supine=True, hip=hip, torso=angle, head=angle, hands=(_ROW_HAND, _ROW_HAND),
                feet=(_ROW_ANKLE, _ROW_ANKLE), toes=(180, 180), hand_z=(6.5, -6.5), elbow_flare=0.25)


DIP_BARS = 8.5
DIP_YAW = math.radians(42)
# From ahead and a little above, where the hands' width and the elbows' angle to the body can be read.
ARM_VIEW = {"yaw": math.radians(58), "pitch": math.radians(30)}
ROW_VIEW = {"yaw": math.radians(50), "pitch": math.radians(14)}
BAR_ROW_VIEW = {"yaw": math.radians(21), "pitch": math.radians(30)}


def hang_knees(hip, torso, knee, shin, toes, curl=0):
    """Held up on straight arms: the thighs and shins by their angles, so the knees go where they are put."""
    ankle = polar(polar(hip, THIGH, knee), SHIN, shin)
    return pose(hip=hip, torso=torso, head=min(torso, 96), hands=((48, 26.5),) * 2, feet=(ankle, ankle), toes=(toes, toes),
                hand_z=(DIP_BARS, -DIP_BARS), curl=curl)


def hips_curled(hip, torso, knee, shin, curl=0):
    ankle = polar(polar(hip, THIGH, knee), SHIN, shin)
    return pose(supine=True, hip=hip, torso=torso, head=4, hands=((45, 1), (45, 1)), feet=(ankle, ankle), toes=(shin - 20,) * 2,
                hand_z=(7.5, -7.5), elbow_flare=3, foot_z=(2.2, -2.2), curl=curl)

_bulg_chair = ("chair", 15, 29, 14)
_pike_hip = (41, 20)

MOVES = {
    "push-ups": Move([(PUSH_UP_TOP, 0.35, 0.8), (PUSH_UP_LOW, 0.15, 0.6)], work=("arms",), **ARM_VIEW),
    "wide push-ups": Move([(WIDE_PUSH_UP_TOP, 0.35, 0.8), (WIDE_PUSH_UP_LOW, 0.15, 0.6)], work=("arms",), **ARM_VIEW),
    "diamond push-ups": Move([(DIAMOND_PUSH_UP_TOP, 0.35, 0.8), (DIAMOND_PUSH_UP_LOW, 0.15, 0.6)], work=("arms",), **ARM_VIEW),
    "incline push-ups": Move([(INCLINE_TOP, 0.35, 0.8), (INCLINE_LOW, 0.15, 0.6)], work=("arms",),
                             props=(("box", round(_isx + 1), round(_isx + 16), 14),), yaw=math.radians(50)),
    "decline push-ups": Move([(DECLINE_TOP, 0.35, 0.8), (DECLINE_LOW, 0.15, 0.6)], work=("arms",),
                             props=(("box", 16, 31, 18),), **ARM_VIEW),
    "planche lean": Move([(PLANCHE_LEAN_A, 0.8, 1.2), (PLANCHE_LEAN_B, 1.2, 1.2)], work=("arms", "core"), yaw=math.radians(34)),
    "pseudo planche push-ups": Move([(PPPU_TOP, 0.35, 0.85), (PPPU_LOW, 0.2, 0.65)], work=("arms", "core"), **ARM_VIEW),
    "tuck planche": Move(held(
        pose(hip=(42, 15), torso=8, head=12, hands=((52, 0), (52, 0)),
             feet=((44, 8), (44, 8)), toes=(145, 145), hand_z=(6.2, -6.2), foot_z=(3.2, -3.2), elbow_flare=0.15, knee_flare=0.25),
        hip=(42.6, 15.8), torso=5), work=("arms", "core"), yaw=math.radians(36)),
    "squats": Move([(stand(46, foot_z=(4.5, -4.5)), 0.3, 0.9), (squat_low(46), 0.2, 0.8)], work=("legs",)),
    "lunges": Move(lunge(0) + lunge(1), work=("legs",)),
    "bulgarian split squats": Move([
        (pose(hip=(46, 20), torso=86, hands=(HANG, HANG), feet=((57, 1), (28, 16)), toes=(0, 185)), 0.3, 0.9),
        (pose(hip=(43, 11), torso=78, hands=(("arm", -100, ARM), ("arm", -100, ARM)), feet=((57, 1), (28, 16)),
              toes=(0, 185)), 0.2, 0.8),
    ], work=("legs",), props=(_bulg_chair,)),
    "burpees": Move([
        (stand(46), 0.2, 0.45),
        (pose(hip=(43, 9.8), torso=36, head=43, hands=((_sx, 0), (_sx, 0)), feet=((46, 1), (46, 1))), 0.05, 0.35),
        (PUSH_UP_TOP, 0.1, 0.35),
        (pose(hip=(43, 9.8), torso=36, head=43, hands=((_sx, 0), (_sx, 0)), feet=((46, 1), (46, 1))), 0.05, 0.4),
        (pose(hip=(48, 28), torso=90, hands=(("arm", 84, ARM), ("arm", 84, ARM)), feet=((48, 6), (48, 6)),
              toes=(-60, -60)), 0.05, 0.25),
    ], work=("arms", "legs", "core")),
    "squat jumps": Move([
        (stand(46, hands=(("arm", -110, ARM), ("arm", -110, ARM))), 0.15, 0.5),
        (squat_low(46, hands=(("arm", -150, ARM), ("arm", -150, ARM))), 0.1, 0.25),
        (pose(hip=(46, 29), torso=90, hands=(("arm", 28, ARM), ("arm", 28, ARM)), feet=((46, 7), (46, 7)),
              toes=(-60, -60)), 0.08, 0.3),
    ], work=("legs",)),
    "step-ups": Move([
        (stand(42), 0.2, 0.5),
        (pose(hip=(44, 23), torso=88, hands=(HANG, HANG), feet=((56, 11), (42, 1))), 0.1, 0.6),
        (pose(hip=(56, 33), torso=92, hands=(HANG, HANG), feet=((56, 11), (57, 11))), 0.25, 0.5),
        (pose(hip=(44, 23), torso=88, hands=(HANG, HANG), feet=((56, 11), (42, 1))), 0.1, 0.5),
    ], work=("legs",), props=(("box", 50, 68, 10),)),
    "calf raises": Move([
        (stand(48), 0.3, 0.6),
        (stand(48, hip=(49.3, 25.2), feet=(tip(52, -48), tip(52, -48)), toes=(-48, -48)), 0.4, 0.6),
    ], work=("legs",)),
    "pogo hops": Move([
        (stand(48, hip=(48.6, 23.4), feet=(tip(52, -30), tip(52, -30)), toes=(-30, -30)), 0.04, 0.2),
        (stand(48, hip=(48.8, 29.5), feet=(tip(52, -58, 4.5), tip(52, -58, 4.5)), toes=(-58, -58)), 0.02, 0.2),
    ], work=("legs",)),
    "lying leg raises": Move([
        (pose(supine=True, hip=(44, 2), torso=2, head=4, hands=(("arm", 180, 16.5), ("arm", 180, 16.5)),
              feet=(("leg", 172, LEG), ("leg", 172, LEG)), toes=(155, 155), hand_z=(7.5, -7.5), elbow_flare=3, foot_z=(2.2, -2.2)), 0.25, 0.85),
        (pose(supine=True, hip=(44, 2), torso=2, head=4, hands=(("arm", 180, 16.5), ("arm", 180, 16.5)),
              feet=(("leg", 92, LEG), ("leg", 92, LEG)), toes=(10, 10), hand_z=(7.5, -7.5), elbow_flare=3, foot_z=(2.2, -2.2)), 0.25, 0.85),
    ], work=("core", "legs"), yaw=math.radians(32)),
    "dip bar knee raises": Move([
        (hang_knees((47.5, 28.8), 92, -82, -100, -60), 0.3, 0.75),
        (hang_knees((47.5, 28.8), 92, 35, -70, -40), 0.0, 0.6),
        (hang_knees((53.5, 30.6), 116, 72, -48, -30, curl=3), 0.6, 1.4),
    ], work=("core",), props=(("rails", 34, 62, 26, DIP_BARS),), yaw=DIP_YAW),
    "reverse crunches": Move([
        (hips_curled((46, 2.8), 0, 100, 185), 0.3, 0.8),
        (hips_curled((48, 10.3), -30, 42, 155, curl=-3), 0.45, 1.2),
    ], work=("core",), yaw=math.radians(32)),
    "hollow hold": Move(held(
        pose(supine=True, hip=(46, 2), torso=12, head=16, hands=(("arm", 10, ARM), ("arm", 10, ARM)),
             feet=(("leg", 170, LEG), ("leg", 170, LEG)), toes=(160, 160)),
        torso=16, feet=(("leg", 165, LEG), ("leg", 165, LEG))), work=("core",)),
    "hollow rocks": Move([
        (pose(supine=True, hip=(46, 2), torso=8, head=12, hands=(("arm", 6, ARM), ("arm", 6, ARM)),
              feet=(("leg", 162, LEG), ("leg", 162, LEG)), toes=(152, 152)), 0.1, 0.55),
        (pose(supine=True, hip=(46, 2), torso=24, head=28, hands=(("arm", 22, ARM), ("arm", 22, ARM)),
              feet=(("leg", 174, LEG), ("leg", 174, LEG)), toes=(166, 166)), 0.1, 0.55),
    ], work=("core",)),
    "dragon flag negatives": Move([
        (pose(supine=True, hip=(47, 16), torso=-52, head=-5, hands=((67, 5), (67, 5)),
              feet=(("leg", 118, LEG), ("leg", 118, LEG)), toes=(110, 110), hand_z=(1.8, -1.8)), 0.3, 1.4),
        (pose(supine=True, hip=(41, 4), torso=-6, head=8, hands=((67, 5), (67, 5)),
              feet=(("leg", 174, LEG), ("leg", 174, LEG)), toes=(165, 165), hand_z=(1.8, -1.8)), 0.35, 0.9),
    ], work=("core", "arms"), props=(("table", 67, 79, 22, -17, 1),)),
    "dead bugs": Move([
        (pose(supine=True, hip=(46, 2), torso=0, head=12, hands=(("arm", 90, ARM), ("arm", 8, ARM)),
              feet=(("leg", 172, LEG), ("leg", 95, 15)), toes=(160, 180)), 0.2, 0.65),
        (pose(supine=True, hip=(46, 2), torso=0, head=12, hands=(("arm", 8, ARM), ("arm", 90, ARM)),
              feet=(("leg", 95, 15), ("leg", 172, LEG)), toes=(180, 160)), 0.2, 0.65),
    ], work=("core",)),
    "flutter kicks": Move([
        (pose(supine=True, hip=(45, 2), torso=6, head=10, hands=((44.5, 1), (44.5, 1)),
              feet=(("leg", 156, LEG), ("leg", 175, LEG)), toes=(150, 170), hand_z=(7.0, -7.0), elbow_flare=3), 0.05, 0.28),
        (pose(supine=True, hip=(45, 2), torso=6, head=10, hands=((44.5, 1), (44.5, 1)),
              feet=(("leg", 175, LEG), ("leg", 156, LEG)), toes=(170, 150), hand_z=(7.0, -7.0), elbow_flare=3), 0.05, 0.28),
    ], work=("core", "legs")),
    "v-ups": Move([
        (pose(supine=True, hip=(46, 2), torso=6, head=8, hands=(("arm", 8, ARM), ("arm", 8, ARM)),
              feet=(("leg", 174, LEG), ("leg", 174, LEG)), toes=(165, 165)), 0.25, 0.7),
        (pose(supine=True, hip=(46, 3), torso=62, head=58, hands=(("arm", 125, ARM), ("arm", 125, ARM)),
              feet=(("leg", 125, LEG), ("leg", 125, LEG)), toes=(115, 115)), 0.2, 0.7),
    ], work=("core",)),
    "sit-ups": Move([
        (pose(supine=True, hip=(48, 3), torso=2, head=4, hands=(("torso", 0.75, -3), ("torso", 0.75, -3)),
              feet=((32, 1), (32, 1)), elbow_flare=2), 0.25, 0.8),
        (pose(supine=True, hip=(48, 3), torso=112, head=100, hands=(("torso", 0.75, -3), ("torso", 0.75, -3)),
              feet=((32, 1), (32, 1)), elbow_flare=2), 0.2, 0.8),
    ], work=("core",)),
    "plank": Move(held(FOREARM_PLANK, hip=(FOREARM_PLANK["hip"][0], FOREARM_PLANK["hip"][1] + 0.6)), work=("core",)),
    "glute bridges": Move([
        (pose(supine=True, hip=(46, 3), torso=0, head=0, hands=(("arm", 181, ARM), ("arm", 181, ARM)),
              feet=((32, 1), (32, 1))), 0.25, 0.8),
        (pose(supine=True, hip=(45, 13), torso=-40, head=0, hands=(("arm", 178, ARM), ("arm", 178, ARM)),
              feet=((32, 1), (32, 1))), 0.4, 0.8),
    ], work=("legs",)),
    "chair dips": Move([
        (pose(hip=(41, 18), torso=90, hands=((37, 15), (37, 15)), feet=((55, 1), (55, 1))), 0.25, 0.8),
        (pose(hip=(42, 9), torso=88, hands=((37, 15), (37, 15)), feet=((55, 1), (55, 1))), 0.15, 0.8),
    ], work=("arms",), props=(("chair", 22, 38, 14),)),
    "pike push-ups": Move([
        (pose(hip=_pike_hip, torso=-40, head=-50, hands=((60, 0), (60, 0)), feet=((27.6, 3), (27.6, 3)), toes=(-45, -45),
              hand_z=(5.5, -5.5), elbow_flare=0.35), 0.3, 0.8),
        (pose(hip=_pike_hip, torso=-52, head=-62, hands=((60, 0), (60, 0)), feet=((27.6, 3), (27.6, 3)), toes=(-45, -45),
              hand_z=(5.5, -5.5), elbow_flare=0.4), 0.15, 0.7),
    ], work=("arms",)),
    "jumping jacks": Move([(jack(0), 0.05, 0.3), (jack(1), 0.05, 0.3)], work=("arms", "legs"), view="front"),
    "mountain climbers": Move([
        (pose(**{**PUSH_UP_TOP, "feet": ((40, 6), (22, 3)), "toes": (-30, -55)}), 0.02, 0.28),
        (pose(**{**PUSH_UP_TOP, "feet": ((22, 3), (40, 6)), "toes": (-55, -30)}), 0.02, 0.28),
    ], work=("core",), lift=0.22),
    "cossack squats": Move([
        (pose(hip=(48, 18), torso=90, hands=(("torso", 0.7, 0), ("torso", 0.7, 0)), feet=((34, 1), (62, 1)),
              toes=(180, 0), knees=(-1, 1), elbows=(-1, 1)), 0.15, 0.7),
        (pose(hip=(39, 8), torso=80, hands=(("torso", 0.7, 0), ("torso", 0.7, 0)), feet=((34, 1), (62, 2)),
              toes=(180, 80), knees=(-1, 1), elbows=(-1, 1)), 0.2, 0.7),
        (pose(hip=(48, 18), torso=90, hands=(("torso", 0.7, 0), ("torso", 0.7, 0)), feet=((34, 1), (62, 1)),
              toes=(180, 0), knees=(-1, 1), elbows=(-1, 1)), 0.15, 0.7),
        (pose(hip=(57, 8), torso=100, hands=(("torso", 0.7, 0), ("torso", 0.7, 0)), feet=((34, 2), (62, 1)),
              toes=(100, 0), knees=(-1, 1), elbows=(-1, 1)), 0.2, 0.7),
    ], work=("legs",), view="front"),
    "wall sit": Move(held(pose(hip=(29, 12), torso=90, hands=(("arm", -5, ARM), ("arm", -5, ARM)), feet=((41, 1), (41, 1))),
                          hip=(29, 11.4)), work=("legs",), props=(("wall", 26),)),
    "supermen": Move([
        (pose(hip=(44, 3), torso=0, head=4, hands=(("arm", 0, ARM), ("arm", 0, ARM)), feet=(("leg", 180, LEG),) * 2,
              toes=(180, 180)), 0.3, 0.8),
        (pose(hip=(44, 3), torso=12, head=22, hands=(("arm", 22, ARM), ("arm", 22, ARM)), feet=(("leg", 165, LEG),) * 2,
              toes=(170, 170)), 0.6, 0.8),
    ], work=("core",)),
    "assisted pull-ups": Move([
        (pose(hip=(45, 16.5), torso=90, head=95, hands=((50, 48.5), (50, 48.5)), feet=((36.6, 13.5), (36.6, 13.5)),
              toes=(185, 185), hand_z=(8.0, -8.0)), 0.3, 0.9),
        (pose(hip=(43.5, 28), torso=92, head=85, hands=((50, 48.5), (50, 48.5)), feet=((36.6, 13.5), (36.6, 13.5)),
              toes=(185, 185), hand_z=(8.0, -8.0)), 0.25, 0.8),
    ], work=("arms",), props=(("pull-up bar", 50, 48, 19), ("chair", 22, 36, 12))),
    "assisted dips": Move([
        (pose(hip=(45, 28.8), torso=92, hands=((45.5, 26.5), (45.5, 26.5)), feet=((60, 13), (60, 13)), toes=(-8, -8),
              hand_z=(DIP_BARS, -DIP_BARS)), 0.3, 0.8),
        (pose(hip=(46, 21.5), torso=80, head=82, hands=((45.5, 26.5), (45.5, 26.5)), feet=((60, 13), (60, 13)),
              toes=(-8, -8), hand_z=(DIP_BARS, -DIP_BARS)), 0.15, 0.8),
    ], work=("arms",), props=(("rails", 31, 55, 26, DIP_BARS), ("box", 57, 73, 12)), yaw=DIP_YAW),
    "dips": Move([
        (pose(hip=(47.5, 28.8), torso=92, hands=((48, 26.5), (48, 26.5)), feet=((43, 13.5), (43, 13.5)),
              toes=(-110, -110), hand_z=(DIP_BARS, -DIP_BARS)), 0.3, 0.8),
        (pose(hip=(48.5, 21.5), torso=78, head=82, hands=((48, 26.5), (48, 26.5)), feet=((44, 5.5), (44, 5.5)),
              toes=(-110, -110), hand_z=(DIP_BARS, -DIP_BARS)), 0.15, 0.8),
    ], work=("arms",), props=(("rails", 34, 62, 26, DIP_BARS),), yaw=DIP_YAW),
    "inverted rows": Swing(bar_row, 0.3, 0.8, 0.25, 0.8, work=("arms",), props=(("rails", 41, 73, 26, DIP_BARS),), **BAR_ROW_VIEW),
    "wide inverted rows": Swing(wide_row, 0.3, 0.8, 0.25, 0.8, work=("arms",), props=(("table", 22, 61, 25),), **ROW_VIEW),
    "scapular rows": Swing(scap_row, 0.35, 0.65, 0.35, 0.65, work=("arms", "core"), props=(("table", 22, 61, 25),), yaw=math.radians(36)),
    "tuck front lever": Move(held(
        pose(supine=True, hip=(42, 11), torso=2, head=4, hands=((57, 29), (57, 29)),
             feet=((44, 14), (44, 14)), toes=(160, 160), hand_z=(6.5, -6.5), foot_z=(3.0, -3.0)),
        hip=(42, 12), torso=4), work=("arms", "core"), props=(("table", 18, 57.5, 29),), yaw=math.radians(36)),
    "seated pike ups": Move([
        (pose(hip=(36, 3), torso=84, head=80, hands=((44, 1), (44, 1)), feet=(("leg", -4, LEG), ("leg", -4, LEG)),
              toes=(-8, -8)), 0.3, 0.6),
        (pose(hip=(36, 4), torso=76, head=70, hands=((44, 1), (44, 1)), feet=(("leg", 14, LEG), ("leg", 14, LEG)),
              toes=(8, 8)), 0.35, 0.6),
    ], work=("core", "legs")),
    "compression hold": Move(held(
        pose(hip=(36, 3.5), torso=72, head=68, hands=((45.5, 1), (45.5, 1)), feet=(("leg", 8, LEG), ("leg", 8, LEG)),
             toes=(8, 8)),
        torso=70, feet=(("leg", 12, LEG), ("leg", 12, LEG)), toes=(12, 12)), work=("core", "legs")),
    "L-sit": Move(held(
        pose(hip=(36, 10.8), torso=80, head=86, hands=((35, 8.5), (35, 8.5)), feet=(("leg", 0, LEG), ("leg", 0, LEG)),
             toes=(0, 0), hand_z=(7, -7)),
        hip=(36, 11.3), torso=81), work=("core", "arms"), props=(("rails", 29, 43, 8, 7),), yaw=DIP_YAW),
}


def forearm_side_plank(lift, top=0.3):
    """Straight from head to heels at the top; the hips sink between lifts, the feet stay stacked."""
    roll = math.radians(73.2)

    def shape(lift):
        hip = (46, 8.2 + lift, 1)
        shoulder = (46, 12.9, 1 - TORSO * math.sin(roll))
        return hip, shoulder, math.atan2(TORSO * math.sin(roll), shoulder[1] - hip[1])

    (_, y, z), _, tilt = shape(top)
    ankles = []
    for sign, height in ((1, 4.2), (-1, 1)):
        joint = y + sign * HIP_HALF * math.sin(tilt), z + sign * HIP_HALF * math.cos(tilt)
        ankles.append((46, height, joint[1] + math.sqrt((LEG - 0.1) ** 2 - (joint[0] - height) ** 2)))
    hip, shoulder, tilt = shape(lift)
    under = shoulder[2] - SHOULDER_HALF * math.cos(roll)
    return space(hip, tuple(ankles), ((46, 34.6, shoulder[2] + 1.2), (54.5, 0.6, under)),
                 lean=(0, -math.degrees(tilt), 0, 0), foot=((0, 0), (0, 0)), elbows=((-1, 0, 0), (-1, -1, 0)),
                 knees=both(1, 0, 0))


def straddle(lean, hands, spread=58):
    out = math.radians(spread)
    reach = LEG - 0.4
    return space((40, 3, 0), both(40 + reach * math.cos(out), 2, HIP_HALF + reach * math.sin(out)), hands,
                 lean=(-lean, 0, 0, -0.35 * lean), foot=(spread, 80), elbows=both(-0.2, 0.4, 1), knees=both(0, 1, 0))


def soles_together(drop):
    return space((42, 3, 0), both(50.5, 1.8, 1.2), both(51.5, 3.4, 1.8), lean=(-10 - 4 * drop, 0, 0, -6),
                 foot=(0, 10), elbows=both(-0.6, 0, 1), knees=both(0.1, lerp(1.1, 0.12, drop), 1))


def shin_across(lean, reach, apart):
    return space((42, 4, 0), ((52, 1.3, -6), (20.6, 1.6, -2.8)), both(reach, 0.4, apart), lean=(-lean, 0, 0, -10),
                 foot=((-40, 0), (180, 0)), elbows=both(-0.3, 0.3, 1), knees=((1, 0.1, 1.2), (0, -0.1, 0)))


def knees_pushed_out(push):
    """Heels flat, palms together, elbows against the inside of the knees and opening them."""
    return space((41.5, 5.3, 0), both(48, 1, 7.5), both(51.5, 17.2, 0.7), lean=(-lerp(20, 15, push), 0, 0, -4),
                 foot=(30, -12), elbows=both(0.1, -1, lerp(0.2, 1, push)), knees=both(0.8, 0.7, lerp(0.4, 1.1, push)))


def knees_on_arms(tip):
    """Hands down, knees resting on the backs of the bent arms; tipping forward takes the feet off the floor."""
    hip = (lerp(33.5, 36.5, tip), lerp(12, 14, tip), 0)
    return space(hip, both(lerp(36.5, 37.7, tip), lerp(2.5, 8, tip), 2.2), both(50, 0.4, 6),
                 lean=(-lerp(66, 78, tip), 0, 0, lerp(-30, -45, tip)), foot=(0, lerp(-30, -140, tip)),
                 elbows=both(-1, 0, 0.35), knees=both(1, lerp(0.5, 0.1, tip), 0.45))


def propped_split(lean):
    return space((45, 8, 0), ((65.5, 1.6, 2.8), (23.6, 3.8, -2.8)), both(lerp(56, 62, lean), 0.4, 7),
                 lean=(-lerp(50, 70, lean), 0, 0, -8), foot=((0, 80), (0, -55)), elbows=both(-0.4, 0.2, 1),
                 knees=((0, 1, 0), (0, -1, 0)))


FACING = math.radians(76)

MOVES.update({
    "side plank": Posed([(forearm_side_plank(-1.2), 0.5, 1.2), (forearm_side_plank(0.3), 1.6, 1.2)], work=("core",),
                        yaw=math.radians(68)),
    "frog stand": Posed([(knees_on_arms(0), 0.5, 1.0), (knees_on_arms(1), 2.2, 1.0)], work=("arms", "core"),
                        yaw=math.radians(38)),
})

_kneel_hip = (46, 12)

STRETCHES = {
    "hip flexor lunge": Move(held(
        pose(hip=_kneel_hip, torso=94, hands=(HIPS, HIPS), feet=((59, 1), (30, 1)), toes=(0, 180)),
        hip=(49, 11), torso=98), work=("legs",)),
    "half split": Move(held(
        pose(hip=(40, 12), torso=21, head=24, hands=((55, 0), (55, 0)), feet=((60, 3), (28, 1)), toes=(80, 180)),
        torso=6, head=0), work=("legs",)),
    "couch stretch": Move(held(
        pose(hip=(36, 13), torso=88, hands=(("arm", -40, ARM), ("arm", -40, ARM)), feet=((51, 1), (24, 12)),
             toes=(0, 95)),
        torso=98, hip=(37, 12)), work=("legs",), props=(("wall", 23),)),
    "lunge with foot grab": Move(held(
        pose(hip=(46, 11), torso=96, hands=((34, 15), HIPS), feet=((60, 1), (33, 15)), toes=(0, 100), hand_z=(-1.6, -4.2)),
        hip=(47, 10), torso=100, hands=((34, 16), HIPS)), work=("legs",), yaw=math.radians(-38)),
    "front split": Move(held(
        pose(hip=(46, 9), torso=90, hands=(("arm", -80, 15), ("arm", -80, 15)), feet=(("leg", -18, LEG), ("leg", 198, LEG)),
             toes=(80, 180)),
        hip=(46, 3.5), feet=(("leg", -4, LEG), ("leg", 184, LEG)), hands=(("arm", -70, 9), ("arm", -70, 9))),
        work=("legs",)),
    "side lunge": Move([
        (pose(hip=(40, 9), torso=82, hands=(("torso", 0.7, 0), ("torso", 0.7, 0)), feet=((33, 1), (63, 2)),
              toes=(180, 80), knees=(-1, 1), elbows=(-1, 1)), 2.0, 1.4),
        (pose(hip=(56, 9), torso=98, hands=(("torso", 0.7, 0), ("torso", 0.7, 0)), feet=((33, 2), (63, 1)),
              toes=(100, 0), knees=(-1, 1), elbows=(-1, 1)), 2.0, 1.4),
    ], work=("legs",), view="front"),
    "middle split": Move(held(
        pose(hip=(48, 8), torso=90, hands=((44, 0), (52, 0)), feet=(("leg", 198, LEG), ("leg", -18, LEG)),
             toes=(90, 90), knees=(-1, 1), elbows=(-1, 1)),
        hip=(48, 3.5), feet=(("leg", 186, LEG), ("leg", -6, LEG))), work=("legs",), view="front", glide=True),
    "seated pike": Move(held(
        pose(hip=(36, 3), torso=60, head=55, hands=((56, 4), (56, 4)), feet=((58, 2), (58, 2)), toes=(85, 85)),
        torso=22, head=10), work=("legs",)),
    "standing fold": Move([
        (stand(46, feet=((46, 1), (46, 1))), 0.4, 0.9),
        (stand(44, torso=10, head=-10, hands=((56, 9), (56, 9)), feet=((46, 1), (46, 1))), 0, 0.9),
        (stand(40, hip=(40, 22.5), torso=-50, head=-64, hands=((55, 0.5), (55, 0.5)), feet=((46, 1), (46, 1)), elbow_flare=1), 2.8, 0.9),
        (stand(44, torso=10, head=-10, hands=((56, 9), (56, 9)), feet=((46, 1), (46, 1))), 0, 0.9),
    ], work=("legs",)),
    "lying hamstring": Move(held(
        pose(supine=True, hip=(40, 2), torso=0, head=12, hands=((41.5, 12.5), (41.5, 12.5)),
             feet=(("leg", 82, LEG), ("leg", 180, LEG)), toes=(10, 90), hand_z=(4.2, 1.4)),
        torso=10, head=24, feet=(("leg", 95, LEG), ("leg", 180, LEG)), hands=((39.5, 12.5), (39.5, 12.5))), work=("legs",)),
}


def cycle(steps, period, **base):
    return [(pose(**{**base, **steps(i / 8)}), 0, period / 8) for i in range(8)]


def pedal(t):
    a = 2 * math.pi * t
    crank = (44, 8)
    return {"feet": ((crank[0] + 5 * math.cos(a), crank[1] + 5 * math.sin(a)),
                     (crank[0] - 5 * math.cos(a), crank[1] - 5 * math.sin(a))),
            "toes": (-10, -10)}


def stroke_arms(t):
    a = 360 * t
    return {"hands": (("arm", -a, ARM), ("arm", 180 - a, ARM)),
            "feet": (("leg", 180 + 6 * math.sin(math.radians(2 * a)), LEG),
                     ("leg", 180 - 6 * math.sin(math.radians(2 * a)), LEG))}


def stride(x, lift, reach, swing, lean, heel=4):
    return pose(hip=(x, 22 + lift), torso=90 - lean, feet=((x + reach, 1 + lift), (x - reach + 2, 1 + heel + 2 * lift)),
                toes=(0, -40), hands=(("arm", -90 - swing, 15), ("arm", -90 + swing, 15)))


def stride_b(*a, **kw):
    p = stride(*a, **kw)
    return pose(**{**p, "feet": p["feet"][::-1], "toes": p["toes"][::-1], "hands": p["hands"][::-1]})


def climber(hip, right_hand, left_hand, right_foot, left_foot, **kw):
    return {"hip": hip, "hands": (right_hand, left_hand), "feet": (right_foot, left_foot), **kw}


def boulderer(*a, **kw):
    return climber(*a, **{"bend": (0, 0.8), "knees": 0.9, **kw})


def up_the_wall():
    """Left foot, push, left hand, right foot, push, right hand: one hold higher each time round."""
    def at(hip, right_hand, left_hand, right_foot, left_foot, **kw):
        return climber(hip, ("right", right_hand), ("left", left_hand), ("right", right_foot), ("left", left_foot), **kw)

    near, out = 49.5, 47.5
    return [
        (at((out, 10.5, 1), 3, 2, 0, -1, side=3), 0.4, 0.55),
        (at((out, 11.5, 2), 3, 2, 0, 0, side=-3, turn=8), 0.05, 0.6),
        (at((near, 18.5, -1), 3, 2, 0, 0, side=-4, turn=14, look=-12), 0, 0.55),
        (at((out, 17.5, -1), 3, 3, 0, 0, side=-3), 0.4, 0.55),
        (at((out, 18.5, -2), 3, 3, 1, 0, side=3, turn=-8), 0.05, 0.6),
        (at((near, 25.5, 1), 3, 3, 1, 0, side=4, turn=-14, look=-12), 0, 0.55),
    ]


CLIMB_WALL = (54.5, 0, -24, 90, 27, 4)
CLIMB_HOLDS = {"right": (0, 7), "left": (7, -7)}
CLIMB_SPARE = ((4, 20), (9, -18), (11, 14))
BOULDER_WALL = (74, 0.42, 0, 51.5, 15, 5)
MAT = 4
BOULDER_HOLDS = {
    "start right": (34, 5), "start left": (34, -5), "low right": (7.5, 8), "low left": (7, -7),
    "knee right": (12, 8.5), "knee left": (16.5, -7), "crimp right": (43, 6.5), "top right": (49.5, 4.5),
    "top left": (49.5, -4.5),
}
BOULDER_SPARE = ((25, 11.5), (27, -11.5), (40, -10.5), (46, 11.5), (12, 0.5))


def up_the_boulder():
    """A sit start, two hands and two feet up to the top, then a drop to the mat and back to the start."""
    start, low, top = ("start right", "start left"), ("low right", "low left"), ("top right", "top left")
    ground, loose = ((61, MAT, 5), (61, MAT, -5)), ((60, 25, 9), (60, 25, -9))
    landed = {"flat": 1, "knees": 0.35, "bend": (0.3, 0.6)}
    seated = (54, 8, 0)
    return [
        (boulderer(seated, *start, *low, back=10), 0.45, 0.55),
        (boulderer((61, 11, 0), *start, *low, back=30), 0.05, 0.45),
        (boulderer((60, 14, -1), *start, "knee right", "low left", back=30, turn=6), 0.05, 0.5),
        (boulderer((61, 19, 1), *start, "knee right", "low left", back=22, turn=-12, look=-10), 0, 0.5),
        (boulderer((59, 16.5, 1), "crimp right", start[1], "knee right", "low left", back=30), 0.25, 0.5),
        (boulderer((58.5, 18, 1), "crimp right", start[1], "knee right", "knee left", back=30), 0.05, 0.55),
        (boulderer((58, 25, 0), "crimp right", start[1], "knee right", "knee left", back=20, turn=12, look=-10), 0, 0.5),
        (boulderer((56, 23, 0), "crimp right", top[1], "knee right", "knee left", back=22), 0.1, 0.5),
        (boulderer((55, 19.5, 0), *top, "knee right", "knee left", back=20), 0.55, 0.45),
        (boulderer((51, 18, 0), *loose, *ground, back=-6, look=10, fall=True, **landed), 0, 0.16),
        (boulderer((49, 14, 0), (61, 21, 8), (61, 21, -8), *ground, back=-14, look=8, **landed), 0.2, 0.6),
        (boulderer((51, 8, 0), (60, 24, 6), (60, 24, -6), *ground, back=2, **landed), 0.05, 0.45),
        (boulderer((53, 8, 0), *start, *ground, back=8, **landed), 0, 0.4),
        (boulderer(seated, *start, low[0], ground[1], back=10, knees=0.6), 0, 0.4),
    ]


STRETCHES.update({
    "butterfly": Posed([(soles_together(0), 0.5, 1.4), (soles_together(1), 1.8, 1.4)], work=("legs",), yaw=FACING),
    "pancake": Posed([(straddle(10, both(45.5, 0.4, 5)), 0.9, 1.6), (straddle(62, both(57.5, 0.4, 7)), 1.8, 1.6)],
                     work=("legs", "core"), yaw=math.radians(60)),
    "pigeon": Posed([(shin_across(24, 45.5, 8), 1.0, 1.6), (shin_across(62, 61, 6), 1.8, 1.6)], work=("legs",),
                    yaw=math.radians(65)),
    "front split practice": Posed([(propped_split(0), 0.8, 1.6), (propped_split(1), 1.8, 1.6)], work=("legs",),
                                  props=(("pad", 41, 49, 4.5),), yaw=math.radians(30)),
    "deep squat": Posed([(knees_pushed_out(0), 0.4, 1.0), (knees_pushed_out(1), 1.8, 1.0)], work=("legs",),
                        yaw=FACING),
})

TRAINING = {
    "climbing": Route(up_the_wall(), CLIMB_WALL, CLIMB_HOLDS, CLIMB_SPARE, rise=14, floor=False,
                      rope=(53, 70, 0), work=("arms", "core"), props=(("climbing wall", *CLIMB_WALL),),
                      yaw=math.radians(-62)),
    "bouldering": Route(up_the_boulder(), BOULDER_WALL, BOULDER_HOLDS, BOULDER_SPARE, work=("arms", "core"),
                        props=(("pad", 30, 76, MAT), ("climbing wall", *BOULDER_WALL)), yaw=math.radians(-56)),
    "weights": Move([
        (pose(hip=(46, 23), torso=90, hands=((47, 20.2), (47, 20.2)), feet=((46, 1), (46, 1))), 0.3, 0.9),
        (pose(hip=(36, 15), torso=38, head=30, hands=((49, 6.5), (49, 6.5)), feet=((46, 1), (46, 1))), 0.2, 0.9),
    ], work=("legs", "core"), plate=True),
    "gym": Move([
        (pose(hip=(46, 23), torso=90, hands=((47, 20.2), (47, 20.2)), feet=((46, 1), (46, 1))), 0.3, 0.9),
        (pose(hip=(36, 15), torso=38, head=30, hands=((49, 6.5), (49, 6.5)), feet=((46, 1), (46, 1))), 0.2, 0.9),
    ], work=("legs", "core"), plate=True),
    "running": Move([
        (stride(48, 2, 7.5, 45, 12, 9), 0, 0.2), (stride(48, 0, 2, 5, 12, 12), 0, 0.12),
        (stride_b(48, 2, 7.5, 45, 12, 9), 0, 0.2), (stride_b(48, 0, 2, 5, 12, 12), 0, 0.12),
    ], work=("legs",), glide=True),
    "cycling": Move(cycle(pedal, 1.0, hip=(41, 24), torso=52, head=30, hands=((60, 24), (60, 24))),
                    work=("legs",), props=(("bike", 31, 64, 8),), glide=True),
    "swimming": Move(cycle(stroke_arms, 1.6, hip=(42, 20), torso=0, head=-10, toes=(180, 180)),
                     work=("arms",), props=(("water", 24),)),
    "yoga": Move([
        (pose(hip=(48, 19.5), torso=-42, head=-55, hands=((73, 0), (73, 0)), feet=(tip(40, -10),) * 2,
              toes=(-10, -10)), 1.0, 1.2),
        (pose(hip=(59, 4), torso=55, head=70, hands=((73, 0), (73, 0)), feet=(tip(40, -50),) * 2,
              toes=(-50, -50)), 1.0, 1.2),
    ], work=("core",)),
    "walking": Move([
        (stride(48, 1, 6, 25, 4), 0, 0.4), (stride(48, 0, 1, 3, 4), 0, 0.25),
        (stride_b(48, 1, 6, 25, 4), 0, 0.4), (stride_b(48, 0, 1, 3, 4), 0, 0.25),
    ], work=("legs",), glide=True),
    "football": Move([
        (pose(hip=(44, 23), torso=95, hands=(("arm", -130, ARM), ("arm", -40, ARM)), feet=((46, 1), (32, 12)),
              toes=(0, -60)), 0.2, 0.25),
        (pose(hip=(46, 23), torso=80, hands=(("arm", -120, ARM), ("arm", -50, ARM)), feet=((46, 1), (57.5, 4)),
              toes=(0, 0)), 0.25, 0.6),
    ], work=("legs",), props=(("ball", (64, 3, -HIP_HALF)),)),
    "other": Move([(jack(0), 0.6, 0.9), (pose(**{**jack(0), "hands": (("arm", -235, ARM), ("arm", 55, ARM))}), 0.8, 0.9)],
                  work=(), view="front"),
}
TRAINING["hiit"] = Move(MOVES["burpees"].frames, work=("arms", "legs", "core"))

for _alias, _base in (("middle split practice", "middle split"),
                      ("PNF pancake", "pancake"), ("deep pigeon", "pigeon")):
    STRETCHES[_alias] = STRETCHES[_base]

SUPINE_MOVES = {
    "inverted rows", "wide inverted rows", "scapular rows", "tuck front lever",
    "sit-ups", "hollow hold", "hollow rocks", "lying leg raises", "reverse crunches", "dragon flag negatives",
    "dead bugs", "flutter kicks", "v-ups", "glute bridges", "lying hamstring",
}


CLIP, GRIP, HEAD_RADIUS = 0.5, 4, 3
REACH = 0.8
TOUCH = {"hand": 2.6, "foot": 3.1}
IN_THE_AIR = {"side plank": ("right hand", "right foot"), "deep squat": ("hand",), "butterfly": ("hand",),
              "tuck planche": ("foot",), "tuck front lever": ("foot",),
              "cycling": ("hand",), "seated pike": ("hand",),
              "lunge with foot grab": ("hand", "foot")}


def every():
    return {**MOVES, **STRETCHES, **TRAINING}


def joint_turns(name, move, samples=24):
    flip = -1 if name in SUPINE_MOVES else 1
    out = []
    for i in range(samples):
        sk = skeleton(move.at(move.period * i / samples))
        for side in (0, 1):
            for limb, sign in (("arm", 1), ("leg", -1)):
                a, b, c = sk["limbs"][side][limb][:3]
                u = math.atan2(b[1] - a[1], b[0] - a[0])
                v = math.atan2(c[1] - b[1], c[0] - b[0])
                turn = math.degrees((v - u + math.pi) % (2 * math.pi) - math.pi)
                out.append((limb, side, i, turn * sign * flip))
    return out


def slides(move, samples=240):
    out, prev = {}, None
    for i in range(samples + 1):
        sk = skeleton(move.at(move.period * i / samples), move.view == "front")
        cur = [(sk["limbs"][s]["leg"][2], sk["limbs"][s]["leg"][3]) for s in (0, 1)]
        for side, points in enumerate(zip(prev or cur, cur)):
            low = [min(a[1], b[1]) for a, b in points]
            for part, (a, b) in zip(("ankle", "toe"), zip(*points)):
                if a[1] < 2 and b[1] < 2 and a[1] <= low[0] + 0.5 and b[1] <= low[1] + 0.5:
                    out[side, part] = out.get((side, part), 0) + abs(b[0] - a[0])
        prev = cur
    return out


def bones(sk):
    out = [("back", sk["hip"], sk["shoulder"])]
    for side in (0, 1):
        which = "near" if side == 0 else "far"
        arm, leg = sk["limbs"][side]["arm"], sk["limbs"][side]["leg"]
        out += [(f"{which} upper arm", *arm[:2]), (f"{which} forearm", *arm[1:]),
                (f"{which} thigh", *leg[:2]), (f"{which} shin", *leg[1:3]), (f"{which} foot", *leg[2:])]
    return out


def depth_inside(p, box):
    return min(min(p[i] - box[2 * i], box[2 * i + 1] - p[i]) for i in range(3))


def gap_to(p, box):
    return vlen(tuple(max(box[2 * i] - p[i], 0.0, p[i] - box[2 * i + 1]) for i in range(3)))


def clips(move, samples=96):
    """How deep each body part gets into the equipment or the floor, past the hand that grips it."""
    out, boxes = {}, solids(move.props)
    grounded = not isinstance(move, Route) or move.floor

    def note(part, what, deep):
        if deep > CLIP:
            out[part, what] = max(out.get((part, what), 0), deep)

    for i in range(samples):
        sk = move.body(move.period * i / samples)
        if grounded:
            note("head", "the floor", HEAD_RADIUS - sk["head"][1])
        for box in boxes:
            note("head", "the equipment", HEAD_RADIUS - gap_to(sk["head"], box))
        for part, a, b in bones(sk):
            for j in range(13):
                p = lerp(a, b, j / 12)
                if grounded:
                    note(part, "the floor", -p[1])
                if part.endswith("forearm") and vlen(vsub(p, b)) < GRIP:
                    continue
                for box in boxes:
                    note(part, "the equipment", depth_inside(p, box))
    return out


def ends(move, samples=24):
    """Every hand and foot through a loop: where the pose wants it, and where the limb really ends."""
    out = {}
    for i in range(samples):
        p = move.at(move.period * i / samples)
        flat, deep = skeleton(p), skeleton_3d(p)
        for side in (0, 1):
            which = "near" if side == 0 else "far"
            for part, limb, targets, across in (("hand", "arm", "hands", "hand_z"), ("foot", "leg", "feet", "foot_z")):
                want = resolve(p[targets][side], flat["limbs"][side][limb][0], flat["hip"], flat["shoulder"], p["torso"])
                out.setdefault(f"{which} {part}", []).append(((*want, p[across][side]), deep["limbs"][side][limb][2:]))
    return out


def loose(move):
    """Hands and feet that stay put through the whole move without touching the floor or the equipment."""
    out, boxes = [], solids(move.props)
    for part, seen in ends(move).items():
        wants = [want for want, _ in seen]
        if any(vlen(vsub(want, wants[0])) > 0.3 for want in wants):
            continue
        for _, joints in seen:
            if min(min([p[1]] + [gap_to(p, box) for box in boxes]) for p in joints) > TOUCH[part.split()[1]]:
                out.append(part)
                break
    return out


def short(move):
    """Planted hands and feet that end away from where the pose puts them, because the limb cannot reach."""
    far = {}
    for part, seen in ends(move, 96).items():
        for (before, _), (want, joints) in zip(seen, seen[1:]):
            if vlen(vsub(want, before)) < 0.02:
                far[part] = max(far.get(part, 0), vlen(vsub(joints[0], want)))
    return {part: d for part, d in far.items() if d > REACH}


def off_route(move, samples=240):
    """What a climb gets wrong: a planted limb off its hold, two limbs loose at once, a joint bent the wrong way."""
    bad, boxes = set(), solids(move.props)
    for i in range(samples):
        t = move.period * i / samples
        sk, limbs = move.body(t), move.limb_ends(t)
        holds = [spot for spot, used in move.holds(t) if used]
        a, b, u = move.step(t)[:3]
        down = a.get("fall") or a.get("flat") or (u > 0 and b.get("fall"))
        if not down and sum(moving for _, moving in limbs.values()) > 1:
            bad.add("two limbs let go at once")
        for side, which in ((0, "right"), (1, "left")):
            arm, leg = sk["limbs"][side]["arm"], sk["limbs"][side]["leg"]
            for part, end, limb in (("hands", arm[2], arm), ("feet", leg[3], leg)):
                want, moving = limbs[part, side]
                if moving:
                    continue
                name = f"{which} {'hand' if part == 'hands' else 'foot'}"
                if vlen(vsub(end, want)) > REACH or (part == "feet" and abs(vlen(vsub(leg[3], leg[2])) - FOOT) > REACH):
                    bad.add(f"{name} cannot reach its hold")
                if min([vlen(vsub(want, h)) for h in holds] + [gap_to(want, box) for box in boxes]) > 0.1 and not down:
                    bad.add(f"{name} holds on to nothing")
            elbow, knee = (vsub(limb[1], lerp(limb[0], limb[2], 0.5)) for limb in (arm, leg))
            if elbow[0] > 4:
                bad.add(f"{which} elbow bends backwards")
            if knee[0] + knee[1] < -2:
                bad.add(f"{which} knee bends backwards")
        for part, a, b in bones(sk) + [("head", sk["head"], sk["head"])]:
            for j in range(13):
                x, y, _ = lerp(a, b, j / 12)
                inside = (x - wall_face(move.wall, y)) / math.hypot(1, move.wall[1])
                if y < move.wall[3] and inside > (CLIP if part != "head" else -HEAD_RADIUS + CLIP):
                    bad.add(f"{part} goes into the wall")
    start, end = move.body(0), move.body(move.period - 1e-6)
    if max(vlen(vsub(start[k], end[k])) for k in ("hip", "shoulder", "head")) > 0.1:
        bad.add("the loop jumps when it starts again")
    return sorted(bad)


def bent_wrong(sk):
    """Elbows and knees of a figure in space that fold against the joint, judged from the body and the toes."""
    up = vnorm(vsub(sk["shoulder"], sk["hip"]))
    right = vnorm(vsub(sk["limbs"][0]["arm"][0], sk["limbs"][1]["arm"][0]))
    ahead = (up[1] * right[2] - up[2] * right[1], up[2] * right[0] - up[0] * right[2],
             up[0] * right[1] - up[1] * right[0])
    out = []
    for side, which in ((0, "right"), (1, "left")):
        arm, leg = sk["limbs"][side]["arm"], sk["limbs"][side]["leg"]
        reach, shin, foot = vnorm(vsub(arm[2], arm[0])), vnorm(vsub(leg[2], leg[1])), vnorm(vsub(leg[3], leg[2]))
        inside = vsub(vscale(up, vdot(reach, ahead)), vscale(ahead, vdot(reach, up)))
        front = vsub(foot, vscale(shin, vdot(foot, shin)))
        for joint, limb, toward, wrong in (("elbow", arm, inside, 0.5), ("knee", leg, vscale(front, -1), 0.3)):
            bend = vsub(limb[1], lerp(limb[0], limb[2], 0.5))
            if vlen(bend) > 2 and vlen(toward) > 0.3 and vdot(vnorm(bend), vnorm(toward)) > wrong:
                out.append(f"{which} {joint}")
    return out


def off_pose(move, free=(), samples=96):
    """What a move posed in space gets wrong: a limb short of its point, a still hand or foot on nothing,
    a sliding foot, a joint bent backwards. free names the hands and feet meant to be in the air."""
    bad, short_by, seen, boxes = set(), {}, {}, solids(move.props)
    for i in range(samples):
        t = move.period * i / samples
        p, sk = move.at(t), move.body(t)
        bad |= {f"{joint} bends backwards" for joint in bent_wrong(sk)}
        for side, which in ((0, "right"), (1, "left")):
            arm, leg = sk["limbs"][side]["arm"], sk["limbs"][side]["leg"]
            for part, joints, want in (("hand", arm[2:], p["hands"][side]), ("foot", leg[2:], p["ankles"][side])):
                part = f"{which} {part}"
                short_by[part] = max(short_by.get(part, 0), vlen(vsub(joints[0], want)))
                seen.setdefault(part, []).append((want, joints))
    bad |= {f"{part} ends {far:.1f} short of its place" for part, far in short_by.items() if far > REACH}
    for part, spots in seen.items():
        first = spots[0][0]
        if part.endswith("foot") and not move.glide and max(
                math.hypot(want[0] - first[0], want[2] - first[2]) for want, _ in spots) > 1.5:
            bad.add(f"{part} slides")
        if part in free or part.split()[1] in free or any(vlen(vsub(want, first)) > 0.3 for want, _ in spots):
            continue
        if any(min(min([q[1]] + [gap_to(q, box) for box in boxes]) for q in joints) > TOUCH[part.split()[1]]
               for _, joints in spots):
            bad.add(f"{part} holds on to nothing")
    return sorted(bad)


def check():
    bad = []
    for name, move in every().items():
        for (part, what), deep in clips(move).items():
            bad.append(f"{name}: {part} goes {deep:.1f} into {what}")
        if isinstance(move, Posed):
            bad += [f"{name}: {what}" for what in off_pose(move, IN_THE_AIR.get(name, ()))]
            continue
        if isinstance(move, Route):
            bad += [f"{name}: {what}" for what in off_route(move)]
            continue
        if move.view != "front":
            free = IN_THE_AIR.get(name, ())
            bad += [f"{name}: {part} holds on to nothing" for part in loose(move) if part.split()[1] not in free]
            bad += [f"{name}: {part} ends {d:.1f} short of its place" for part, d in short(move).items()]
        if not move.glide:
            for (side, part), far in slides(move).items():
                if far > 1.5:
                    bad.append(f"{name}: {'near' if side == 0 else 'far'} {part} slides {far:.1f} along the floor")
        if move.view == "front":
            continue
        for limb, side, i, turn in joint_turns(name, move):
            if turn < -4:
                bad.append(f"{name}: {'near' if side == 0 else 'far'} {'elbow' if limb == 'arm' else 'knee'} "
                           f"bends backwards {-turn:.0f} deg at frame {i}")
    return bad


def sheet(path, names=None, frames=8, scale=3, accent="#7fb3d4"):
    moves = every()
    names = names or list(moves)
    cw, ch = W * scale, H * scale
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, cw * frames, ch * len(names))
    cr = cairo.Context(surf)
    cr.set_source_rgb(0.094, 0.106, 0.122)
    cr.paint()
    for row, name in enumerate(names):
        move = moves[name]
        for i in range(frames):
            cr.save()
            cr.translate(i * cw, row * ch)
            draw(cr, move, move.period * i / frames, accent, scale)
            cr.set_source_rgb(0.3, 0.3, 0.3)
            cr.rectangle(0, 0, cw, ch)
            cr.set_line_width(1)
            cr.stroke()
            if i == 0:
                cr.set_source_rgb(0.8, 0.8, 0.8)
                cr.move_to(4, 14)
                cr.set_font_size(12)
                cr.show_text(name)
            cr.restore()
    surf.write_to_png(path)


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["check"]:
        problems = check()
        print("\n".join(problems) or "every joint bends the right way, every foot stays planted, and nothing goes through anything")
        sys.exit(1 if problems else 0)
    sheet(sys.argv[1] if len(sys.argv) > 1 else "captures/figures.png", sys.argv[2:] or None)
