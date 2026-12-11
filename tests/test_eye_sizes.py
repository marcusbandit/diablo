"""Every eye the orb shows is one width, left and right (design/brand/faces/sheet.py even)."""
import importlib.util
from pathlib import Path

import pytest

pytest.importorskip("PIL")
pytest.importorskip("numpy")

ROOT = Path(__file__).resolve().parents[1]
FACES = ROOT / "assets/faces"
spec = importlib.util.spec_from_file_location("sheet", ROOT / "design/brand/faces/sheet.py")
sheet = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sheet)

LOOKS = sorted(d.name for d in (FACES / "eyes").iterdir() if d.is_dir()) + sheet.EVEN_MOODS


@pytest.mark.parametrize("look", LOOKS)
def test_every_eye_is_one_width(look):
    for side, (kind, width) in sheet.eye_widths(FACES, look).items():
        want = sheet.DOT_WIDTH if kind == "dot" else sheet.EYE_WIDTH
        assert abs(width / want - 1) <= sheet.EVEN_SLACK, f"{look} {side}: {width:.1f} px, want {want}"


def test_every_look_has_a_kind():
    assert set(sheet.DOTS) <= set(LOOKS)
