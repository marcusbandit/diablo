import json

from voice import faceuse


USAGE = {"since": 100, "updated": 200, "personas": {
    "diablo": {"eyes": {"neutral": {"ms": 15000, "shows": 9}, "wide": {"ms": 5000, "shows": 3}},
               "faces": {"asleep": {"ms": 60000, "shows": 1}}},
    "milim": {"mouths": {"open": {"ms": 800, "shows": 5}}}}}


def test_rows_list_every_drawing_longest_on_screen_first_with_never_shown_ones_last():
    rows = faceuse.rows(USAGE, "diablo", "eyes", ["wide", "neutral", "bored"])
    assert [r[0] for r in rows] == ["neutral", "wide", "bored"]
    assert rows[0][1:] == (15.0, 9, 0.75)
    assert rows[2][1:] == (0, 0, 0)


def test_the_report_splits_the_personas_and_names_drawings_never_shown():
    out = faceuse.text(USAGE)
    diablo, milim = out.split("\nDiablo\n")[1].split("\nMilim\n")
    assert "neutral" in diablo and "75.0%" in diablo
    assert "angry            never" in diablo
    assert "open           100.0%" in milim


def test_whole_moods_are_only_the_ones_the_orb_shows_whole():
    assert faceuse.drawings()["faces"] == ["asleep", "resting", "wink"]
    assert "neutral" in faceuse.drawings()["eyes"] and "rest" in faceuse.drawings()["mouths"]


def test_a_missing_or_broken_file_reads_as_nothing_counted(tmp_path):
    assert faceuse.load(tmp_path / "none.json")["personas"] == {}
    bad = tmp_path / "bad.json"
    for broken in ("{", "null", "[]", '{"personas": 3}'):
        bad.write_text(broken)
        assert faceuse.load(bad)["personas"] == {}


def test_json_lists_both_personas(monkeypatch, capsys, tmp_path):
    path = tmp_path / "face-usage.json"
    path.write_text(json.dumps(USAGE))
    monkeypatch.setattr(faceuse, "USAGE_FILE", path)
    assert faceuse.cli(["--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert set(out["personas"]) == {"diablo", "milim"}
    assert out["personas"]["diablo"]["faces"][0] == {"name": "asleep", "seconds": 60.0, "shows": 1, "share": 1.0}


def test_every_drawn_face_is_listed_under_the_one_who_wears_it():
    usage = {**USAGE, "personas": {**USAGE["personas"], "milim": {"drawnSince": 150, "drawn": {"pout-1": {"ms": 2000, "shows": 1}}}}}
    diablo, milim = faceuse.text(usage).split("\nDiablo\n")[1].split("\nMilim\n")
    drawn = milim.split("  drawn faces, since ")[1].splitlines()[1:]
    assert len(drawn) == 35 and drawn[0].split()[:2] == ["pout-1", "100.0%"]
    assert sum(line.endswith("never") for line in drawn) == 34
    his = diablo.split("  drawn faces\n")[1].splitlines()
    assert len([line for line in his if line.endswith("never")]) == 12 and "pout" not in diablo


def test_an_older_tally_has_milims_date_only():
    assert (faceuse.drawn_since({"drawnSince": 150, "personas": {}}, "milim"), faceuse.drawn_since({"drawnSince": 150}, "diablo")) == (150, None)
