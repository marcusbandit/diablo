"""The people index with made-up pictures: each face is a coloured square, and its colour is who it is.

The detector and the face model are fakes that read the squares, so these run without onnxruntime or a
model, and no real face or name is anywhere near them.
"""

import base64
import io
import json
import os
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from people import __main__ as cli
from people import faces as facelib
from people import index as indexlib
from people import sources

TILE = 120
GAP = 40
RED, BLUE, GREEN, GOLD = (200, 40, 40), (40, 60, 200), (40, 180, 70), (220, 180, 30)


def picture(colours, extra=0):
    """A picture with one square face per colour in a row, on dark noise so it is as big as a real photo file."""
    width = GAP + len(colours) * (TILE + GAP) + extra
    noise = np.random.default_rng(len(colours) + extra).integers(0, 48, (TILE + 2 * GAP, max(width, 200), 3), dtype=np.uint8)
    image = Image.fromarray(noise)
    for i, colour in enumerate(colours):
        x = GAP + i * (TILE + GAP)
        image.paste(Image.new("RGB", (TILE, TILE), colour), (x, GAP))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=95)
    return out.getvalue()


PALETTE = (RED, BLUE, GREEN, GOLD)


def identity(colour):
    nearest = int(np.argmin([np.abs(np.array(known) - colour).sum() for known in PALETTE]))
    return facelib.unit(np.random.default_rng(nearest).normal(size=512))


class FakeModels:
    def __init__(self):
        self.detected = 0

    def ready(self):
        return True

    def detect(self, image):
        self.detected += 1
        pixels = np.asarray(image)
        found = []
        x = GAP
        while x + TILE <= image.width:
            middle = pixels[GAP + TILE // 2, x + TILE // 2]
            if int(middle.max()) > 150:
                points = facelib.TEMPLATE * (TILE / facelib.ALIGNED) + np.array([x, GAP], dtype=np.float32)
                found.append(facelib.Face((float(x), float(GAP), float(x + TILE), float(GAP + TILE)), 0.9, points))
            x += TILE + GAP
        return found

    def embed(self, face_image):
        colour = np.asarray(face_image).reshape(-1, 3).mean(0)
        return identity(colour)


@pytest.fixture
def index(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.delenv("DIABLO_PEOPLE_HUB_URL", raising=False)
    monkeypatch.delenv("DIABLO_PEOPLE_HUB_TOKEN", raising=False)
    built = indexlib.Index(tmp_path / "people", models=FakeModels())
    yield built
    built.close()


@pytest.fixture
def roots(tmp_path):
    folder = tmp_path / "Pictures"
    (folder / "trip").mkdir(parents=True)
    config = tmp_path / "config" / "diablo"
    config.mkdir(parents=True)
    (config / "people.toml").write_text(f'roots = ["{folder}"]\nchat = false\n')
    return folder


def write(folder, name, colours, extra=0):
    path = folder / name
    path.write_bytes(picture(colours, extra))
    return path


def test_decode_finds_a_face_where_the_detector_put_it():
    outputs = []
    for stride in facelib.STRIDES:
        n = (facelib.DETECT_SIZE // stride) ** 2 * facelib.ANCHORS
        outputs.append([np.zeros((n, 1), np.float32), np.zeros((n, 4), np.float32), np.zeros((n, 10), np.float32)])
    score, box, kps = outputs[1]
    anchor = facelib.centers(16)
    hit = 2 * (10 * 40 + 12)
    score[hit, 0] = 0.95
    box[hit] = [2, 3, 2, 3]
    kps[hit] = [-1, -1, 1, -1, 0, 0, -1, 1, 1, 1]
    shuffled = [outputs[2][1], outputs[0][0], outputs[1][2], outputs[0][2], outputs[2][0], outputs[1][0],
                outputs[0][1], outputs[2][2], outputs[1][1]]
    found = facelib.decode([o[None] for o in shuffled], scale=0.5)
    assert len(found) == 1
    cx, cy = anchor[hit]
    assert found[0].box == pytest.approx(((cx - 32) / 0.5, (cy - 48) / 0.5, (cx + 32) / 0.5, (cy + 48) / 0.5))
    assert found[0].points[0] == pytest.approx([(cx - 16) / 0.5, (cy - 16) / 0.5])
    assert found[0].score == pytest.approx(0.95)


def test_overlapping_boxes_keep_the_surer_one():
    boxes = np.array([[0, 0, 100, 100], [5, 5, 100, 100], [200, 200, 260, 260]], dtype=np.float32)
    assert facelib.nms(boxes, np.array([0.7, 0.9, 0.8])) == [1, 2]


def test_alignment_undoes_a_turn_and_a_shift():
    angle, scale, shift = 0.3, 1.7, np.array([40.0, -12.0])
    turn = np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
    points = (scale * (turn @ facelib.TEMPLATE.T)).T + shift
    matrix = facelib.similarity(points, facelib.TEMPLATE)
    carried = (matrix[:, :2] @ points.T).T + matrix[:, 2]
    assert carried == pytest.approx(facelib.TEMPLATE, abs=1e-3)


def test_letterbox_keeps_the_aspect_and_says_how():
    blob, scale = facelib.letterbox(Image.new("RGB", (1280, 320), (255, 255, 255)))
    assert blob.shape == (1, 3, 640, 640)
    assert scale == pytest.approx(0.5)
    assert blob[0, 0, 0, 0] == pytest.approx(127.5 / 128)
    assert blob[0, 0, 639, 0] == pytest.approx(-127.5 / 128)


def test_a_scan_groups_the_same_face_across_pictures(index, roots):
    write(roots, "a.jpg", [RED], extra=200)
    write(roots, "b.jpg", [RED, BLUE])
    write(roots / "trip", "c.jpg", [BLUE, GREEN])
    write(roots, "d.jpg", [RED])
    counts = sources.scan(index, ("pictures",), log=lambda line: None)
    assert counts["new"] == 4 and counts["faces"] == 6
    clusters = {row["cluster"]: row["n"] for row in index.db.execute("SELECT cluster, COUNT(*) AS n FROM faces GROUP BY cluster")}
    assert sorted(clusters.values()) == [1, 2, 3]
    assert index.status()["unnamed"] == 2


def test_a_second_scan_reads_nothing_unchanged(index, roots):
    write(roots, "a.jpg", [RED])
    sources.scan(index, ("pictures",), log=lambda line: None)
    before = index.models.detected
    again = sources.scan(index, ("pictures",), log=lambda line: None)
    assert again["new"] == 0 and index.models.detected == before


def test_a_copy_of_a_known_picture_is_not_indexed_twice(index, roots):
    path = write(roots, "a.jpg", [RED])
    (roots / "trip" / "copy.jpg").write_bytes(path.read_bytes())
    sources.scan(index, ("pictures",), log=lambda line: None)
    assert index.status()["faces"] == 1


def test_linked_folders_and_tiny_files_are_left_alone(index, roots, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    write(elsewhere, "x.jpg", [RED])
    (roots / "link").symlink_to(elsewhere)
    (roots / "icon.png").write_bytes(b"\x89PNG" + b"0" * 100)
    assert sources.scan(index, ("pictures",), log=lambda line: None)["new"] == 0


def test_excluded_paths_are_skipped(index, roots, tmp_path):
    write(roots / "trip", "c.jpg", [GREEN])
    write(roots, "a.jpg", [RED])
    (tmp_path / "config" / "diablo" / "people.toml").write_text(f'roots = ["{roots}"]\nexclude = ["*/trip/*"]\nchat = false\n')
    sources.scan(index, ("pictures",), log=lambda line: None)
    assert index.status()["photos"] == 1


def test_a_limit_stops_the_scan_and_the_next_goes_on(index, roots):
    for i in range(3):
        write(roots, f"{i}.jpg", [RED])
    assert sources.scan(index, ("pictures",), limit=2, log=lambda line: None)["new"] == 2
    assert sources.scan(index, ("pictures",), log=lambda line: None)["new"] == 1


def scanned(index, roots):
    write(roots, "solo.jpg", [RED], extra=300)
    write(roots, "pair.jpg", [RED, BLUE])
    write(roots, "blue.jpg", [BLUE])
    sources.scan(index, ("pictures",), log=lambda line: None)
    return {color: index.db.execute("SELECT cluster FROM faces JOIN photos ON photos.id = faces.photo WHERE photos.path LIKE ? ORDER BY x1",
                                    (f"%{name}",)).fetchall()[0]["cluster"] for color, name in (("red", "solo.jpg"), ("blue", "blue.jpg"))}


def test_naming_a_group_and_finding_it_by_another_name(index, roots):
    groups = scanned(index, roots)
    person = index.name(groups["red"], "Alex Example", aliases=["Lex"])
    assert person["name"] == "Alex Example" and person["aliases"] == ["Lex"] and person["photos"] == 2
    assert index.person("alex  EXAMPLE") == groups["red"]
    assert index.person("lex") == groups["red"]


def test_a_taken_name_joins_the_two_groups(index, roots):
    groups = scanned(index, roots)
    index.name(groups["red"], "Alex Example")
    joined = index.name(groups["blue"], "alex example")
    assert joined["id"] == groups["red"] and joined["faces"] == 4


def test_an_unknown_name_gives_the_close_ones(index, roots):
    groups = scanned(index, roots)
    index.name(groups["red"], "Robin Sample")
    with pytest.raises(indexlib.Unknown) as raised:
        index.person("Robyn")
    assert raised.value.close == ["Robin Sample"]


def test_another_persons_name_cannot_be_an_alias(index, roots):
    groups = scanned(index, roots)
    index.name(groups["red"], "Alex Example")
    index.name(groups["blue"], "Sam Sample")
    with pytest.raises(ValueError):
        index.add_aliases(groups["blue"], ["Alex Example"])


def test_a_rename_keeps_the_old_name(index, roots):
    groups = scanned(index, roots)
    index.name(groups["red"], "Alex")
    renamed = index.rename("Alex", "Alexandra Example")
    assert renamed["name"] == "Alexandra Example" and renamed["aliases"] == ["Alex"]


def test_show_gives_the_lone_picture_first_and_each_picture_once(index, roots):
    groups = scanned(index, roots)
    index.name(groups["red"], "Alex Example")
    shown = index.show("Alex Example", count=4, side=300)
    assert [Path(index.photo_of(p["id"])["path"]).name for p in shown["photos"]] == ["solo.jpg", "pair.jpg"]
    first = Image.open(io.BytesIO(shown["photos"][0]["jpeg"]))
    assert max(first.size) <= 300


def test_a_photo_he_sends_names_its_unnamed_group(index, roots):
    groups = scanned(index, roots)
    out = index.photo_is(picture([BLUE], extra=1), "Sam Sample", "chat", "chat:" + "a" * 24)
    assert out["person"]["id"] == groups["blue"] and out["person"]["photos"] == 3
    kept = index.photo_of("a" * 24)
    assert Path(kept["path"]).is_file() and kept["source"] == "chat"


def test_a_photo_with_several_faces_asks_which_then_takes_the_one_named(index, roots):
    scanned(index, roots)
    asked = index.photo_is(picture([GREEN, GOLD]), "Sam Sample", "chat", "chat:" + "b" * 24)
    assert asked["ask"] and asked["faces"] == 2
    assert index.montage(index.faces_of_photo(asked["photo"]))[:2] == b"\xff\xd8"
    picked = index.photo_is(picture([GREEN, GOLD]), "Sam Sample", "chat", "chat:" + "b" * 24, face=2)
    gold = index.db.execute("SELECT cluster FROM faces WHERE photo = ? ORDER BY x1", (asked["photo"],)).fetchall()[1]["cluster"]
    assert picked["person"]["id"] == gold


def test_a_known_person_in_a_group_photo_is_found_without_asking(index, roots):
    groups = scanned(index, roots)
    index.name(groups["red"], "Alex Example")
    out = index.photo_is(picture([GOLD, RED]), "Alex Example", "chat", "chat:" + "c" * 24)
    assert out["person"]["id"] == groups["red"]


def test_forgetting_a_person_drops_their_faces_and_name(index, roots):
    groups = scanned(index, roots)
    index.name(groups["red"], "Alex Example", aliases=["Lex"])
    gone = index.forget_person("Lex")
    assert gone["faces"] == 2
    with pytest.raises(indexlib.Unknown):
        index.person("Alex Example")
    assert index.db.execute("SELECT COUNT(*) FROM faces WHERE cluster = ?", (groups["red"],)).fetchone()[0] == 0
    assert sources.scan(index, ("pictures",), log=lambda line: None)["faces"] == 0


def test_a_forgotten_photo_never_comes_back(index, roots):
    groups = scanned(index, roots)
    index.name(groups["red"], "Alex Example")
    solo = index.show("Alex Example")["photos"][0]["id"]
    index.forget_photo(solo)
    assert solo not in [p["id"] for p in index.show("Alex Example")["photos"]]
    (roots / "solo.jpg").touch()
    sources.scan(index, ("pictures",), log=lambda line: None)
    assert solo not in [p["id"] for p in index.show("Alex Example")["photos"]]


def test_unnamed_groups_come_biggest_first_with_a_sheet(index, roots):
    scanned(index, roots)
    groups = index.unnamed(count=5)
    assert [g["photos"] for g in groups] == [2, 2]
    assert all(g["sheet"][:2] == b"\xff\xd8" for g in groups)
    assert index.unnamed(count=5, least=3) == []


def test_chat_pictures_come_from_the_hub(index, tmp_path, monkeypatch):
    (tmp_path / "config" / "diablo").mkdir(parents=True)
    (tmp_path / "config" / "diablo" / "people.toml").write_text(f'roots = ["{tmp_path / "none"}"]\n')
    monkeypatch.setenv("DIABLO_PEOPLE_HUB_URL", "https://hub.example.com")
    monkeypatch.setenv("DIABLO_PEOPLE_HUB_TOKEN", "test-token")
    asked = []

    def fetch(url, token):
        asked.append(url)
        assert token == "test-token"
        if "/v1/people/chat-images" in url:
            return json.dumps({"images": [{"id": "d" * 24, "created": 100.0, "size": 10, "media_type": "image/jpeg"}]}).encode()
        return picture([RED])

    counts = sources.scan(index, ("chat",), fetch=fetch, log=lambda line: None)
    assert counts["chat"] == "read" and counts["faces"] == 1
    assert index.meta("chat_since") == "100.0"
    assert sources.scan(index, ("chat",), fetch=fetch, log=lambda line: None)["new"] == 0
    assert "since=100.0" in asked[-1]


def test_the_command_answers_in_json(index, roots, capsys):
    groups = scanned(index, roots)
    args = cli.parser().parse_args(["name", str(groups["red"]), "Alex Example", "--alias", "Lex"])
    assert cli.run(args, index)["person"]["aliases"] == ["Lex"]
    shown = cli.run(cli.parser().parse_args(["show", "lex", "--count", "1"]), index)
    assert base64.b64decode(shown["photos"][0]["jpeg"])[:2] == b"\xff\xd8"
    listed = cli.run(cli.parser().parse_args(["people"]), index)
    assert [p["name"] for p in listed["people"]] == ["Alex Example"] and listed["groups"] == [groups["blue"]]


def test_the_command_says_what_went_wrong(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DIABLO_PEOPLE_DIR", str(tmp_path / "people"))
    assert cli.main(["show", "Nobody Example"]) == 1
    out = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert out["unknown"] == "Nobody Example" and out["close"] == []
    assert cli.main(["scan"]) == 1
    assert "not installed" in json.loads(capsys.readouterr().out.strip().splitlines()[-1])["error"]


def test_a_picture_that_breaks_the_index_does_not_stop_the_scan(index, roots, monkeypatch):
    write(roots, "a.jpg", [RED])
    write(roots, "b.jpg", [BLUE])
    real = index.add

    def add(data, source, ref, **kwargs):
        if ref.endswith("a.jpg"):
            raise RuntimeError("the model fell over")
        return real(data, source, ref, **kwargs)

    monkeypatch.setattr(index, "add", add)
    counts = sources.scan(index, ("pictures",), log=lambda line: None)
    assert counts["failed"] == 1 and counts["new"] == 1
    assert sources.scan(index, ("pictures",), log=lambda line: None)["failed"] == 0


def test_a_named_group_is_never_named_over(index, roots):
    groups = scanned(index, roots)
    index.name(groups["red"], "Alex Example")
    index.name(groups["blue"], "Sam Sample")
    with pytest.raises(ValueError):
        index.name(groups["red"], "Sam Sample")
    assert index.person("Alex Example") == groups["red"]


def test_a_group_forgotten_by_another_process_takes_no_new_faces(index, roots, tmp_path):
    groups = scanned(index, roots)
    index.name(groups["red"], "Alex Example")
    index.centroids()
    other = indexlib.Index(tmp_path / "people", models=FakeModels())
    other.forget_person("Alex Example")
    other.close()
    write(roots, "later.jpg", [RED], extra=7)
    sources.scan(index, ("pictures",), log=lambda line: None)
    orphans = index.db.execute("SELECT COUNT(*) FROM faces WHERE cluster NOT IN (SELECT id FROM clusters)").fetchone()[0]
    assert orphans == 0 and index.status()["faces"] == 3


def test_close_groups_are_joined_in_one_go(index):
    for colour in (RED, RED, BLUE, BLUE):
        cluster = index.new_cluster()
        index.db.execute("INSERT INTO faces (photo, score, px, vector, cluster) VALUES ('p', 0.9, 100, ?, ?)",
                         (identity(colour).astype(np.float32).tobytes(), cluster))
    index.db.commit()
    index.changed()
    assert index.merge_close(block=1) == 2
    assert len(index.centroids()) == 2


def test_a_sent_picture_keeps_the_time_it_was_sent(index, roots):
    scanned(index, roots)
    out = index.photo_is(picture([GOLD]), "Sam Sample", "chat", "chat:" + "e" * 24, taken=1_700_000_000.0)
    assert index.photo_of(out["photo"])["taken"] == 1_700_000_000.0
