import os
import sys
import tempfile
from pathlib import Path

# Tests never read this box's own values: no local.env, a made-up tailnet and home subnet.
os.environ["DIABLO_LOCAL_ENV"] = "/nonexistent/diablo-local.env"
os.environ["DIABLO_HUB_CONFIG"] = "/nonexistent/hub.toml"
os.environ["DIABLO_HEARING"] = "/nonexistent/diablo-hearing.txt"
os.environ["DIABLO_TAILNET"] = "tailnet.example.ts.net"
os.environ["DIABLO_HOME_SUBNET"] = "192.168.1.0/24"
os.environ["DIABLO_MAIL_ACCOUNTS"] = "home=alex@example.com,work=alex@work.example"
os.environ["DIABLO_MAIL_AGENT"] = "robin@example.com"
# Tests know an invented owner, peer, clock and lamps, never this box's own.
os.environ["DIABLO_OWNER_NAME"] = "Alex"
os.environ["DIABLO_OWNER_FULL_NAME"] = "Alex Example"
os.environ["DIABLO_PEER_NAME"] = "Robin"
os.environ["DIABLO_PEER_OWNER"] = "Sam"
os.environ["DIABLO_TIMEZONE"] = "Europe/Berlin"
os.environ["DIABLO_HUE_NAMES"] = "left=desk lamp,up=ceiling light|overhead,right=floor lamp"
os.environ["DIABLO_REPO"] = "example/diablo"
# Tests know an invented fleet, never this box's own.
os.environ["DIABLO_FLEET"] = "hubbox hub t3; sparebox standby t3; deskbox desktop t3 wake=00:11:22:33:44:55; lapbox laptop t3; nasbox"
# Tests never reuse a clip a real voice made on this box; the cache tests point it at their own dir.
os.environ["DIABLO_SPEECH_CACHE"] = "off"
os.environ["DIABLO_SPOKEN"] = "off"
# Tests never ask the Whisper of diablo-stt to read a line.
os.environ["DIABLO_STT_URL"] = "http://127.0.0.1:9"
# Tests never find this box's Fish Audio key in the keyring or the environment.
os.environ["DIABLO_KEYRING"] = "off"
os.environ.pop("FISH_API_KEY", None)
# Tests never write in the keyring of the connections and the chat apps on this box.
os.environ["DIABLO_CONNECTION_KEYS"] = "/nonexistent/diablo-keys/connections.json"
# Tests never ask the claude CLI for the plan windows.
os.environ["DIABLO_CLAUDE_USAGE"] = "off"

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import lockguard


@pytest.fixture(autouse=True)
def every_component_on(request, monkeypatch):
    """Tests run with every component on, the way a fully set up hub has them. tests/test_components.py
    sets REAL_COMPONENTS and reads the real state."""
    from hub import components

    if getattr(request.module, "REAL_COMPONENTS", False):
        components.forget()
        yield
        components.forget()
        return
    monkeypatch.setattr(components, "on", lambda cid: cid in components.BY_ID)
    monkeypatch.setattr(components, "active", lambda: list(components.BY_ID))
    yield


@pytest.fixture(autouse=True)
def nobody_else_writes_the_reply(request, monkeypatch):
    """Tests get a reply as the model of the turn ends on it. tests/test_finalwords.py sets REAL_WRITER."""
    from hub import finalwords

    if not getattr(request.module, "REAL_WRITER", False):
        monkeypatch.setattr(finalwords, "brain", lambda: None)
    yield


@pytest.fixture(autouse=True)
def every_desk_module_on(request, monkeypatch):
    """Tests run with every module of the desk on, whatever this box has or switched off. tests/test_desk_modules.py
    sets REAL_MODULES and reads the real state."""
    from voice import modules

    modules.forget()
    if not getattr(request.module, "REAL_MODULES", False):
        monkeypatch.setattr(modules, "on", lambda mid: mid in modules.found())
        monkeypatch.setattr(modules, "switched_off", lambda mid: False)
    yield
    modules.forget()


_left = {"path": None, "module": None}


@pytest.fixture(autouse=True)
def a_database_there(request):
    """A test that opens no database of its own reads an empty one, not a deleted file or one another test file left."""
    from hub import db

    here = request.module.__name__
    foreign = db.path() == _left["path"] and here != _left["module"]
    if db.path() is not None and os.path.exists(db.path()) and not foreign:
        yield
        _left.update(path=db.path(), module=here)
        return
    with tempfile.TemporaryDirectory(prefix="diablo-empty-") as folder:
        db.init(os.path.join(folder, "diablo.db"))
        yield
        _left.update(path=db.path(), module=here)


@pytest.fixture(autouse=True)
def no_pitch_worker(request, monkeypatch):
    """Practice works out pitch accents on a thread that outlives a test and writes beside the database that is open
    when it ends, maybe while its folder is being removed. tests/test_pitch.py sets REAL_PITCH and runs it."""
    from hub.parts.practice import pitch

    if not getattr(request.module, "REAL_PITCH", False):
        monkeypatch.setattr(pitch, "learn", lambda pairs, mark: None)


@pytest.fixture(autouse=True)
def screen_unlocked(monkeypatch):
    """The ears ask the real screen lock; a CI runner has none, which counts as locked. Tests
    about the lock patch ears.locked themselves."""
    try:
        from voice import ears
    except ImportError:
        return
    monkeypatch.setattr(ears, "locked", lambda: False)
    monkeypatch.setattr(ears, "screen_lock", lambda: "")
    monkeypatch.setattr(ears, "desk_can", dict)


@pytest.fixture(autouse=True)
def line_origin_reads_no_real_lock(monkeypatch):
    """The origin of a chat line asks the lock host; tests never reach a real box. Tests about
    the lock state on a line patch lockguard.probe and call the real reader."""
    server = sys.modules.get("hub.server")
    if server is not None:
        monkeypatch.setattr(server, "read_lock", lambda origin: lockguard.Guard(origin=origin))


@pytest.fixture(autouse=True)
def lock_state_in_tmp(tmp_path, monkeypatch):
    monkeypatch.setattr(lockguard, "STATE", tmp_path / "lockguard")
    monkeypatch.setattr(lockguard, "LOG", tmp_path / "lockguard" / "locked.log")
    from hub.parts.selftest import selftest

    monkeypatch.setattr(selftest, "STATE", tmp_path / "selftest.json")
    from hub import gatekeeper

    monkeypatch.setattr(gatekeeper, "STATE", tmp_path / "gatekeeper.json")
    monkeypatch.setattr(gatekeeper, "LOG", tmp_path / "gatekeeper.jsonl")
    gatekeeper._said.clear()
    from hub import athome
    from hub.parts.reminders import conditions, place, promises

    athome.forget()
    monkeypatch.setattr(place, "STATE", tmp_path / "elsewhere.json")
    monkeypatch.setattr(promises, "STATE", tmp_path / "promises.json")
    conditions._read.clear()
    from hub.parts.spendwatch import spendwatch

    monkeypatch.setattr(spendwatch, "STATE", tmp_path / "spendwatch.json")
    from hub.parts.desktop import checkins

    monkeypatch.setattr(checkins, "STATE", tmp_path / "checkins.json")
    from hub.parts.desktop import interview

    monkeypatch.setattr(interview, "STATE", tmp_path / "interviews.json")
    monkeypatch.setattr(checkins, "CREATINE_LOG", tmp_path / "creatine.jsonl")
    from hub import needs
    from hub.parts.desktop import waiting

    monkeypatch.setattr(waiting, "STATE", tmp_path / "waiting.json")
    monkeypatch.setitem(needs._shown, "needs", None)
    from hub.parts.t3 import t3settle

    monkeypatch.setattr(t3settle, "STATE", tmp_path / "t3-finish.json")
    monkeypatch.setattr(t3settle, "_revived", [0.0])
    monkeypatch.setattr(t3settle, "_cleared", [0.0])


@pytest.fixture(autouse=True)
def live_session_out_of_reach(tmp_path, monkeypatch):
    """No test writes the ring or the log of a real live session, or reads his mouse and keyboard."""
    try:
        from voice.modules.live import handwatch, live
    except ImportError:
        return
    monkeypatch.setattr(live, "STATE_DIR", tmp_path / "live")
    monkeypatch.setattr(handwatch, "start", lambda *a, **k: None)


@pytest.fixture(autouse=True)
def github_out_of_reach(monkeypatch):
    """No test asks GitHub about a pull request; tests about them patch pulls.fetch themselves."""
    import httpx
    from hub.parts.t3 import pulls

    def offline(repo, number):
        raise httpx.ConnectError("no GitHub in tests")

    monkeypatch.setattr(pulls, "fetch", offline)


@pytest.fixture(autouse=True)
def jev_out_of_reach(monkeypatch):
    """No test asks Jev over the network by accident: choose() has no answer. Tests about it patch it or jev.ask."""
    from hub import jev

    monkeypatch.setattr(jev, "choose", lambda *args, **kwargs: None)


@pytest.fixture(autouse=True)
def no_claude_in_tests(monkeypatch):
    monkeypatch.setenv("DIABLO_AUTOSHIP", "0")
    monkeypatch.setenv("DIABLO_SELFTEST", "0")
    monkeypatch.setenv("DIABLO_SPENDWATCH", "0")
    from hub import threads

    async def offline(self, text):
        raise RuntimeError("no claude in tests")

    monkeypatch.setattr(threads.Quick, "ask", offline)
    monkeypatch.setattr(threads, "executable", lambda: None)
    from hub import brains

    monkeypatch.setattr(brains.Lanes, "fill_soon", lambda self: None)
    brains._lanes.clear()


@pytest.fixture(autouse=True)
def no_whole_reading(monkeypatch):
    """A test that wants a reading of the whole line patches voice.whole._post itself."""
    try:
        from voice import whole
    except ImportError:
        return
    monkeypatch.setitem(whole._state, "until", 0.0)
    monkeypatch.setattr(whole, "warm", lambda *a, **k: None)


@pytest.fixture(autouse=True)
def mouth_off_the_live_orb(tmp_path, monkeypatch):
    """Speech in tests writes its mouth track to a temp file, never the one the orb watches,
    and follows loudness instead of loading the aligner model."""
    try:
        from voice import mouth
    except ImportError:
        return
    monkeypatch.setattr(mouth, "TRACK_FILE", tmp_path / "mouth.json")
    monkeypatch.setattr(mouth._aligner, "_ready", False)
    monkeypatch.setattr(mouth._aligner, "_retry_at", float("inf"))


@pytest.fixture(autouse=True)
def caught_lines_off_the_live_ears(tmp_path, monkeypatch):
    """What the ears keep of a line while he says it goes to a temp folder, never beside the lines of this box."""
    try:
        from voice import caught
    except ImportError:
        return
    monkeypatch.setattr(caught, "folder", lambda: tmp_path / "diablo-ears")


@pytest.fixture(autouse=True)
def ears_state_off_the_live_orb(tmp_path, monkeypatch):
    """The ears' state file in tests is a temp one, never the ears.json the orb reads, and who
    is on (STICKY persona) and who he speaks to (ADDRESSED, CALLED, the floor) start the same in every test."""
    try:
        from voice import ears
    except ImportError:
        yield
        return
    monkeypatch.setattr(ears, "STATE_FILE", tmp_path / "ears.json")
    monkeypatch.setattr(ears, "STATE_DIR", tmp_path)
    monkeypatch.setitem(ears.STICKY, "persona", "diablo")
    monkeypatch.setitem(ears.ADDRESSED, "persona", "diablo")
    monkeypatch.setitem(ears.CALLED, "persona", None)
    monkeypatch.setattr(ears.PENDING, "floor", type(ears.PENDING.floor)(ears.PENDING.clock))
    yield


@pytest.fixture(autouse=True)
def input_field_off_the_desk(tmp_path, monkeypatch):
    """Words and acts in a test never put the input field up on this box's screen, nor reach the orb's program."""
    from voice import clean, deskmode

    monkeypatch.setattr(clean, "REAL", "grim")
    monkeypatch.setattr(deskmode, "STATE_DIR", tmp_path)
    monkeypatch.setattr(deskmode, "FILE", tmp_path / "control.json")
    monkeypatch.setattr(deskmode, "EARS", tmp_path / "ears.json")
    monkeypatch.setenv("DIABLO_PRESENCE_SOCKET", str(tmp_path / "no-presence.sock"))


@pytest.fixture(autouse=True)
def workout_card_off_the_desk(tmp_path, monkeypatch):
    """A "stop" in a test never reaches the workout card up on this box: it once ended a real set,
    and the test failed on the card's answer."""
    from voice import workcard

    if not workcard.CARDCTL.exists():
        return
    monkeypatch.setattr(workcard.ctl(), "CARD", tmp_path / "workout-card.json")
    monkeypatch.setattr(workcard.ctl(), "CONTROL", tmp_path / "workout-control")


@pytest.fixture(autouse=True)
def live_words_off_the_real_service(tmp_path, monkeypatch):
    """A turn in a test never has its audio written down by this box's diablo-livewords."""
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))


@pytest.fixture(autouse=True)
def diablo_speaks_first():
    """Who answered last is process state (hub/personas.py); each test starts with nobody, so a
    turn routed to Milim in one test never changes the voice another one hears."""
    from hub import personas

    personas.spoke(personas.DIABLO, at=0)
    yield
    personas.spoke(personas.DIABLO, at=0)


@pytest.fixture(autouse=True)
def own_sound_starts_quiet():
    """Sounds the ears play close the wake detector for a moment (voice/ownsound.py); a clip a
    test left playing must not deafen the next test."""
    try:
        from voice import ownsound
    except ImportError:
        yield
        return
    ownsound.GATE._spans.clear()
    yield
    ownsound.GATE._spans.clear()


@pytest.fixture(autouse=True)
def lamps_settle_at_once(monkeypatch):
    """A real bridge needs a moment before a lamp's read-back means anything; the fakes do not."""
    from hub.parts.hue import hue
    monkeypatch.setattr(hue, "SETTLE_S", 0)


@pytest.fixture(autouse=True)
def hub_serving():
    """A restart test ends with the hub closing (hub/closing.py); the next test starts serving."""
    from hub import closing

    closing.reset()
    yield
    closing.reset()


@pytest.fixture(autouse=True)
def every_voice_up():
    """Which voices are left alone for a while is process state; each test starts with all of them up and
    every place at Fish free."""
    from hub import fishaudio

    def fresh():
        fishaudio._paid["refused_until"] = 0.0
        fishaudio.PLACES = type(fishaudio.PLACES)(fishaudio.PLACES.size)
        tts = sys.modules.get("voice.tts")
        if tts is not None:
            tts._out["until"] = tts._fish_out["until"] = 0.0

    fresh()
    yield
    fresh()
