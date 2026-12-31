import json
import math
import struct
import sys
import tempfile
import time
import unittest
import zlib
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import db, images, lockguard, modules, tools
from hub.parts.food import food, pizza

try:
    import numpy as np
except ImportError:
    np = None

TABLE, PLATE, FORK, PIZZA, PEPPERONI = 1, 2, 3, 4, 10
COLOURS = {0: (40, 40, 48), TABLE: (150, 105, 70), PLATE: (245, 245, 240), FORK: (190, 190, 200), PIZZA: (225, 170, 90)}


def png(rgb):
    height, width, _ = rgb.shape
    raw = b"".join(b"\x00" + rgb[y].astype("uint8").tobytes() for y in range(height))

    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


class Scene:
    """A table photographed by a pinhole camera: every pixel's ray is cut with the table plane, so each
    object is drawn with exact perspective. Sizes in cm, the camera tilted by pitch degrees."""

    def __init__(self, pitch, distance=60.0, width=900, height=700, focal=1.0):
        self.width, self.height = width, height
        self.focal = focal * math.hypot(width, height)
        tilt = math.radians(pitch)
        self.normal = np.array([0.0, math.sin(tilt), math.cos(tilt)])
        self.u1 = np.array([1.0, 0.0, 0.0])
        self.u2 = np.cross(self.normal, self.u1)
        self.d = distance
        self.shapes = []

    def disc(self, label, x, y, diameter):
        self.shapes.append(("disc", label, x, y, diameter / 2))

    def bar(self, label, x, y, length, width):
        self.shapes.append(("bar", label, x, y, length / 2, width / 2))

    def render(self):
        v, u = np.mgrid[0:self.height, 0:self.width].astype(float)
        rays = np.stack([(u + 0.5 - self.width / 2) / self.focal, (v + 0.5 - self.height / 2) / self.focal,
                         np.ones_like(u)], axis=-1)
        facing = rays @ self.normal
        t = np.where(facing > 1e-6, self.d / np.maximum(facing, 1e-6), np.inf)
        world = rays * t[..., None]
        axis = np.array([0.0, 0.0, self.d / self.normal[2]])
        px, py = world @ self.u1 - axis @ self.u1, world @ self.u2 - axis @ self.u2
        labels = np.where(np.isfinite(t), TABLE, 0)
        for shape in self.shapes:
            if shape[0] == "disc":
                _k, label, x, y, r = shape
                inside = (px - x) ** 2 + (py - y) ** 2 <= r * r
            else:
                _k, label, x, y, half_l, half_w = shape
                inside = (np.abs(px - x) <= half_l) & (np.abs(py - y) <= half_w)
            labels = np.where(inside & np.isfinite(t), label, labels)
        rgb = np.zeros((self.height, self.width, 3))
        for label in np.unique(labels):
            colour = COLOURS.get(int(label), (180, 40, 30))
            rgb[labels == label] = colour
        return labels, png(rgb)


def outline(labels, label, count=14, inner=()):
    """Points on the outer edge of a label, the way the vision model marks a rim: one per direction from its centre."""
    mask = np.isin(labels, (label, *inner))
    ys, xs = np.nonzero(mask)
    cy, cx = ys.mean(), xs.mean()
    edge = mask & ~(np.roll(mask, 1, 0) & np.roll(mask, -1, 0) & np.roll(mask, 1, 1) & np.roll(mask, -1, 1))
    ey, ex = np.nonzero(edge)
    angles = np.arctan2(ey - cy, ex - cx)
    reach = np.hypot(ey - cy, ex - cx)
    points = []
    for k in range(count):
        want = -math.pi + 2 * math.pi * k / count
        near = np.abs((angles - want + math.pi) % (2 * math.pi) - math.pi) < math.pi / count
        if near.any():
            i = np.flatnonzero(near)[np.argmax(reach[near])]
            points.append((ex[i] + 0.5, ey[i] + 0.5))
    return points


def ends(labels, label):
    ys, xs = np.nonzero(labels == label)
    points = np.stack([xs, ys], axis=1).astype(float)
    axis = np.linalg.svd(points - points.mean(0))[2][0]
    along = (points - points.mean(0)) @ axis
    return [tuple(points[np.argmin(along)] + 0.5), tuple(points[np.argmax(along)] + 0.5)]


def thousandths(points, width, height):
    return [[round(x / width * 1000, 1), round(y / height * 1000, 1)] for x, y in points]


def stand_in(labels, width, height, plate=True, fork=True, pepperoni=0):
    """What the vision model would answer for a scene, read from its label map."""
    refs = []
    if plate:
        refs.append({"kind": "dinner_plate", "shape": "outline", "points": thousandths(outline(labels, PLATE, 10), width, height)})
    if fork:
        refs.append({"kind": "fork", "shape": "segment", "points": thousandths(ends(labels, FORK), width, height)})
    for k in range(pepperoni):
        refs.append({"kind": "pepperoni", "shape": "outline", "points": thousandths(outline(labels, PEPPERONI + k, 8), width, height)})
    rim = outline(labels, PIZZA, 14, inner=tuple(PEPPERONI + k for k in range(pepperoni)))
    return {"pizza": {"rim": thousandths(rim, width, height)}, "references": refs, "style": "regular"}


@unittest.skipIf(np is None, "numpy renders the synthetic photos")
class SyntheticPhotoTest(unittest.TestCase):
    def run_scene(self, scene, **kinds):
        labels, image = scene.render()
        self.assertEqual(images.image_size(image), (scene.width, scene.height))
        found = stand_in(labels, scene.width, scene.height, **kinds)
        return pizza.estimate("Pizza", image=image, vision=lambda data, context: found)

    def test_a_tilted_photo_with_a_plate_and_a_fork(self):
        scene = Scene(pitch=50)
        scene.disc(PIZZA, -4, 0, 33.0)
        scene.disc(PLATE, 24, -6, 26.5)
        scene.bar(FORK, 24, 14, 19.0, 2.0)
        result = self.run_scene(scene)
        self.assertEqual(result["source"], "photo")
        self.assertAlmostEqual(result["cm"], 33.0, delta=33 * 0.04)
        self.assertLessEqual(result["low"], 33.0)
        self.assertGreaterEqual(result["high"], 33.0)
        self.assertIn("dinner plate", result["reason"])
        self.assertIn("fork", result["reason"])

    def test_a_steep_tilt_is_corrected_not_read_off_the_squashed_ellipse(self):
        scene = Scene(pitch=65, distance=55)
        scene.disc(PIZZA, 0, 2, 40.0)
        scene.disc(PLATE, 0, -30, 26.5)
        labels, image = scene.render()
        found = stand_in(labels, scene.width, scene.height, fork=False)
        result = pizza.estimate("Familiepizza", image=image, vision=lambda data, context: found)
        self.assertAlmostEqual(result["cm"], 40.0, delta=40 * 0.06)
        self.assertGreaterEqual(float(result["reason"].split("° tilt")[0].rsplit(" ", 1)[1]), 50)

    def test_pepperoni_alone_gives_a_rough_size(self):
        scene = Scene(pitch=20, distance=50)
        scene.disc(PIZZA, 0, 0, 30.0)
        spots = [(-7, -6), (6, -7), (0, 0), (-8, 6), (7, 6), (0, 10)]
        for k, (x, y) in enumerate(spots):
            scene.disc(PEPPERONI + k, x, y, 4.5)
        result = self.run_scene(scene, plate=False, fork=False, pepperoni=len(spots))
        self.assertEqual(result["source"], "photo")
        self.assertAlmostEqual(result["cm"], 30.0, delta=30 * 0.08)
        self.assertIn("6 pepperoni slices", result["reason"])
        self.assertLessEqual(result["low"], 30.0)
        self.assertGreaterEqual(result["high"], 30.0)

    def test_a_wrong_reference_is_outvoted(self):
        scene = Scene(pitch=40, distance=80)
        scene.disc(PIZZA, -10, 0, 33.0)
        scene.disc(PLATE, 22, -4, 26.5)
        scene.bar(FORK, 22, 16, 19.0, 2.0)
        for k, (x, y) in enumerate([(-16, -4), (-4, -8), (-10, 8)]):
            scene.disc(PEPPERONI + k, x, y, 4.5)
        labels, image = scene.render()
        found = stand_in(labels, scene.width, scene.height, pepperoni=3)
        found["references"].append({"kind": "soda_can", "shape": "segment",
                                     "points": found["references"][1]["points"]})
        result = pizza.estimate("Pizza", image=image, vision=lambda data, context: found)
        self.assertAlmostEqual(result["cm"], 33.0, delta=33 * 0.05)
        self.assertIn("left out soda cans", result["reason"])


class GeometryTest(unittest.TestCase):
    def test_the_eigen_decomposition_rebuilds_the_matrix(self):
        m = [[4.0, 1.0, -2.0], [1.0, 2.0, 0.5], [-2.0, 0.5, -3.0]]
        values, vectors = pizza.eigh3(m)
        for value, vector in zip(values, vectors):
            image = [sum(m[i][j] * vector[j] for j in range(3)) for i in range(3)]
            for a, b in zip(image, vector):
                self.assertAlmostEqual(a, value * b, places=9)

    def test_a_circle_seen_at_an_angle_comes_back_round_on_its_plane(self):
        focal, cx, cy = 1000.0, 400.0, 300.0
        tilt = math.radians(40)
        normal = [0.0, math.sin(tilt), math.cos(tilt)]
        u1, u2 = [1.0, 0.0, 0.0], [0.0, math.cos(tilt), -math.sin(tilt)]
        centre = [3.0, 0.0, 0.0]
        d = 50.0
        base = [normal[i] * d for i in range(3)]
        points = []
        for k in range(12):
            a = 2 * math.pi * k / 12
            world = [base[i] + (centre[0] + 15 * math.cos(a)) * u1[i] + 15 * math.sin(a) * u2[i] for i in range(3)]
            points.append((cx + focal * world[0] / world[2], cy + focal * world[1] / world[2]))
        conic = pizza.fit_conic(points)
        normals = pizza.plane_normals(conic, focal, cx, cy)
        self.assertTrue(any(max(abs(a - b) for a, b in zip(n, normal)) < 1e-6 for n in normals))
        size, rms = pizza.size_on_plane(points, "outline", normal, focal, cx, cy)
        self.assertLess(rms, 1e-9)
        self.assertAlmostEqual(size * d, 30.0, places=6)

    def test_scattered_points_are_not_an_ellipse(self):
        self.assertIsNone(pizza.fit_conic([(0, 0), (1, 0), (2, 0), (3, 0), (4, 0)]))


class TextTest(unittest.TestCase):
    def test_the_dish_states_its_size(self):
        result = pizza.estimate("Pepperoni pizza 30 cm", "tomat, ost, pepperoni")
        self.assertEqual((result["cm"], result["source"], result["confidence"]), (30, "menu", "high"))
        self.assertEqual(result["area"], 707)
        self.assertEqual(result["kcal"], round(math.pi * 15 ** 2 * (1.65 + 0.3)))

    def test_sizes_are_read_in_many_spellings(self):
        self.assertEqual([s["cm"] for s in pizza.sizes_in("Ø 32 og familie 45cm")], [45, 32])
        self.assertEqual(pizza.sizes_in('a 12" pizza')[0]["cm"], 30.5)
        square = pizza.sizes_in("Familiepizza 50x50 cm")
        self.assertEqual(square[0]["sides"], (50, 50))
        self.assertAlmostEqual(square[0]["cm"], 56.4, places=1)
        self.assertEqual(pizza.sizes_in("Pizza 89 kr, 2 stk"), [])

    def test_a_square_pizza_has_the_area_of_its_sides(self):
        result = pizza.estimate("Familiepizza 50x50 cm")
        self.assertEqual(result["area"], 2500)
        self.assertIn("50x50 cm square", pizza.report(result))

    def test_several_sizes_on_the_dish_pick_the_one_its_name_asks_for(self):
        result = pizza.estimate("Familie Hawaii", "Alm. 30 cm eller familie 45 cm")
        self.assertEqual(result["cm"], 45)
        self.assertIn("lists 30 cm, 45 cm", result["reason"])
        self.assertEqual(pizza.estimate("Hawaii", "Alm. 30 cm eller familie 45 cm")["cm"], 30)

    def test_the_store_states_the_size_elsewhere_on_its_menu(self):
        items = [{"title": "Margherita", "desc": "30 cm", "section": "Pizza"},
                 {"title": "Hawaii", "desc": "skinke, ananas, 30 cm", "section": "Pizza"},
                 {"title": "Familiepizza", "desc": "45 cm", "section": "Pizza"},
                 {"title": "Burger", "desc": "200 g, 12 cm bolle", "section": "Burgers"}]
        result = pizza.estimate("Pepperoni", "tomat, ost", "Pizza", store_items=items)
        self.assertEqual((result["cm"], result["source"]), (30, "store"))
        family = pizza.estimate("Familie pepperoni", "", "Pizza", store_items=items)
        self.assertEqual(family["cm"], 45)

    def test_a_family_pizza_does_not_take_the_stores_regular_size(self):
        items = [{"title": "Hawaii", "desc": "skinke, ananas", "section": "Pizza (alle 30 cm)"}]
        family = pizza.estimate("Familiepizza Hawaii", "skinke, ananas", "Familiepizza", store_items=items)
        self.assertEqual((family["cm"], family["source"]), (45, "typical"))
        asked = pizza.estimate("Hawaii", "Alm. 30 cm eller familie 45 cm", word="family")
        self.assertEqual(asked["cm"], 45)

    def test_pizza_is_told_apart_from_dishes_named_after_one(self):
        for dish in (("Toast Hawaii",), ("Pasta Napoli",), ("Spaghetti marinara",), ("Pepperoni sandwich",)):
            self.assertFalse(pizza.is_pizza(*dish), dish)
        for dish in (("Familiepizza med kebab", "", "Pizzaer"), ("Margherita",), ("Kebabpizza",),
                     ("Nr. 7", "tomat, ost", "Pizzas"), ("Børnepizza",)):
            self.assertTrue(pizza.is_pizza(*dish), dish)

    def test_stray_quotes_and_words_are_not_inches(self):
        self.assertEqual(pizza.sizes_in('Nr 12 "Vesuvio"'), [])
        self.assertEqual(pizza.sizes_in("Kommer 20 in a box"), [])
        self.assertEqual(pizza.sizes_in('12"Vesuvio'), [])
        self.assertEqual(pizza.sizes_in("a 14 inch pizza")[0]["cm"], 35.6)
        self.assertEqual(pizza.sizes_in('16" pizza')[0]["cm"], 40.6)

    def test_an_oddly_shaped_answer_falls_back(self):
        for odd in ({"pizza": [[1, 2]] * 6}, {"pizza": "round"}, {"pizza": {"rim": 5}, "references": "none"},
                    {"pizza": {"rim": [[1, 2]] * 6}, "references": [{"kind": "fork", "points": 7}]}):
            result = pizza.estimate("Pizza", image=png_header(800, 600), vision=lambda d, c, odd=odd: odd)
            self.assertEqual(result["source"], "typical", odd)

    def test_the_menu_beats_the_photo_unless_the_photo_is_asked_for(self):
        look = mock.Mock(return_value={})
        pizza.estimate("Pizza 30 cm", image=b"\x89PNG", vision=look)
        look.assert_not_called()

    def test_without_size_or_photo_the_style_is_the_answer(self):
        result = pizza.estimate("Margherita napoletana", "San Marzano, fior di latte")
        self.assertEqual((result["cm"], result["source"], result["confidence"]), (31.5, "typical", "low"))
        self.assertIn("Neapolitan", result["reason"])
        self.assertEqual(result["kcal"], round(math.pi * 15.75 ** 2 * 1.1))
        family = pizza.estimate("Familiepizza med kebab")
        self.assertEqual(family["cm"], 45)
        self.assertLessEqual(family["low"], 40)

    def test_a_photo_without_known_sizes_falls_back_and_says_why(self):
        image = png_header(800, 600)
        rim = [[500 + 300 * math.cos(a / 2), 500 + 400 * math.sin(a / 2)] for a in range(13)]
        result = pizza.estimate("Pizza", image=image, vision=lambda d, c: {"pizza": {"rim": rim}, "references": []})
        self.assertEqual(result["source"], "typical")
        self.assertIn("nothing in the photo has a known size", result["reason"])

    def test_a_failed_vision_call_falls_back_and_says_so(self):
        def broken(data, context):
            raise pizza.PizzaError("the vision model failed: timeout")
        result = pizza.estimate("Pizza", image=png_header(800, 600), vision=broken)
        self.assertEqual(result["source"], "typical")
        self.assertIn("timeout", result["reason"])

    def test_image_sizes_come_from_the_header(self):
        self.assertEqual(images.image_size(png_header(640, 480)), (640, 480))
        jpeg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xc0\x00\x11\x08\x01\xe0\x02\x80\x03"
        self.assertEqual(images.image_size(jpeg + b"\x00" * 20), (640, 480))
        webp = b"RIFF\x00\x00\x00\x00WEBPVP8X" + b"\x00" * 8 + (639).to_bytes(3, "little") + (479).to_bytes(3, "little")
        self.assertEqual(images.image_size(webp), (640, 480))
        self.assertIsNone(images.image_size(b"not a picture"))

    def test_the_model_answer_is_read_from_around_its_json(self):
        self.assertEqual(pizza._parse('Here: {"pizza": null}\n')["pizza"], None)
        with self.assertRaises(pizza.PizzaError):
            pizza._parse("no idea")


def png_header(width, height):
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", width, height) + b"\x08\x02\x00\x00\x00"


def store(uuid, name):
    return {"storeUuid": uuid, "title": {"text": name}, "meta": [], "rating": {"text": "4.5"},
            "actionUrl": f"/store/{uuid}?diningMode=DELIVERY", "tracking": {"storePayload": {"isOrderable": True}}}


def item(title, kr, desc="", image=None):
    return {"uuid": title, "title": title, "itemDescription": desc, "price": kr * 100, "isAvailable": True,
            "imageUrl": image}


SEARCH = {"feedItems": [{"store": store("roma", "Pizzeria Roma")}, {"store": store("bowl", "Bowl Street")}]}
MENUS = {
    "roma": {"title": "Pizzeria Roma", "isOpen": True, "catalogSectionsMap": {"m": [
        {"payload": {"standardItemsPayload": {"title": {"text": "Pizza (alle 30 cm)"}, "catalogItems": [
            item("Pepperoni", 95, "tomat, ost, pepperoni", "https://images.example.com/pepperoni.jpg"),
            item("Margherita", 85, "tomat, ost"),
        ]}}},
    ]}},
    "bowl": {"title": "Bowl Street", "isOpen": True, "catalogSectionsMap": {"m": [
        {"payload": {"standardItemsPayload": {"title": {"text": "Bowls"}, "catalogItems": [
            item("Salmon poke bowl", 139, "rice, salmon"),
        ]}}},
    ]}},
}


def fake_post(endpoint, body, lat, lon):
    if endpoint == "getSearchFeedV1":
        return SEARCH
    return MENUS[body["storeUuid"]]


class FetchTest(unittest.TestCase):
    def found(self, *addresses):
        return mock.patch.object(pizza.socket, "getaddrinfo", return_value=[(2, 1, 6, "", (each, 443)) for each in addresses])

    def test_a_picture_comes_from_the_internet_over_https(self):
        with self.found("93.184.215.14"):
            self.assertEqual(pizza.public("https://example.com/a.jpg"), "https://example.com/a.jpg")
            for url in ("http://example.com/a.jpg", "file:///a.jpg", "https:///a.jpg", "", "https://[::1/a.jpg", "https://example.com:99999999/a.jpg"):
                self.assertRaises(pizza.PizzaError, pizza.public, url)
        for addresses in (("127.0.0.1",), ("192.0.2.1",), ("100.64.0.1",), ("fe80::1%eth0",), ("224.0.0.1",), ("64:ff9b::7f00:1",), ("93.184.215.14", "10.0.0.1"), ()):
            with self.found(*addresses):
                self.assertRaises(pizza.PizzaError, pizza.public, "https://example.com/a.jpg")

    def test_the_address_it_is_sent_on_to_is_held_to_the_same(self):
        with self.found("93.184.215.14"):
            self.assertRaises(pizza.PizzaError, pizza.OnTheInternet().redirect_request, pizza.urllib.request.Request("https://example.com/a.jpg"), None, 302, "Found",
                              {}, "http://example.com/a.jpg")


class ToolTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db.init(str(Path(tmp.name) / "diablo.db"))
        for holder in food.CACHES:
            holder.clear()
            self.addCleanup(holder.clear)
        patches = [mock.patch.object(food, "post", side_effect=fake_post),
                   mock.patch.object(food, "where", return_value=(55.0, 12.0, "home"))]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def test_a_dish_is_found_by_store_and_name(self):
        answer = food.call("pizza_size", {"store": "roma", "item": "pepperoni"})
        self.assertIn("Pepperoni at Pizzeria Roma: about 30 cm across", answer)
        self.assertIn("the menu says 30 cm", answer)
        self.assertIn("707 cm²", answer)

    def test_the_menu_photo_is_measured_when_asked(self):
        with mock.patch.object(pizza, "fetch_image", return_value=png_header(800, 600)) as fetch, \
                mock.patch.object(pizza, "look", return_value={"pizza": None}) as look:
            answer = food.call("pizza_size", {"store": "Pizzeria Roma", "item": "Pepperoni", "photo": "always"})
        fetch.assert_called_once_with("https://images.example.com/pepperoni.jpg")
        look.assert_called_once()
        self.assertIn("about 30 cm", answer)

    def test_an_image_url_alone_is_measured(self):
        with mock.patch.object(pizza, "fetch_image", return_value=png_header(800, 600)), \
                mock.patch.object(pizza, "look", return_value={"pizza": None}):
            answer = food.call("pizza_size", {"image_url": "https://images.example.com/x.jpg"})
        self.assertIn("since the photo shows no clear pizza rim", answer)

    def test_a_dish_is_found_however_he_names_it(self):
        for said in ("Pepperoni pizza", "pizza pepperoni", "the pepperoni", "familie pepperoni"):
            answer = food.call("pizza_size", {"store": "roma", "item": said})
            self.assertIn("Pepperoni at Pizzeria Roma", answer, said)

    def test_a_lookup_that_gets_through_resets_the_backoff(self):
        food._blocked.update(strikes=2, since=time.time() - 400, until=time.time() - 100)
        food.call("pizza_size", {"store": "roma", "item": "pepperoni"})
        self.assertEqual(food._blocked, {})

    def test_an_unknown_dish_says_so(self):
        answer = food.call("pizza_size", {"store": "roma", "item": "calzone tartufo"})
        self.assertIn("Pizzeria Roma", answer)
        self.assertIn("Pepperoni", answer)

    def test_nothing_to_go_on_asks_for_it(self):
        self.assertIn("needs", food.call("pizza_size", {}))

    def test_delivery_options_show_the_size_of_pizzas(self):
        with mock.patch.object(food, "budget", return_value=("Calories: about 900 kcal left.", 900)), \
                mock.patch.object(food, "uber_one", return_value=False):
            answer = food.options("pizza", stores=2)
        line = next(l for l in answer.splitlines() if "Pepperoni at" in l)
        self.assertIn("pizza about 30 cm, 707 cm²", line)
        bowl = next(l for l in answer.splitlines() if "poke bowl" in l)
        self.assertNotIn("cm²", bowl)

    def test_the_tool_is_a_house_tool_safe_while_locked(self):
        self.assertEqual(tools.part_of("pizza_size"), "food")
        self.assertTrue(lockguard.allowed("pizza_size"))


if __name__ == "__main__":
    unittest.main()
