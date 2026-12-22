"""The sound of the desk, held to the programs it runs: the duck, the hold, the speaker tap and every sound started
as a program of its own (tests/golden/desk-sound-*.json, tests/deskrig.py)."""

import json
import threading
from types import SimpleNamespace

import numpy as np
import pytest

from tests.deskrig import Rig, held
from voice import act, chime, duck, ears_api, ownsound, quiet, speakers, tts, wake

FULL = 65536
FAULTS = {
    "all well": {},
    "no PipeWire tools": {name: "missing" for name in ("pw-dump", "pw-cli", "pactl", "parec", "pw-play", "pw-record")},
    "nothing answers": {name: "fails" for name in ("pw-dump", "pw-cli", "pactl", "playerctl")},
    "everything hangs": {name: "hangs" for name in ("pw-dump", "pw-cli", "pactl", "playerctl")},
    "volumes cannot be set": {"pw-cli": "fails"},
    "no players": {"playerctl": "missing"},
}


def node(serial, name, volume=1.0, soft=None, way="Output", state="running", **props):
    return {"id": serial + 100, "type": "PipeWire:Interface:Node", "info": {
        "state": state,
        "props": {"media.class": f"Stream/{way}/Audio", "object.serial": serial, "application.name": name,
                  "application.process.binary": name.lower(), "media.name": f"{name} plays", **props},
        "params": {"Props": [{"channelVolumes": [volume, volume], "softVolumes": [volume if soft is None else soft] * 2}]}}}


class Sound(Rig):
    """The rig with a PipeWire that remembers the soft volume of each stream."""

    def reset(self, nodes=None, sink="speakers", **desk):
        super().reset(**desk)
        self.nodes = [node(7, "Firefox"), node(8, "Spotify", 0.5), node(9, "Diablo")] if nodes is None else nodes
        self.sink = sink
        self.answers = {"pw-dump": lambda argv: (0, json.dumps(self.nodes)), "pactl": self.pactl, "pw-cli": self.pw_cli}

    def stream(self, key, value):
        return next((n for n in self.nodes if (n["id"] if key == "id" else n["info"]["props"][key]) == value), None)

    def pactl(self, argv):
        if argv[1] == "get-default-sink":
            return 0, self.sink + "\n"
        params = self.stream("object.serial", int(argv[2]))["info"]["params"]["Props"][0]
        params["channelVolumes"] = params["softVolumes"] = [duck.linear(v) for v in argv[3:]]
        return 0, ""

    def pw_cli(self, argv):
        gains = argv[4].split("[")[1].split("]")[0].split(",")
        self.stream("id", int(argv[2]))["info"]["params"]["Props"][0]["softVolumes"] = [float(g) for g in gains]
        return 0, ""


@pytest.fixture
def rig(monkeypatch, tmp_path):
    monkeypatch.setattr(speakers, "HELD_FILE", tmp_path / "held.json")
    monkeypatch.setattr(speakers, "PAUSE_DROP_FILE", tmp_path / "dropped.json")
    monkeypatch.setattr(speakers, "gvoice_media", lambda *a: None)
    monkeypatch.setattr(chime, "path", lambda name: f"/chimes/{name}.wav")
    monkeypatch.setattr(ownsound, "GATE", ownsound.OwnSound())
    return Sound(monkeypatch, tmp_path)


def story(rig, call):
    try:
        gave = call()
    except Exception as error:
        gave = f"{type(error).__name__}: {error}"
    return {"gave": gave, "ran": rig.ran()}


def every_fault(rig, calls, name, **desk):
    found = {}
    for fault, faults in FAULTS.items():
        for what, call in calls.items():
            rig.reset(**desk)
            rig.faults = faults
            found[f"{what}, {fault}"] = story(rig, call)
    held(name, found)


@pytest.fixture
def ducker(rig, tmp_path):
    made = []

    def make(saved=None):
        state = tmp_path / f"ducked-{len(made)}.json"
        if saved is not None:
            state.write_text(json.dumps(saved))
        made.append(duck.Ducker(config_file=tmp_path / "duck.json", state_file=state, clock=lambda: 0.0, wall=lambda: 1000.0))
        made[-1].started = made[-1].running = True
        return made[-1]

    return make


def test_the_duck(rig, ducker):
    def talk():
        one = ducker()
        one.active = True
        one._tick()
        down = sorted(one.held)
        rig.nodes.append(node(11, "Game"))
        one._tick()
        one.active = False
        one._tick()
        return [down, sorted(one.held)]

    def dims():
        one = ducker()
        ops = [{"stream": 7, "from": [FULL, FULL], "to": [FULL // 2, FULL // 2]}, {"stream": 55, "from": [FULL], "to": [1]}]
        one.dim(ops)
        one.lift(ops)

    def stop():
        one = ducker()
        one.active = True
        one._tick()
        one.stop()

    def call():
        rig.nodes += [node(12, "Vesktop"), node(13, "Vesktop", way="Input")]
        return sorted(ducker().calls())

    every_fault(rig, {"a conversation": talk, "a dim": dims, "stopping": stop, "calls": call}, "desk-sound-duck.json")


def test_what_a_dead_run_left_down(rig, ducker):
    entry = {"index": 7, "app": "firefox", "name": "Firefox", "from": [FULL, FULL], "to": [FULL // 5, FULL // 5]}
    low = [node(7, "Firefox", duck.linear(FULL // 5)), node(8, "Spotify", 1.0, 0.01)]
    every_fault(rig, {"soft": lambda: ducker({"soft": True, "held": [entry]}).recover(),
                      "from before the soft volume": lambda: ducker({"held": [entry]}).recover(),
                      "nothing saved": lambda: ducker().recover()}, "desk-sound-recover.json", nodes=low)


def test_the_hold_without_gvoice(rig, monkeypatch):
    monkeypatch.setattr(speakers.duck, "DUCK", SimpleNamespace(
        claim=lambda: set(), calls=lambda: set(), quiet=lambda: False, before_resume=lambda *a: None, dim=lambda ops: None,
        lift=lambda ops: None))

    def hush():
        with speakers.Hush() as hushed:
            return list(hushed.paused)

    def hold(mode="pause"):
        one = speakers.SoundHold(gap=0)
        one.acquire(mode)
        paused = list(one.paused)
        one.release()
        return paused

    def stuck():
        one = speakers.SoundHold(gap=0)
        one.acquire("pause")
        was, rig.playerctl = rig.playerctl, lambda args: (0, "Paused\n" if args[-1] == "status" else "")
        try:
            one.release()
        finally:
            rig.playerctl = was

    players = {"spotify": "Playing", "firefox.instance_1_7": "Playing", "firefox.instance_2_8": "Playing", "mpv": "Paused"}
    every_fault(rig, {"hush": hush, "hold": hold, "a dim hold": lambda: hold("dim"), "a player that stays paused": stuck},
                "desk-sound-hold.json", players=players)


def test_the_speaker_tap(rig, monkeypatch):
    monkeypatch.setattr(threading, "Thread", lambda **kwargs: SimpleNamespace(start=lambda: None))

    def tap(sinks):
        rig.sink = sinks[0]
        one = speakers.Speakers(detect=False)
        rest = list(sinks[1:])

        def sleep(seconds):
            rig.sleep(seconds)
            rig.sink = rest.pop(0) if rest else rig.sink
            one.running = bool(rest)

        monkeypatch.setattr(speakers.time, "sleep", sleep)
        one._watch()
        one.close()
        return one.sink

    every_fault(rig, {"another output": lambda: tap(["speakers", "speakers", "headphones", "headphones", ""]),
                      "no output": lambda: tap(["", "", "speakers", "speakers"])}, "desk-sound-tap.json")


def test_sounds_played_and_recorded(rig, monkeypatch, tmp_path):
    monkeypatch.setattr(threading, "Thread", lambda **kwargs: SimpleNamespace(start=lambda: None))
    monkeypatch.setattr("builtins.input", lambda *a: "")

    class Named:
        name = "/clips/heard.wav"

        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return None

    monkeypatch.setattr(ears_api.tempfile, "NamedTemporaryFile", Named)
    monkeypatch.setattr(wake, "write_wav", lambda path, audio: None)

    def kept():
        live = SimpleNamespace(lock=threading.Lock(), player=None, playing_until=0.0)
        owner = next(c for c in vars(ears_api).values() if isinstance(c, type) and "_play" in vars(c))
        try:
            owner._play(live, np.zeros(10, dtype=np.float32))
        finally:
            assert (live.playing_until > 0) == (live.player is not None)

    def started(call):
        return lambda: getattr(call(), "args", None)

    every_fault(rig, {"a chime": started(lambda: chime.play("ok")), "a chime waited on": started(lambda: chime.play("ok", wait=True)),
                      "a line": started(lambda: tts._spawn_player("/lines/one.wav")), "a kept clip": kept,
                      "a recording": lambda: act.record("/takes/one.wav")}, "desk-sound-played.json")


def test_what_the_goals_hear(rig):
    nodes = [node(7, "Firefox"), node(8, "Spotify", state="idle"), node(9, "Diablo"), node(10, "Vesktop", way="Input")]
    every_fault(rig, {"streams": quiet.streams, "probe": lambda: {k: quiet.probe()[k] for k in ("sound", "call")}},
                "desk-sound-heard.json", nodes=nodes)
