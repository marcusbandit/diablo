"""The hub's people tools with the photo box faked: what goes over ssh, what lands in the file store,
and the turn that claims the pictures it showed. Made-up names and made-up pictures only."""

import base64
import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import db, desktop, devices, files, modules, packs, server, streamer, toolcall, tools, visuals
from hub.modules import people

TOKEN = "test-token"


def jpeg(colour=(120, 30, 160)):
    out = io.BytesIO()
    Image.new("RGB", (64, 48), colour).save(out, "JPEG")
    return out.getvalue()


@pytest.fixture
def box(tmp_path, monkeypatch):
    """The photo box as a list of the commands it got and the answers it gives."""
    monkeypatch.setenv("DIABLO_HUB_FILES", str(tmp_path / "files"))
    monkeypatch.setattr(people, "SHOWN", tmp_path / "people-shown.json")
    monkeypatch.setattr(people, "host", lambda: "photobox")
    monkeypatch.delenv("DIABLO_TURN", raising=False)
    monkeypatch.setenv("DIABLO_CONVERSATION", "main")
    state = {"asked": [], "answers": []}

    def run(argv, timeout, host=None, run=None, **kwargs):
        state["asked"].append(list(argv))
        answer = state["answers"].pop(0)
        if isinstance(answer, Exception):
            raise answer
        return subprocess.CompletedProcess(argv, 0, "progress\n" + json.dumps(answer) + "\n", "")

    monkeypatch.setattr(desktop, "desktop_run", run)
    return state


def test_the_tools_belong_to_the_people_module_and_pack():
    names = {tool["name"] for tool in people.TOOLS}
    assert names == {"people_show", "people_list", "people_unnamed", "people_name", "people_forget"}
    assert all(tools.part_of(name) == "people" for name in names)
    assert "people" in packs.INDEX and "people" in packs.WHEN
    assert set(packs.house_tools("people")) == {f"mcp__diablo__{name}" for name in names}


def test_photos_of_people_stay_off_stream():
    assert {"people_show", "people_unnamed", "people_list", "people_name"} <= tools.private()


def test_showing_a_person_keeps_the_photos_for_the_turn(box):
    box["answers"].append({"person": {"id": 3, "name": "Alex Example", "aliases": [], "faces": 9, "photos": 7},
                           "photos": [{"id": "p1", "source": "pictures", "taken": 0, "jpeg": base64.b64encode(jpeg()).decode()},
                                      {"id": "p2", "source": "chat", "taken": 0, "jpeg": base64.b64encode(jpeg((9, 9, 9))).decode()}]})
    started = time.time()
    said = toolcall.run("people_show", {"name": "alex", "count": 40})
    assert box["asked"][0] == ["deploy/diablo-people", "show", "alex", "--count", "6"]
    assert "2 photos of Alex Example" in said and "p1, p2" in said
    shown = people.claim("main", started)
    assert [v["caption"] for v in shown] == ["Alex Example", "Alex Example"]
    assert files.get(shown[0]["file"])["media_type"] == "image/jpeg"
    assert Path(files.get(shown[1]["file"])["path"]).read_bytes() == jpeg((9, 9, 9))
    assert people.claim("main", started) == []
    drawn = visuals.of_reply("Here.", shown)
    assert [v["kind"] for v in drawn] == ["image", "image"] and drawn[0]["file"] == shown[0]["file"]


def test_a_turn_claims_only_its_own_pictures(box):
    people.keep_shown([{"kind": "image", "file": "a"}], conv="main", now=100.0)
    people.keep_shown([{"kind": "image", "file": "b"}], conv="web-1", now=100.0)
    people.keep_shown([{"kind": "image", "file": "c"}], conv="main", turn="side-1", now=100.0)
    assert people.claim("main", since=200.0, now=201.0) == []
    assert people.claim("main", since=99.0, turn="side-1", now=101.0) == [{"kind": "image", "file": "a"}, {"kind": "image", "file": "c"}]
    assert people.claim("web-1", since=99.0, now=101.0) == [{"kind": "image", "file": "b"}]


def test_old_pictures_are_dropped_unclaimed(box):
    people.keep_shown([{"kind": "image", "file": "a"}], conv="main", now=100.0)
    assert people.claim("main", since=0.0, now=100.0 + people.KEEP_S + 1) == []


def test_an_unknown_name_says_who_comes_close(box):
    box["answers"].append({"error": "nobody called Robyn", "unknown": "Robyn", "close": ["Robin Sample"]})
    said = toolcall.run("people_show", {"name": "Robyn"})
    assert said == "Nobody called Robyn in his photos. Close names: Robin Sample."


def test_unnamed_groups_are_shown_as_sheets(box):
    box["answers"].append({"groups": [{"id": 12, "faces": 9, "photos": 8, "sheet": base64.b64encode(jpeg()).decode()}], "unnamed": 4})
    started = time.time()
    said = toolcall.run("people_unnamed", {})
    assert box["asked"][0] == ["deploy/diablo-people", "unnamed", "--count", "1"]
    assert "group 12: in 8 photos" in said
    assert people.claim("main", started)[0]["caption"] == "Group 12, in 8 photos"


def test_naming_a_group_with_other_names(box):
    box["answers"].append({"person": {"id": 12, "name": "Tobias Example", "aliases": ["Toby"], "faces": 9, "photos": 8}})
    said = toolcall.run("people_name", {"name": "Tobias Example", "group": 12, "aliases": ["Toby"]})
    assert box["asked"][0] == ["deploy/diablo-people", "name", "12", "Tobias Example", "--alias", "Toby"]
    assert said == "Named. Tobias Example (also Toby): 8 photos"


def test_this_photo_is_someone_sends_the_picture_he_attached(box, monkeypatch):
    record = files.save(jpeg(), "sent.jpg", "image/jpeg")
    sent = []
    real = people.ask

    def ask(argv, stdin=None, **kwargs):
        sent.append(stdin)
        return real(argv, stdin=stdin, **kwargs)

    monkeypatch.setattr(people, "ask", ask)
    box["answers"].append({"photo": "p9", "faces": 3, "ask": True, "sheet": base64.b64encode(jpeg()).decode()})
    started = time.time()
    said = toolcall.run("people_name", {"name": "Sam Sample", "file": record["id"]})
    assert box["asked"][0][:5] == ["deploy/diablo-people", "photo-is", "Sam Sample", "--base64", "--ref"]
    assert box["asked"][0][5] == f"chat:{record['id']}"
    assert box["asked"][0][6:8] == ["--taken", f"{record['created']:.0f}"]
    assert base64.b64decode(sent[0]) == jpeg()
    assert "3 faces" in said and "face" in said
    assert people.claim("main", started)[0]["caption"] == "Which one is Sam Sample?"
    box["answers"].append({"photo": "p9", "faces": 3, "person": {"id": 2, "name": "Sam Sample", "aliases": [], "faces": 1, "photos": 1}})
    assert toolcall.run("people_name", {"name": "Sam Sample", "file": record["id"], "face": 2}).startswith("Named.")
    assert box["asked"][1][-2:] == ["--face", "2"]


def test_a_file_that_is_not_a_picture_is_refused(box):
    record = files.save(b"notes", "notes.txt", "text/plain")
    assert toolcall.run("people_name", {"name": "Sam Sample", "file": record["id"]}) == "notes.txt is not a picture"
    assert box["asked"] == []


def test_forgetting_a_person_or_a_photo(box):
    box["answers"].append({"forgot": {"id": 3, "name": "Alex Example", "aliases": [], "faces": 9, "photos": 7}})
    assert "Alex Example" in toolcall.run("people_forget", {"name": "Alex Example"})
    box["answers"].append({"forgot": "p1"})
    assert "untouched" in toolcall.run("people_forget", {"photo": "chat:" + "f" * 24})
    assert box["asked"] == [["deploy/diablo-people", "forget-person", "Alex Example"],
                            ["deploy/diablo-people", "forget-photo", "f" * 24]]


def test_an_unreachable_photo_box_is_said_plainly(box):
    box["answers"].append(desktop.Unreachable("could not reach photobox: timed out"))
    said = toolcall.run("people_list", {})
    assert said.startswith("The people index is out of reach") and "photobox" in said


def test_the_answer_goes_through_the_real_ssh_runner(monkeypatch):
    monkeypatch.setattr(people, "host", lambda: "photobox")
    seen = {}

    def fake(full, **kwargs):
        seen.update(full=full, **kwargs)
        return subprocess.CompletedProcess(full, 0, json.dumps({"people": [], "unnamed": 0}) + "\n", "")

    monkeypatch.setattr(subprocess, "run", fake)
    assert people.ask(["people"], stdin="aGk=") == {"people": [], "unnamed": 0}
    assert seen["full"][0] == "ssh" and seen["full"][-1].endswith("deploy/diablo-people people")
    assert seen["input"] == "aGk="


def test_only_pictures_he_sent_are_listed_for_machines_only(tmp_path, monkeypatch):
    db.init(str(tmp_path / "diablo.db"))
    monkeypatch.setenv("DIABLO_HUB_FILES", str(tmp_path / "files"))
    for target in (server, devices):
        monkeypatch.setattr(target, "get_config", lambda: {"hub_token": TOKEN})
    old = files.save(jpeg(), "old.jpg", "image/jpeg")
    notes = files.save(b"words", "notes.txt", "text/plain")
    new = files.save(jpeg(), "new.jpg", "image/jpeg")
    files.save(jpeg(), "screenshot.jpg", "image/jpeg")
    db.add_message("desktop", "user", "look", {"attachments": [files.public(old), files.public(notes)]})
    db.add_message("desktop", "assistant", "seen", {"attachments": [files.public(new)]})
    db.add_message("telegram", "user", "and this", {"photo": True, "attachments": [files.public(new), files.public(old)]})
    client = TestClient(server.app)
    listed = client.get("/v1/people/chat-images", headers={"X-Diablo-Token": TOKEN}).json()["images"]
    assert [i["id"] for i in listed] == [old["id"], new["id"]]
    later = client.get("/v1/people/chat-images", params={"since": listed[0]["created"]}, headers={"X-Diablo-Token": TOKEN}).json()
    assert [i["id"] for i in later["images"]] == [new["id"], old["id"]]
    monkeypatch.setattr(devices, "authorized", lambda token: {"master": False, "device": {"name": "phone"}})
    assert client.get("/v1/people/chat-images", headers={"X-Diablo-Token": "paired"}).status_code == 403


def test_people_pictures_stay_off_the_desk_while_streaming(box, monkeypatch):
    box["answers"].append({"person": {"id": 3, "name": "Alex Example", "aliases": [], "faces": 1, "photos": 1},
                           "photos": [{"id": "p1", "source": "pictures", "taken": 0, "jpeg": base64.b64encode(jpeg()).decode()}]})
    started = time.time()
    toolcall.run("people_show", {"name": "Alex Example"})
    shown = people.claim("main", started)
    reply = {"reply": "Here.", "objects": shown, "visuals": visuals.of_reply("Here.", shown)}
    monkeypatch.setattr(streamer, "on", lambda: True)
    scrubbed = streamer.scrub_reply(reply)
    assert scrubbed["objects"] == [] and scrubbed["visuals"] == []
    monkeypatch.setattr(streamer, "on", lambda: False)
    assert streamer.scrub_reply(reply)["visuals"][0]["file"] == shown[0]["file"]


def test_telegram_gets_the_pictures_as_photos(box):
    import asyncio

    from hub import bot

    record = files.save(jpeg(), "p1.jpg", "image/jpeg")
    sent = []

    class Message:
        async def reply_photo(self, handle, caption=None):
            sent.append((handle.read(), caption))

    objects = [{"kind": "image", "file": record["id"], "caption": "Alex Example", "shown": True},
               {"kind": "image", "file": record["id"], "caption": "drawn by the brain"}, {"kind": "question", "id": 1}]
    asyncio.run(bot.send_pictures(Message(), objects))
    assert sent == [(jpeg(), "Alex Example")]
