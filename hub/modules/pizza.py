"""Pizza size: how big a pizza really is, in centimetres, from its menu text and its photo.

The best source wins. A size the dish's own text states (30 cm, 50x50 cm, 12 inch) is taken as
said; a size the store states for its pizzas elsewhere on the menu comes next. Without one, the
dish photo is measured: Claude finds the pizza's rim and anything of known size in the picture
(a plate, cutlery, a soda can, a pizza box, a hand, and the toppings themselves: pepperoni slices,
cherry tomatoes, olives, basil leaves) and marks points on their outlines, and the geometry is
done here. A circle on a flat table photographed by a pinhole camera is an ellipse, and the cone
of rays through that ellipse has two circular sections, so the pizza's own rim gives the table's
orientation in closed form. Every outline is then cast back onto that plane, where the pizza and
the references can be compared at true scale with the tilt and the perspective taken out. The
focal length is unknown, so the measurement runs from a wide phone lens to a long one and the
spread widens the range. Each kind of reference says how many cm a plane unit is, with its own
spread (pepperoni sizes vary more than forks do); the kinds combine by inverse variance in log
space, a kind far from the rest is dropped, and the style's typical size is a weak prior. When
nothing in the photo has a known size, the style's typical size is the answer and says so.

Area follows from the diameter (or the sides of a square pizza), and calories from area times a
kcal per cm² that depends on the base and the toppings.
"""

import asyncio
import base64
import concurrent.futures
import json
import math
import re
import struct
import urllib.request

from .. import settings

MODEL = "claude-opus-5-5"
EFFORT = "medium"
VISION_TIMEOUT_S = 150
IMAGE_BYTES = 3_750_000
FETCH_TIMEOUT_S = 15
AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"

MIN_CM = 15
MAX_CM = 70
TEXT_RANGE_CM = 1.0
FOCALS = (1.0, 0.6, 1.6, 6.0)
FOCAL_MIN = 0.4
FOCAL_MAX = 8.0
FOCAL_STEPS = 33
POINT_NOISE = 0.006
OUTLINE_BIAS = 0.02
SEGMENT_BIAS = 0.03
PRIOR_SD = 0.25
OUTLIER_Z = 2.5
Z90 = 1.645
KCAL_SD = 0.2

KINDS = {
    "dinner_plate": (26.5, 0.08, "dinner plate"),
    "side_plate": (20.0, 0.10, "side plate"),
    "fork": (19.0, 0.06, "fork"),
    "knife": (22.5, 0.07, "knife"),
    "spoon": (18.0, 0.10, "spoon"),
    "chopsticks": (23.0, 0.06, "chopstick"),
    "soda_can": (6.6, 0.03, "soda can"),
    "pizza_box": (33.0, 0.30, "pizza box"),
    "pizza_cutter": (10.0, 0.12, "pizza cutter wheel"),
    "hand": (8.5, 0.10, "hand"),
    "card": (8.56, 0.01, "bank card"),
    "pepperoni": (4.5, 0.15, "pepperoni slice"),
    "salami": (8.0, 0.20, "salami slice"),
    "cherry_tomato": (2.8, 0.15, "cherry tomato"),
    "tomato_slice": (6.0, 0.20, "tomato slice"),
    "basil_leaf": (5.0, 0.30, "basil leaf"),
    "olive": (2.2, 0.20, "olive"),
    "olive_ring": (1.8, 0.20, "olive ring"),
    "mushroom_slice": (4.0, 0.25, "mushroom slice"),
    "jalapeno_ring": (2.8, 0.25, "jalapeno ring"),
}
PLURAL = {"knife": "knives", "box": "boxes", "tomato": "tomatoes", "leaf": "leaves"}

STYLES = {
    "neapolitan": (31.5, 0.06, 1.2, "Neapolitan"),
    "thin": (30.0, 0.10, 1.35, "thin crust"),
    "regular": (30.0, 0.10, 1.65, "regular"),
    "deep_pan": (28.0, 0.12, 2.4, "deep pan"),
}
SIZES = {
    "kids": (22.0, 0.12, "kids or small"),
    "regular": (30.0, 0.06, "almindelig or regular"),
    "large": (35.0, 0.08, "large"),
    "family": (45.0, 0.12, "family"),
    "xxl": (50.0, 0.12, "XXL"),
}
LOADED_KCAL = 0.3
LIGHT_KCAL = -0.1

SIZE_WORDS = (
    ("xxl", r"xxl|party|meterpizza"),
    ("family", r"famil(?:ie|y)\w*|xl|maxi"),
    ("kids", r"børne\w*|barne\w*|kids?|mini|lille|small|baby"),
    ("large", r"stor|large|big"),
    ("regular", r"alm\.?|almindelig|normal|regular|medium|mellem"),
)
STYLE_WORDS = (
    ("deep_pan", r"deep ?pan|pan pizza|chicago|detroit|tyk bund|thick crust"),
    ("neapolitan", r"napoli\w*|neapolitan\w*|napoletan\w*|stenovn\w*|stone ?oven|wood ?fired|brændeovn\w*"),
    ("thin", r"tynd bund|thin crust|romana|tynd"),
)
LOADED = r"pepperoni|salami|bacon|kebab|kød|meat|chorizo|ekstra ost|extra cheese|four cheese|4 oste|quattro formaggi|skinke|ham|pulled|bbq|stuffed crust|fyldt kant|shawarma|gyros"
LIGHT = r"margherita|marinara|veggie|grønt|vegetar\w*|vegan\w*|rucola|arugula"
PIZZA = r"\w*pizz\w*|calzone"
PIZZA_NAMES = r"margherita|pepperoni|napoli|quattro\w*|hawaii|marinara|diavola|capricciosa|vesuvio|funghi"
NOT_PIZZA = r"pasta|spaghetti|penne|tagliatelle|lasagne|toast|sandwich|salat|salad|burger|panini|wrap|bruschetta|suppe|soup"
FILLER = {"pizza", "pizzaen", "pizzas", "the", "a", "med", "with", "og", "and", "en", "et", "familie", "family", "alm",
          "almindelig", "stor", "large", "lille", "small", "xl", "xxl", "børne", "kids", "mini", "medium", "regular", "normal"}
NEAR = 0.2

CM = re.compile(r"(?<![\d.,])(\d{2}(?:[.,]\d)?)\s*(?:cm|centimeter)\b", re.I)
RECT = re.compile(r"(?<![\d.,])(\d{2})\s*[x×*]\s*(\d{2})\s*(?:cm)?\b", re.I)
INCH = re.compile(r"(?<![\d.,])(\d{1,2}(?:[.,]5)?)(?:\s*(?:inch(?:es)?|tommer)\b|(?:\"|”|'')(?!\s*(?!pizza)[^\W\d_]))", re.I)
DIAMETER = re.compile(r"(?:[Øø]|diameter|dia\.)\s?(\d{2})\b(?!\s*(?:kr|,-))", re.I)


class PizzaError(RuntimeError):
    pass


def _flat(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _has(pattern, text):
    return re.search(r"(?<!\w)(?:" + pattern + r")(?!\w)", text, re.I) is not None


def is_pizza(title, desc="", section=""):
    """A pizza by its name or its menu section; a pasta, toast or sandwich named after one is not."""
    title, desc, section = _flat(title), _flat(desc), _flat(section)
    if _has(NOT_PIZZA, title):
        return False
    if _has(PIZZA, title) or _has(PIZZA, section):
        return True
    return _has(PIZZA_NAMES, title) and not _has(NOT_PIZZA, f"{desc} {section}")


def size_word(text):
    for name, pattern in SIZE_WORDS:
        if _has(pattern, text):
            return name
    return None


def _style_name(value):
    value = str(value or "").strip().lower().replace(" ", "_").replace("-", "_")
    return value if value in STYLES else None


def style_of(text, hint=None, fallback=None):
    """The style he named, else the one the menu text names, else the fallback, else regular."""
    if _style_name(hint):
        return _style_name(hint)
    for name, pattern in STYLE_WORDS:
        if _has(pattern, text):
            return name
    return _style_name(fallback) or "regular"


def sizes_in(text):
    """Every pizza size a text states, as dicts with diameter (cm) and, for a square pizza, sides."""
    text = _flat(text)
    found, taken = [], []

    def keep(span, size):
        if any(span[0] < end and start < span[1] for start, end in taken):
            return
        taken.append(span)
        if MIN_CM <= size["cm"] <= MAX_CM and size not in found:
            found.append(size)

    for match in RECT.finditer(text):
        w, h = int(match.group(1)), int(match.group(2))
        if MIN_CM <= w <= MAX_CM and MIN_CM <= h <= MAX_CM:
            keep(match.span(), {"cm": round(2 * math.sqrt(w * h / math.pi), 1), "sides": (w, h)})
    for pattern, scale in ((CM, 1.0), (DIAMETER, 1.0), (INCH, 2.54)):
        for match in pattern.finditer(text):
            value = float(match.group(1).replace(",", ".")) * scale
            keep(match.span(), {"cm": round(value, 1)})
    return found


def area(size):
    if size.get("sides"):
        w, h = size["sides"]
        return float(w * h)
    return math.pi * (size["cm"] / 2) ** 2


def _pick(options, word):
    if len(options) == 1 or not word:
        return min(options, key=lambda s: (s["cm"] < 25, s["cm"]))
    want = SIZES[word][0]
    return min(options, key=lambda s: abs(s["cm"] - want))


def _near(size, word):
    return not word or abs(size["cm"] - SIZES[word][0]) <= NEAR * SIZES[word][0]


def from_text(title, desc="", section="", store_items=(), word=None):
    """A size the menu states for this dish, else for the store's pizzas, or None.

    word is the size he asked for (familie, alm), else the one in the dish's title; a size the store
    states for its other pizzas only counts when it fits that word."""
    own = f"{title} {desc} {section}"
    word = size_word(title) or word
    options = sizes_in(own)
    if options:
        chosen = _pick(options, word)
        reason = "the menu says " + _said(chosen)
        if len(options) > 1:
            reason += " (it lists " + ", ".join(_said(o) for o in options) + ")"
        return dict(chosen, source="menu", reason=reason, options=options)
    counts = {}
    for item in store_items or ():
        if not is_pizza(item.get("title"), item.get("desc"), item.get("section")):
            continue
        for size in sizes_in(f"{item.get('title', '')} {item.get('desc', '')} {item.get('section', '')}"):
            key = (size["cm"], size.get("sides"))
            counts[key] = counts.get(key, 0) + 1
    if not counts:
        return None
    options = [dict(cm=cm, **({"sides": sides} if sides else {})) for cm, sides in counts]
    if not any(_near(o, word) for o in options):
        return None
    if len(options) == 1:
        chosen = options[0]
    elif word:
        chosen = _pick(options, word)
    else:
        top = max(counts.values())
        chosen = _pick([o for o in options if counts[(o["cm"], o.get("sides"))] == top], None)
    reason = "the store's pizzas are " + _said(chosen)
    if len(options) > 1:
        reason = ("the store lists " + ", ".join(_said(o) for o in sorted(options, key=lambda o: o["cm"]))
                  + f" pizzas; {_said(chosen)} fits this one")
    return dict(chosen, source="store", reason=reason, options=options)


def _said(size):
    if size.get("sides"):
        return f"{size['sides'][0]}x{size['sides'][1]} cm"
    return f"{size['cm']:g} cm"


def typical(text, style, word=None):
    if word is None:
        word = size_word(text)
    if word and word != "regular":
        cm, sd, label = SIZES[word]
        return cm, sd, f"a typical {label} pizza"
    if word == "regular" and style == "regular":
        cm, sd, label = SIZES["regular"]
        return cm, sd, "a typical almindelig pizza"
    cm, sd, _kcal, label = STYLES[style]
    return cm, sd, f"a typical {label} pizza"


def kcal_density(text, style):
    density = STYLES[style][2]
    notes = [f"{density:g} kcal per cm² for a {STYLES[style][3]} base"]
    if _has(LOADED, text):
        density += LOADED_KCAL
        notes.append("more for meat or extra cheese")
    elif _has(LIGHT, text):
        density += LIGHT_KCAL
        notes.append("less for light toppings")
    return density, ", ".join(notes)


def _solve(a, b):
    n = len(b)
    m = [list(row) + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[pivot][col]) < 1e-12:
            raise ValueError("singular")
        m[col], m[pivot] = m[pivot], m[col]
        for r in range(n):
            if r != col and m[r][col]:
                k = m[r][col] / m[col][col]
                for c in range(col, n + 1):
                    m[r][c] -= k * m[col][c]
    return [m[i][n] / m[i][i] for i in range(n)]


def _lstsq(rows, rhs):
    k = len(rows[0])
    ata = [[sum(r[i] * r[j] for r in rows) for j in range(k)] for i in range(k)]
    atb = [sum(r[i] * y for r, y in zip(rows, rhs)) for i in range(k)]
    return _solve(ata, atb)


def _matmul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(len(b))) for j in range(len(b[0]))] for i in range(len(a))]


def _transpose(a):
    return [list(row) for row in zip(*a)]


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def _unit(v):
    norm = math.sqrt(_dot(v, v))
    return [x / norm for x in v]


def eigh3(m):
    """Eigenvalues and unit eigenvectors of a symmetric 3x3 matrix, by Jacobi rotations."""
    a = [list(map(float, row)) for row in m]
    v = [[1.0 if i == j else 0.0 for j in range(3)] for i in range(3)]
    scale = math.sqrt(sum(x * x for row in a for x in row)) or 1.0
    for _ in range(100):
        p, q = max(((0, 1), (0, 2), (1, 2)), key=lambda pq: abs(a[pq[0]][pq[1]]))
        if abs(a[p][q]) <= 1e-15 * scale:
            break
        theta = (a[q][q] - a[p][p]) / (2 * a[p][q])
        t = (1.0 if theta >= 0 else -1.0) / (abs(theta) + math.sqrt(theta * theta + 1))
        c = 1 / math.sqrt(t * t + 1)
        s = t * c
        for k in range(3):
            akp, akq = a[k][p], a[k][q]
            a[k][p], a[k][q] = c * akp - s * akq, s * akp + c * akq
        for k in range(3):
            apk, aqk = a[p][k], a[q][k]
            a[p][k], a[q][k] = c * apk - s * aqk, s * apk + c * aqk
        for k in range(3):
            vkp, vkq = v[k][p], v[k][q]
            v[k][p], v[k][q] = c * vkp - s * vkq, s * vkp + c * vkq
    return [a[i][i] for i in range(3)], [[v[k][i] for k in range(3)] for i in range(3)]


def fit_conic(points):
    """The conic through image points as a symmetric 3x3 matrix, or None when it is not an ellipse.

    Points are centred and scaled first so the normal equations stay well conditioned, and the fit
    fixes a + c = 1, which no ellipse violates."""
    if len(points) < 5:
        return None
    mx = sum(p[0] for p in points) / len(points)
    my = sum(p[1] for p in points) / len(points)
    s = math.sqrt(sum((p[0] - mx) ** 2 + (p[1] - my) ** 2 for p in points) / len(points)) or 1.0
    local = [((p[0] - mx) / s, (p[1] - my) / s) for p in points]
    try:
        a, b, d, e, g = _lstsq([[x * x - y * y, x * y, x, y, 1.0] for x, y in local], [-y * y for _x, y in local])
    except ValueError:
        return None
    c = 1 - a
    if a * c - b * b / 4 <= 0:
        return None
    conic = [[a, b / 2, d / 2], [b / 2, c, e / 2], [d / 2, e / 2, g]]
    t = [[1 / s, 0, -mx / s], [0, 1 / s, -my / s], [0, 0, 1]]
    return _matmul(_matmul(_transpose(t), conic), t)


def conic_centre(conic):
    (a, h), (h2, c) = conic[0][:2], conic[1][:2]
    return _solve([[a, h], [h2, c]], [-conic[0][2], -conic[1][2]])


def plane_normals(conic, focal, cx, cy):
    """The two unit normals of planes on which this image ellipse is a circle, oriented to face the camera.

    The camera's rays through the ellipse form the cone x'Qx = 0 with Q = K'CK. In Q's eigenbasis,
    l1 x² + l2 y² + l3 z² = 0 with l1 >= l2 > 0 > l3, and rewriting it as
    l2 |X|² = (l2 - l3) z² - (l1 - l2) x² shows that the planes sqrt(l2 - l3) z ± sqrt(l1 - l2) x = k
    cut it in circles."""
    k = [[focal, 0, cx], [0, focal, cy], [0, 0, 1]]
    q = _matmul(_matmul(_transpose(k), conic), k)
    values, vectors = eigh3(q)
    if sum(1 for v in values if v > 0) == 1:
        values = [-v for v in values]
    order = sorted(range(3), key=lambda i: -values[i])
    l1, l2, l3 = (values[i] for i in order)
    e1, e3 = vectors[order[0]], vectors[order[2]]
    if not (l2 > 0 > l3):
        return []
    span = l1 - l3
    a, b = math.sqrt(max(l1 - l2, 0) / span), math.sqrt(max(l2 - l3, 0) / span)
    centre = conic_centre(conic)
    ray = [(centre[0] - cx) / focal, (centre[1] - cy) / focal, 1.0]
    out = []
    for sign in (1, -1):
        n = _unit([sign * a * e1[i] + b * e3[i] for i in range(3)])
        if _dot(n, ray) < 0:
            n = [-x for x in n]
        if not any(max(abs(n[i] - m[i]) for i in range(3)) < 1e-9 for m in out):
            out.append(n)
    return out


def on_plane(points, normal, focal, cx, cy):
    """Image points cast onto the plane n.X = 1, in 2D coordinates of that plane."""
    u1 = _cross(normal, [0.0, 1.0, 0.0])
    if _dot(u1, u1) < 1e-12:
        u1 = _cross(normal, [1.0, 0.0, 0.0])
    u1 = _unit(u1)
    u2 = _cross(normal, u1)
    out = []
    for px, py in points:
        ray = [(px - cx) / focal, (py - cy) / focal, 1.0]
        depth = _dot(normal, ray)
        if depth <= 1e-9:
            return None
        world = [x / depth for x in ray]
        out.append((_dot(world, u1), _dot(world, u2)))
    return out


def fit_circle(points):
    """(cx, cy, r, rms) of the least squares circle through 2D points."""
    d, e, f = _lstsq([[x, y, 1.0] for x, y in points], [x * x + y * y for x, y in points])
    cx, cy = d / 2, e / 2
    r = math.sqrt(max(f + cx * cx + cy * cy, 0.0))
    rms = math.sqrt(sum((math.hypot(x - cx, y - cy) - r) ** 2 for x, y in points) / len(points))
    return cx, cy, r, rms


def _span(points):
    return max(math.dist(a, b) for i, a in enumerate(points) for b in points[i + 1:])


def size_on_plane(points, shape, normal, focal, cx, cy):
    """(size, rms over size) of an object on the plane: a fitted circle's diameter, or a segment's length."""
    flat = on_plane(points, normal, focal, cx, cy)
    if not flat or len(flat) < 2:
        return None
    if shape == "outline" and len(flat) >= 5:
        try:
            _x, _y, r, rms = fit_circle(flat)
        except ValueError:
            return None
        return (2 * r, rms / r) if r > 0 else None
    span = _span(flat)
    return (span, 0.0) if span > 0 else None


def _pixels(points, width, height):
    out = []
    for point in points if isinstance(points, list) else ():
        try:
            x, y = float(point[0]), float(point[1])
        except (TypeError, ValueError, IndexError):
            continue
        if -50 <= x <= 1050 and -50 <= y <= 1050:
            out.append((x / 1000 * width, y / 1000 * height))
    return out


def _image_span(points):
    return _span(points) if len(points) >= 2 else 0.0


def _measurement_sd(points, shape, rms, diag):
    span = _image_span(points)
    if span <= 0:
        return None
    noise = POINT_NOISE * diag
    if shape == "outline" and len(points) >= 5:
        point = max(noise / (span / 2), rms)
        return math.sqrt(2 * point * point / len(points) + OUTLINE_BIAS ** 2)
    return math.sqrt(2 * (noise / span) ** 2 + SEGMENT_BIAS ** 2)


def _combine(estimates):
    """Inverse variance mean of (log value, sd) pairs, as (log value, sd)."""
    weights = [1 / (sd * sd) for _value, sd in estimates]
    total = sum(weights)
    return sum(w * v for w, (v, _sd) in zip(weights, estimates)) / total, math.sqrt(1 / total)


def _scale(pizza, refs, normal, focal, cx, cy, diag):
    """cm per plane unit from every reference, grouped by kind, as {kind: (log scale, sd, count, ...)},
    with the pizza's size on the plane."""
    measured = size_on_plane(pizza, "outline", normal, focal, cx, cy)
    if not measured:
        return None
    pizza_size, pizza_rms = measured
    kinds = {}
    for ref in refs:
        got = size_on_plane(ref["points"], ref["shape"], normal, focal, cx, cy)
        sd = _measurement_sd(ref["points"], ref["shape"], got[1] if got else 0, diag)
        if not got or not sd:
            continue
        kinds.setdefault(ref["kind"], []).append((math.log(KINDS[ref["kind"]][0] / got[0]), sd, got[1]))
    by_kind = {}
    for kind, found in kinds.items():
        values = [v for v, _sd, _rms in found]
        mean = sum(values) / len(values)
        meas = math.sqrt(sum(sd * sd for _v, sd, _r in found) / len(found)) / math.sqrt(len(found))
        if len(found) >= 3:
            spread = math.sqrt(sum((v - mean) ** 2 for v in values) / (len(values) - 1)) / math.sqrt(len(values))
            meas = max(meas, spread)
        by_kind[kind] = (mean, math.sqrt(meas ** 2 + KINDS[kind][1] ** 2), len(found),
                         sum(r for _v, _sd, r in found) / len(found))
    return pizza_size, _measurement_sd(pizza, "outline", pizza_rms, diag), by_kind


def _robust(by_kind):
    """The kinds that agree: each is held against the rest combined, and the worst is dropped while it is
    further from them than its spread and theirs allow. Two kinds that disagree keep the surer one."""
    kept = dict(by_kind)
    while len(kept) >= 2:
        def distance(kind):
            rest = _combine([(v, s) for k, (v, s, *_x) in kept.items() if k != kind])
            return abs(kept[kind][0] - rest[0]) / math.hypot(kept[kind][1], rest[1])
        worst = max(kept, key=distance)
        if distance(worst) <= OUTLIER_Z:
            break
        if len(kept) == 2:
            worst = max(kept, key=lambda k: kept[k][1])
        kept.pop(worst)
    return kept


def _roundness(normal, round_refs, focal, cx, cy):
    fits = [size_on_plane(r["points"], "outline", normal, focal, cx, cy) for r in round_refs]
    return sum(f[1] if f else 1.0 for f in fits) / len(fits)


def _poses(conic, round_refs, focal, cx, cy):
    """[(normal, roundness)] at this focal length, likeliest first: the plane on which the round references come
    out roundest, else the one with the near side lower in the picture, the way food is photographed."""
    normals = (plane_normals(conic, focal, cx, cy) if conic else []) or [[0.0, 0.0, 1.0]]
    if round_refs:
        return sorted(((n, _roundness(n, round_refs, focal, cx, cy)) for n in normals), key=lambda p: p[1])
    return [(n, None) for n in sorted(normals, key=lambda n: -n[1])]


def focal_runs(conic, refs, cx, cy, diag):
    """[(focal, normal)] to measure at, the main one first, and whether the round references calibrated it.

    A circle cast back with the wrong focal length or the wrong plane comes out oval, so with round
    references in the picture (a plate, pepperoni) the focal length is the one that makes them roundest,
    within what the points' own scatter allows. Without them, a wide phone lens to a long one."""
    round_refs = [r for r in refs if r["shape"] == "outline" and len(r["points"]) >= 6]
    if not round_refs:
        runs = []
        for mult in FOCALS:
            runs.extend((mult * diag, n) for n, _r in _poses(conic, (), mult * diag, cx, cy))
        return runs, False
    steps = [FOCAL_MIN * (FOCAL_MAX / FOCAL_MIN) ** (i / (FOCAL_STEPS - 1)) for i in range(FOCAL_STEPS)]
    scored = [(pose, mult * diag) for mult in steps for pose in _poses(conic, round_refs, mult * diag, cx, cy)]
    (best, best_r), best_f = min(scored, key=lambda s: s[0][1])
    points = sum(len(r["points"]) for r in round_refs)
    limit = max(best_r * math.sqrt(1 + 3 / math.sqrt(points)), best_r + 0.003)
    return [(best_f, best)] + [(f, n) for (n, r), f in scored if r <= limit and n is not best], True


def measure(found, width, height, prior):
    """A photo estimate from what the vision model marked, or None when the pizza's rim is not there.

    found has pizza (points as [x, y] in thousandths of the width and height) and references (kind,
    shape outline or segment, points). prior is (cm, sd) for the style. Returns a dict with cm, sd,
    the kinds used and dropped, the tilt, and whether the focal length was calibrated."""
    held = found.get("pizza")
    pizza = _pixels(held.get("rim") if isinstance(held, dict) else None, width, height)
    if len(pizza) < 5:
        return None
    refs = []
    listed = found.get("references")
    for ref in listed if isinstance(listed, list) else ():
        if not isinstance(ref, dict) or ref.get("kind") not in KINDS:
            continue
        points = _pixels(ref.get("points"), width, height)
        shape = "outline" if ref.get("shape") == "outline" else "segment"
        if len(points) >= 2:
            refs.append({"kind": ref["kind"], "shape": shape, "points": points})
    conic = fit_conic(pizza)
    cx, cy, diag = width / 2, height / 2, math.hypot(width, height)
    plan, calibrated = focal_runs(conic, refs, cx, cy, diag)
    runs = []
    for focal, normal in plan:
        got = _scale(pizza, refs, normal, focal, cx, cy, diag)
        if got:
            runs.append((focal, normal, got))
    if not runs or runs[0][0] != plan[0][0]:
        return None
    _focal, normal, (pizza_size, pizza_sd, by_kind) = runs[0]
    centre = conic_centre(conic) if conic else (cx, cy)
    ray = _unit([(centre[0] - cx) / diag, (centre[1] - cy) / diag, 1.0])
    tilt = math.degrees(math.acos(min(1.0, abs(_dot(normal, ray)))))
    if not by_kind:
        return {"cm": None, "tilt": tilt, "kinds": {}, "dropped": []}
    kept = _robust(by_kind)
    scale, scale_sd = _combine([(v, s) for v, s, *_ in kept.values()])
    log_cm = scale + math.log(pizza_size)
    sd = math.hypot(scale_sd, pizza_sd)
    spread = []
    for _f, _n, (size, _psd, kinds) in runs:
        use = [(kinds[k][0], kinds[k][1]) for k in kept if k in kinds]
        if use:
            spread.append(_combine(use)[0] + math.log(size))
    if len(spread) > 1:
        sd = math.hypot(sd, (max(spread) - min(spread)) / (2 * math.sqrt(3)))
    photo_cm = math.exp(log_cm)
    if prior:
        log_cm, sd = _combine([(log_cm, sd), (math.log(prior[0]), max(prior[1], PRIOR_SD))])
    return {
        "cm": math.exp(log_cm), "sd": sd, "photo_cm": photo_cm, "tilt": tilt, "calibrated": calibrated,
        "kinds": {k: {"n": v[2], "cm": math.exp(v[0] + math.log(pizza_size))} for k, v in kept.items()},
        "dropped": sorted(set(by_kind) - set(kept)),
    }


def image_size(data):
    """(width, height) of a JPEG, PNG, WebP or GIF from its header, or None."""
    data = bytes(data or b"")
    try:
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            return struct.unpack(">II", data[16:24])
        if data[:6] in (b"GIF87a", b"GIF89a"):
            return struct.unpack("<HH", data[6:10])
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            chunk = data[12:16]
            if chunk == b"VP8 ":
                w, h = struct.unpack("<HH", data[26:30])
                return w & 0x3FFF, h & 0x3FFF
            if chunk == b"VP8L":
                bits = int.from_bytes(data[21:25], "little")
                return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
            if chunk == b"VP8X":
                return 1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little")
        if data[:2] == b"\xff\xd8":
            i = 2
            while i + 9 < len(data):
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7 or marker == 0xFF:
                    i += 1 if marker == 0xFF else 2
                    continue
                length = struct.unpack(">H", data[i + 2:i + 4])[0]
                if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                    h, w = struct.unpack(">HH", data[i + 5:i + 9])
                    return w, h
                i += 2 + length
    except struct.error:
        return None
    return None


def media_type(data):
    head = bytes(data[:12])
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if head[:3] == b"GIF":
        return "image/gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head[:2] == b"\xff\xd8":
        return "image/jpeg"
    return None


def fetch_image(url):
    if not str(url or "").startswith("https://"):
        raise PizzaError("the picture needs an https address")
    request = urllib.request.Request(url, headers={"user-agent": AGENT})
    try:
        with urllib.request.urlopen(request, timeout=FETCH_TIMEOUT_S) as response:
            data = response.read(IMAGE_BYTES + 1)
    except OSError as error:
        raise PizzaError(f"could not fetch the picture: {error}")
    if len(data) > IMAGE_BYTES:
        raise PizzaError("the picture is too big")
    return data


VISION_SYSTEM = (
    "You mark objects in a food photo so code can measure a pizza's real size. Coordinates are [x, y] in "
    "thousandths of the image: x from 0 at the left edge to 1000 at the right, y from 0 at the top to 1000 at the "
    "bottom, whatever the image's pixel size. Be precise; the geometry depends on where your points land.\n\n"
    "1. The pizza: 12 to 16 points spread evenly around the outer edge of its crust, where crust meets plate, "
    "board or table. If part of the rim is outside the picture or hidden, mark only the visible part, spread "
    "along it. If there are several pizzas, mark the largest whole one.\n"
    "2. References: every object of known size you can see clearly, each instance separately, at most 6 of a "
    "kind. kind is one of: " + ", ".join(KINDS) + ". Round things lying flat (plates, pepperoni, salami, "
    "tomato slices, olive rings, mushroom slices, jalapeno rings, cherry tomato halves, a pizza cutter's wheel) are shape "
    "outline with 6 to 10 points around their edge. Long things are shape segment with exactly 2 points: a "
    "fork, knife, spoon or chopsticks tip to end, a basil leaf tip to stem, a whole olive end to end, a hand across "
    "the knuckles, a bank card along its long edge, one side of a pizza box along its top edge, a standing soda "
    "can across its width at the bottom. Leave out anything you are unsure of; a wrong reference is worse than "
    "none. Only toppings whose whole outline you can see.\n"
    "3. style: neapolitan (puffy blistered rim, wood fired look), thin, regular, deep_pan, or unknown.\n\n"
    "Answer with one JSON object and nothing else:\n"
    "{\"pizza\": {\"rim\": [[x, y], ...]} or null, \"references\": [{\"kind\": \"pepperoni\", \"shape\": "
    "\"outline\", \"points\": [[x, y], ...]}], \"style\": \"regular\", \"seen\": \"what is in the photo in a few words\"}"
)


def _parse(text):
    text = str(text or "")
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise PizzaError("the vision model did not answer with JSON")
    try:
        found = json.loads(text[start:end + 1])
    except ValueError:
        raise PizzaError("the vision model's JSON did not parse")
    if not isinstance(found, dict):
        raise PizzaError("the vision model's answer was not an object")
    return found


def look(data, context=""):
    """What Claude marks on the photo, through the claude CLI on the subscription."""
    from .. import threads

    kind = media_type(data)
    if not kind:
        raise PizzaError("the picture is not a JPEG, PNG, WebP or GIF")
    model = str(settings.get("food.pizza_model") or MODEL)
    effort = str(settings.get("food.pizza_effort") or EFFORT)
    quick = threads.Quick(VISION_SYSTEM, model=model, effort=effort)
    content = [
        {"type": "image", "source": {"type": "base64", "media_type": kind, "data": base64.b64encode(data).decode()}},
        {"type": "text", "text": "Mark this photo." + (f" The menu calls it: {context}" if context else "")},
    ]
    async def ask():
        try:
            return await asyncio.wait_for(quick.ask(content), VISION_TIMEOUT_S)
        finally:
            await asyncio.sleep(0.2)

    with concurrent.futures.ThreadPoolExecutor(1) as pool:
        try:
            answer = pool.submit(asyncio.run, ask()).result()
        except Exception as error:
            raise PizzaError(f"the vision model failed: {str(error)[:160]}")
    return _parse(answer)


def estimate(title="", desc="", section="", store_items=(), image=None, style=None, measure_photo=None, vision=None,
             word=None):
    """The pizza's size as a dict: cm, low, high, confidence, area, kcal, kcal_low, kcal_high, source, reason.

    image is the photo's bytes. measure_photo True always measures it, False never, None only when the
    text does not say. word is the size he asked for. vision replaces the call to Claude (tests)."""
    word = size_word(title) or word
    text = _flat(f"{title} {desc} {section}")
    stated = from_text(title, desc, section, store_items, word)
    seen = {}
    photo = None
    problem = None
    if image is not None and (measure_photo or (measure_photo is None and not stated)):
        size = image_size(image)
        if not size or not all(size):
            problem = "the picture's size could not be read"
        else:
            try:
                seen = (vision or look)(image, _flat(f"{title} {desc}")[:200])
            except PizzaError as error:
                problem = str(error)
    style = style_of(text, style, seen.get("style"))
    prior_cm, prior_sd, prior_reason = typical(text, style, word or size_word(text))
    if seen:
        photo = measure(seen, *image_size(image), (prior_cm, prior_sd))
    if stated:
        cm = stated["cm"]
        out = _result(cm, cm - TEXT_RANGE_CM, cm + TEXT_RANGE_CM, "high", stated, stated["source"], stated["reason"],
                      text, style)
    elif photo and photo.get("cm"):
        out = _from_photo(photo, text, style)
    else:
        if image is None:
            why = f"{prior_reason}, since the menu gives no size and there is no photo"
        elif problem:
            why = f"{prior_reason}; the photo was not measured: {problem}"
        elif photo:
            why = f"{prior_reason}, since nothing in the photo has a known size"
        elif seen:
            why = f"{prior_reason}, since the photo shows no clear pizza rim"
        else:
            why = f"{prior_reason}, since the menu gives no size"
        low, high = prior_cm * math.exp(-Z90 * prior_sd), prior_cm * math.exp(Z90 * prior_sd)
        out = _result(prior_cm, low, high, "low", {"cm": prior_cm}, "typical", why, text, style)
    if photo and photo.get("cm") and out["source"] != "photo":
        out["photo"] = _photo_line(photo)
    return out


def named(kind, count=1):
    """A reference kind in words: "a fork", "6 pepperoni slices"."""
    noun = KINDS[kind][2]
    if count == 1:
        return ("an " if noun[0] in "aeiou" else "a ") + noun
    head, _, last = noun.rpartition(" ")
    last = PLURAL.get(last, last + "s")
    return f"{count} {head + ' ' if head else ''}{last}"


def _from_photo(photo, text, style):
    cm, sd = photo["cm"], photo["sd"]
    confidence = "high" if sd < 0.05 else "medium" if sd < 0.10 else "low"
    used = sorted(photo["kinds"].items(), key=lambda kv: -kv[1]["n"])
    reason = f"measured in the photo against {_join(named(k, v['n']) for k, v in used)}, with the {photo['tilt']:.0f}° tilt taken out"
    if photo.get("calibrated"):
        reason += " and the lens worked out from how round the round things come back"
    if len(used) > 1:
        reason += " (" + ", ".join(f"{named(k, v['n'])} {'say' if v['n'] > 1 else 'says'} {v['cm']:.0f} cm" for k, v in used) + ")"
    if photo["dropped"]:
        reason += "; left out " + _join(named(k, 2).split(" ", 1)[1] for k in photo["dropped"]) + ", which disagreed with the rest"
    low, high = cm * math.exp(-Z90 * sd), cm * math.exp(Z90 * sd)
    return _result(cm, low, high, confidence, {"cm": cm}, "photo", reason, text, style)


def _photo_line(photo):
    low, high = photo["cm"] * math.exp(-Z90 * photo["sd"]), photo["cm"] * math.exp(Z90 * photo["sd"])
    return f"the photo says about {photo['cm']:.0f} cm ({low:.0f} to {high:.0f})"


def _join(words):
    words = list(words)
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def _result(cm, low, high, confidence, size, source, reason, text, style):
    square = size.get("sides")
    surface = area(size) if square else math.pi * (cm / 2) ** 2
    density, kcal_reason = kcal_density(text, style)
    kcal = surface * density
    return {
        "cm": round(cm, 1), "low": round(low, 1), "high": round(high, 1), "confidence": confidence,
        "sides": square, "area": round(surface), "kcal": round(kcal), "kcal_low": round(kcal * math.exp(-Z90 * KCAL_SD)),
        "kcal_high": round(kcal * math.exp(Z90 * KCAL_SD)), "kcal_reason": kcal_reason, "style": style,
        "source": source, "reason": reason,
    }


def report(result, name=""):
    shape = f", a {result['sides'][0]}x{result['sides'][1]} cm square" if result.get("sides") else ""
    lines = [
        f"{name + ': ' if name else ''}about {result['cm']:.0f} cm across{shape} ({result['low']:.0f} to "
        f"{result['high']:.0f} cm), confidence {result['confidence']}. Area about {result['area']} cm².",
        f"How: {result['reason']}.",
        f"Calories: about {result['kcal']} kcal for the whole pizza ({result['kcal_low']} to {result['kcal_high']}), "
        f"from the area at {result['kcal_reason']}.",
    ]
    if result.get("photo"):
        lines.append(f"Cross-check: {result['photo']}.")
    return "\n".join(lines)


def short(result):
    """One clause for a dish line: size, area and calories."""
    return f"pizza about {result['cm']:.0f} cm, {result['area']} cm², about {result['kcal']} kcal whole ({result['reason']})"
