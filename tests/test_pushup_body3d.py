import ast
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pushup"))

import catalog

BUILD = ROOT / "pushup" / "anatomy" / "build_body.py"


def table(name):
    for node in ast.parse(BUILD.read_text()).body:
        if isinstance(node, ast.Assign) and node.targets[0].id == name:
            return ast.literal_eval(node.value)
    raise KeyError(name)


class BodySpots(unittest.TestCase):
    """The 3D body logs the same spot names the hub and the flat map already use."""

    def test_every_muscle_spot_is_a_catalog_spot(self):
        spots = table("MUSCLE_SPOTS")
        for spot in spots:
            self.assertIn(spot, catalog.SUB_MUSCLES)
            self.assertEqual(catalog.spot_info(spot)["kind"], "muscle")
        self.assertEqual(set(spots), set(catalog.SUB_MUSCLES))

    def test_every_tendon_spot_is_a_catalog_tendon(self):
        spots = table("TENDON_SPOTS")
        self.assertEqual(set(spots), set(catalog.TENDONS))

    def test_no_anatomical_muscle_feeds_two_spots(self):
        seen = {}
        for spot, names in table("MUSCLE_SPOTS").items():
            for n in names:
                self.assertNotIn(n, seen, f"{n} in {spot} and {seen.get(n)}")
                seen[n] = spot

    def test_page_and_model_ship_together(self):
        web = ROOT / "pushup" / "anatomy" / "web"
        self.assertTrue((web / "body.html").exists())
        self.assertTrue((web / "body.glb").exists())
        html = (web / "body.html").read_text()
        for ref in ("vendor/three.module.min.js", "vendor/GLTFLoader.js", "vendor/DRACOLoader.js",
                    "vendor/OrbitControls.js", "vendor/draco/"):
            self.assertIn(ref, html)
            self.assertTrue((web / ref).exists(), ref)


if __name__ == "__main__":
    unittest.main()
