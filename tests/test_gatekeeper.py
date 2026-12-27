"""The one gate in front of him (hub/gatekeeper.py): what is spoken, shown, pinged, bundled or dropped, and why."""

import asyncio
import json
import sys
import time
from pathlib import Path
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import character, db, deliver, deskbox, devices, gatekeeper, notices, parts, questions, server
from hub.parts.mail import mailnews

HEADERS = {"X-Diablo-Token": "test-token"}


class Sleeper:
    def __init__(self):
        self.asleep = False

    def __call__(self, now=None):
        return self.asleep


@pytest.fixture
def him(tmp_path, monkeypatch):
    db.init(str(tmp_path / "diablo.db"))
    monkeypatch.setattr(gatekeeper, "asleep", him := Sleeper())
    monkeypatch.setattr(character, "guests", lambda: False)
    db.listeners.append(questions.link)
    yield him
    db.listeners.remove(questions.link)


def send(text, kind="report", **more):
    return asyncio.run(deliver.deliver(text, kind, **more))


def stored():
    return [m for m in db.get_messages(50) if m["role"] == "assistant"]


def ways():
    return [(each["way"], each["kind"]) for each in reversed(gatekeeper.rulings())]


def test_awake_a_message_goes_out_and_the_ruling_is_written_down(him):
    done = send("The parcel is here.", "parcel")
    assert stored()[0]["id"] == done["id"]
    assert ways() == [("ping", "parcel")]


def test_asleep_it_is_kept_and_comes_as_one_message_once_he_is_up(him):
    him.asleep = True
    for n in range(3):
        assert send(f"News {n}.", "t3")["bundled"]
    assert stored() == []
    him.asleep = False
    assert asyncio.run(gatekeeper.flush()) == 1
    [only] = stored()
    assert only["text"] == f"{gatekeeper.LINES['many']}\n- News 0.\n- News 1.\n- News 2."
    assert gatekeeper.held() == []
    assert asyncio.run(gatekeeper.flush()) == 0


def test_one_kept_message_goes_out_as_itself(him):
    him.asleep = True
    send("The build is done.", "t3", client_id="t3-1", meta={"persona": "milim"})
    asyncio.run(gatekeeper.flush())
    [only] = stored()
    assert (only["text"], only["meta"]["kind"], only["meta"]["persona"], only["meta"]["client_id"]) == ("The build is done.", "t3", "milim", "t3-1")


def test_a_restart_loses_nothing_and_a_retry_adds_nothing(him):
    him.asleep = True
    for _ in range(3):
        assert send("The parcel is here.", "parcel", client_id="parcel-1")["bundled"]
    send("Another thing.", client_id="other-1")
    assert [each["client_id"] for each in json.loads(gatekeeper.STATE.read_text())["held"]] == ["parcel-1", "other-1"]
    asyncio.run(gatekeeper.flush())
    him.asleep = False
    assert send("The parcel is here.", "parcel", client_id="parcel-1")["bundled"]
    assert len(stored()) == 1


@pytest.mark.parametrize("more", [{"kind": "guard"}, {"kind": "device"}, {"urgent": True}])
def test_urgent_passes_while_he_sleeps(him, more):
    him.asleep = True
    assert send("Somebody is in the room.", **more)["id"]
    assert gatekeeper.rulings()[0]["why"] == "urgent"


def test_a_sign_in_code_passes_and_another_mail_waits(him):
    him.asleep = True
    asyncio.run(mailnews.push("Code 123456", {"kind": "mail", "id": 1, "from": "Example", "subject": "Your code", "summary": "", "code": "123456"}))
    assert len(stored()) == 1
    asyncio.run(mailnews.push("Alex wrote", {"kind": "mail", "id": 2, "from": "Alex", "subject": "Dinner", "summary": "About dinner"}))
    assert len(stored()) == 1 and len(gatekeeper.held()) == 1


@pytest.mark.parametrize("more", [{"origin": "a line on Telegram"}, {"meta": {"pushed": False}}])
def test_what_he_asked_for_is_shown_whatever_the_hour(him, more):
    him.asleep = True
    assert send("Here is the answer.", **more)["id"]
    assert ways() == [("show", "report")]


def test_the_same_words_go_out_once(him):
    first = send("The hub restarted.", "restart")
    again = send("The hub restarted.", "restart")
    assert (again["id"], again["repeat"], len(stored())) == (first["id"], True, 1)
    assert ways()[-1] == ("drop", "restart")
    with mock.patch.object(gatekeeper.time, "time", return_value=time.time() + gatekeeper.REPEAT_S + 1):
        assert not send("The hub restarted.", "restart")["repeat"]


def test_cards_long_words_and_where_they_came_from_survive_the_bundle(him):
    him.asleep = True
    asked = questions.public(questions.ask("orders", {"question": "Shall I order more coffee beans?", "options": [
        {"label": "Order the beans"}, {"label": "Leave the beans"}]}))
    long = "First paragraph.\n\n" + "Word " * 80
    send("Shall I order more coffee beans?", objects=[asked])
    send(long)
    send("Alex wrote about dinner.", "mail", meta={"brought": "a mail you received"})
    asyncio.run(gatekeeper.flush())
    [only] = stored()
    assert long.strip() in only["text"] and "- Alex wrote about dinner." in only["text"]
    assert only["meta"]["objects"][0]["id"] == asked["id"] and only["meta"]["brought"] == "a mail you received"
    assert questions.get(asked["id"])["message"] == only["id"]


def test_what_belongs_to_a_schedule_waits_but_is_never_merged(him):
    him.asleep = True
    send("Done with the notes.", "order", meta={"schedule": {"id": -4, "title": "Notes"}})
    send("A parcel.", "parcel")
    send("A build.", "t3")
    assert asyncio.run(gatekeeper.flush()) == 2
    assert {m["meta"].get("schedule", {}).get("id") for m in stored()} == {-4, None}


def test_a_failed_send_stays_for_the_next_look(him):
    him.asleep = True
    send("A parcel.", "parcel")
    with mock.patch.object(deliver, "send_out", side_effect=RuntimeError("disk")):
        asyncio.run(gatekeeper.flush())
    assert len(gatekeeper.held()) == 1
    asyncio.run(gatekeeper.flush())
    assert (len(gatekeeper.held()), len(stored())) == (0, 1)


def test_nobody_knowing_whether_he_sleeps_keeps_nothing_back(tmp_path):
    db.init(str(tmp_path / "diablo.db"))
    with mock.patch.object(parts, "hooks", side_effect=lambda name: [mock.Mock(side_effect=RuntimeError("no"))] if name == "asleep" else []):
        assert send("A parcel.", "parcel")["id"]


class TestSpeak:
    def say(self, line, now, answer=None, **more):
        with mock.patch.object(deskbox, "call", return_value=answer or {"ok": True}) as call:
            return gatekeeper.speak(line, "mail", now=now, **more), call

    def test_it_is_said_and_written_down(self, him):
        said, call = self.say("Alex wrote.", 1000, persona="diablo", key="k")
        assert said["ok"] and call.call_args == mock.call(["say", "Alex wrote."], persona="diablo", key="k")
        assert ways() == [("speak", "mail")]

    def test_asleep_or_with_guests_nothing_is_said_but_a_wake_up_is(self, him, monkeypatch):
        him.asleep = True
        said, call = self.say("Alex wrote.", 1000)
        assert said == {"ok": False, "why": gatekeeper.ASLEEP} and not call.called
        assert self.say("Time to get up.", 1000, urgent=True)[0]["ok"]
        him.asleep = False
        monkeypatch.setattr(character, "guests", lambda: True)
        assert not self.say("Alex wrote.", 2000)[0]["ok"]

    def test_two_lines_never_come_on_top_of_each_other(self, him):
        assert self.say("One.", 1000)[0]["ok"]
        assert self.say("Two.", 1005)[0]["why"].startswith("busy")
        assert self.say("Two.", 1000 + gatekeeper.GAP_S)[0]["ok"]

    def test_the_same_words_are_not_said_twice_unless_put_anew(self, him):
        assert self.say("One.", 1000)[0]["ok"]
        assert not self.say("One.", 1100)[0]["ok"]
        assert self.say("One.", 1100, anew=True)[0]["ok"]

    def test_a_line_the_ears_refused_was_not_said(self, him):
        assert not self.say("One.", 1000, {"ok": False, "why": "busy"})[0]["ok"]
        assert self.say("One.", 1001)[0]["ok"]

    def test_a_refusal_tried_again_and_again_is_written_down_once(self, him):
        him.asleep = True
        for now in range(1000, 1100, 10):
            self.say("Alex wrote.", now)
        assert len(gatekeeper.rulings()) == 1


class TestPing:
    def ping(self, him, asleep, **more):
        him.asleep = asleep
        send = mock.AsyncMock(return_value={"state": "done"})
        return asyncio.run(gatekeeper.ping({"op": "notify", "text": "Water the plants."}, "schedule", send=send, **more)), send

    def test_the_phone_rings_only_while_he_is_up(self, him):
        assert self.ping(him, False)[0] == {"state": "done"}
        answer, send = self.ping(him, True)
        assert answer["state"] == "asleep" and not send.called
        assert self.ping(him, True, urgent=True)[1].called
        assert self.ping(him, True, up=True)[1].called

    def test_a_ping_that_was_the_only_sign_is_kept_in_words(self, him):
        self.ping(him, True, keep="Notes: all sorted.")
        him.asleep = False
        asyncio.run(gatekeeper.flush())
        assert stored()[0]["text"] == "Notes: all sorted."


def test_the_loop_waits_a_moment_after_he_is_up(him, monkeypatch):
    him.asleep = True
    send("A parcel.", "parcel")
    clock = {"now": time.time()}
    seen = []

    async def nap(_):
        seen.append(len(stored()))
        clock["now"] += gatekeeper.LOOK_S
        him.asleep = len(seen) < 2
        if len(seen) > 8:
            raise asyncio.CancelledError

    monkeypatch.setattr(gatekeeper.time, "time", lambda: clock["now"])
    monkeypatch.setattr(gatekeeper.asyncio, "sleep", nap)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(gatekeeper.run())
    assert seen[:4] == [0, 0, 0, 0] and seen[-1] == 1


def test_the_api_reads_the_rulings_back(him):
    him.asleep = True
    send("A parcel.", "parcel")
    with mock.patch.object(server, "get_config", return_value={"hub_token": "test-token"}), \
            mock.patch.object(devices, "get_config", return_value={"hub_token": "test-token"}):
        client = TestClient(server.app)
        found = client.get("/v1/gatekeeper", headers=HEADERS).json()
        assert client.get("/v1/gatekeeper").status_code in (401, 403)
    assert (found["rulings"][0]["way"], found["rulings"][0]["why"], found["held"][0]["text"]) == ("bundle", gatekeeper.ASLEEP, "A parcel.")


def test_a_notice_that_is_kept_does_nothing_more_yet(him):
    him.asleep = True
    follow = mock.Mock()
    answer = asyncio.run(notices.send(notices.Notice("A parcel.", kind="parcel", then=[follow])))
    assert answer["ok"] and answer["bundled"] and "held" not in answer and not follow.called


def test_two_cards_with_the_same_words_both_go_out():
    assert gatekeeper.rule("Shall I carry this out?", "order").way == gatekeeper.PING
    gatekeeper.note_told("order", "Shall I carry this out?", message=1)
    assert gatekeeper.rule("Shall I carry this out?", "order").way == gatekeeper.DROP
    assert gatekeeper.rule("Shall I carry this out?", "order", asks=True).way == gatekeeper.PING


def test_a_device_that_asks_to_pair_is_not_kept(monkeypatch):
    monkeypatch.setattr(gatekeeper, "asleep", lambda now=None: True)
    assert gatekeeper.rule("A watch wants in.", "pair_ask").way == gatekeeper.PING
