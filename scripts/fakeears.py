#!/usr/bin/env python3
"""A stand-in for the ears' control panel (voice/ears_api.py), for screenshots of the Voice page.

    fakeears.py PORT SCENE

SCENE is one of untrained, waiting, names, stops, learning, done, trained, refuses (every action fails), failed,
or cycle: a turn every 18.5 s for the chat's presence mark, asleep, the name, listening,
thinking and speaking, then a call that never becomes a request, with the mic and speaker
levels of a voice.
The meters move, so a shot looks like a live page. Nothing touches a microphone.
"""

import json
import math
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT, SCENE = int(sys.argv[1]), sys.argv[2]


MODEL = {
    "trained_at": "2026-11-09T19:42:10", "threshold": 0.77, "patience": 2, "recordings": 20, "held_out": 4,
    "held_out_recall_clean": 1.0, "held_out_recall_noisy": 0.92, "validation_hours": 10.7, "validation_fires": 0,
    "seconds": 139.0, "ready": True, "speaker_min": 0.86, "speaker_self_low": 0.91, "speaker_self_mean": 0.95,
    "talk_hours": 2.1, "talk_fires": 0, "talk_min": 0.62, "talk_pieces": 20000,
    "dictation": {"clips": 902, "used": 798, "used_hours": 8.33, "says_name": 43, "little_speech": 46, "other_voice": 15},
}


def takes(n, dropped=None):
    """n kept takes, with the left out ones from dropped ({position: why}) among them."""
    dropped = dropped or {}
    out, kept = [], 0
    for i in range(n + len(dropped)):
        if i in dropped:
            out.append({"ok": False, "why": dropped[i], "seconds": 0.14 if dropped[i] == "short" else 0.4})
        else:
            out.append({"ok": True, "why": "", "seconds": round(0.52 + 0.03 * (kept % 5), 2), "file": f"{kept:03d}.wav"})
            kept += 1
    return out


def session(stage, **kw):
    base = {"active": True, "stage": stage, "said": "", "recording": False, "holds_mic": True, "names": 0,
            "heard_s": 0.0, "takes": [], "progress": 0.0, "log": [], "metrics": None, "error": "", "paused": [],
            "retrain": False, "quiet": False, "started": time.time() - 60, "last": None}
    base.update(kw)
    return base


def status():
    t = time.time()
    wobble = 0.5 + 0.5 * math.sin(t * 3.1)
    mic = 0.004 + 0.03 * wobble
    out = {"state": "asleep", "listening": True, "trained": False, "model": None,
           "samples": {"pos": 0, "speech": 0, "room": 0},
           "live": {"mic": mic, "speakers": 0.0, "score": 0.0, "peak": 0.0, "threshold": None, "voice_min": None},
           "wakes": [], "session": None,
           "duck": {"on": True, "level": 20, "levels": [10, 15, 20, 30], "active": False, "suspended": False, "held": 0}}
    if SCENE == "untrained":
        out["state"] = "untrained"
    elif SCENE == "names":
        out["state"] = "training"
        out["session"] = session("names", said="Say my name as many times as you like, with a short pause between each. Press Done when you are finished.",
                                 recording=True, names=14, heard_s=31.4, takes=takes(14, {0: "cut_start", 7: "short"}), paused=["spotify"])
        out["live"]["mic"] = 0.09
    elif SCENE == "stops":
        out.update(state="training", trained=True, model=MODEL, stops={"fewest": 3, "words": {"stop": 8, "no": 1, "nej": 0}})
        out["session"] = session("names", word="stops", said="Now say “no” eight times, the same way.", recording=True, names=5, heard_s=6.2, takes=takes(5))
        out["live"]["mic"] = 0.09
    elif SCENE == "waiting":
        out["state"] = "speaking"
        out["trained"] = True
        out["model"] = MODEL
        out["session"] = {"active": True, "stage": "waiting", "said": "One moment while I finish speaking.", "retrain": False}
    elif SCENE == "learning":
        out.update(state="asleep", trained=True, model=MODEL)
        out["session"] = session("learning", said="I will learn your voice now. You may speak to me while I do.", progress=0.61,
                                 holds_mic=False, names=26, takes=takes(26),
                                 log=["26 takes of the name; from this mic: 2 speech, 3 room", "checking on recordings held out of training",
                                      "  step 2000/4000, loss 0.0017"])
    elif SCENE == "notready":
        bad = dict(MODEL, ready=False, validation_fires=138, threshold=0.97, held_out_recall_clean=0.75, left_out={"early": 8, "late": 1})
        out.update(state="asleep", trained=True, model=bad, samples={"pos": 42, "speech": 2, "room": 1})
        out["live"].update(threshold=0.97, voice_min=0.73)
    elif SCENE == "done":
        out.update(state="asleep", trained=True, model=MODEL, samples={"pos": 46, "speech": 2, "room": 3})
        out["live"].update(threshold=0.77, voice_min=0.86)
        out["session"] = session("done", active=False, holds_mic=False, said="I have finished. I know your voice better now.",
                                 names=26, takes=takes(26), metrics=MODEL, progress=1.0)
    elif SCENE in ("trained", "refuses"):
        model = dict(MODEL, talk_fires=2, talk_fire_clips=[
            {"clip": "1794100000.1.wav", "end_s": 3.84}, {"clip": "1794100100.2.wav", "end_s": 11.2}])
        out.update(state="asleep", trained=True, model=model, samples={"pos": 20, "speech": 2, "room": 1},
                   live_wakes={"pos": 31, "neg": 4})
        out["words"] = {"diablo": {"trained": True, "model": model, "samples": {"pos": 20, "live-pos": 31}},
                        "milim": {"trained": True, "model": dict(MODEL, recordings=24, trained_at="2026-12-09T21:10:00",
                                                                   held_out_recall_noisy=0.88, validation_fires=1, validation_hours=12.2),
                                  "samples": {"pos": 24, "live-pos": 9}, "live_wakes": {"pos": 9, "neg": 1}}}
        out["live"].update(threshold=0.77, voice_min=0.86, score=0.12 * wobble, peak=0.31, speakers=0.05)
        out["stops"] = {"fewest": 3, "words": {"stop": 2, "no": 9, "nej": 0}}
        out["wakes"] = [
            {"at": t - 3600, "score": 0.97, "voice": 0.95, "outcome": "answered", "clip": "1794200000000"},
            {"at": t - 1500, "score": 0.88, "voice": None, "outcome": "echo", "clip": "1794200001000"},
            {"at": t - 600, "score": 0.91, "voice": 0.62, "outcome": "voice", "clip": "1794200002000"},
            {"at": t - 90, "score": 0.99, "voice": 0.96, "outcome": "answered", "clip": None},
        ]
    elif SCENE == "failed":
        out["state"] = "untrained"
        out["samples"] = {"pos": 6, "speech": 0, "room": 0}
        out["session"] = session("failed", active=False, holds_mic=False, takes=takes(6), names=6,
                                 error="only 6 usable recordings of the name, 10 or more needed")
    return out


CYCLE = [("asleep", 3.0), ("waking", 0.5), ("listening", 3.5), ("thinking", 3.0), ("speaking", 4.0),
         ("asleep", 2.0), ("waking", 0.5), ("listening", 2.0)]


def cycle():
    t = time.time() % sum(d for _, d in CYCLE)
    for state, length in CYCLE:
        if t < length:
            break
        t -= length
    voice = 0.02 + 0.18 * abs(math.sin(t * 9.0) * math.sin(t * 2.3 + 1))
    return {"state": state, "mic": voice if state in ("waking", "listening") else 0.003,
            "speakers": voice if state == "speaking" else 0.0, "score": 0.0, "peak": 0.0,
            "listening": True, "trained": True, "wakes": [], "samples": {"pos": 20, "speech": 2, "room": 1}}


def clips(word):
    """A name's recordings as GET /v1/ears/clips answers: real calls with scores, setup takes."""
    t = time.time()
    many, takes = (31, 20) if word == "diablo" else (9, 24)
    scores = [0.97, 0.91, 0.99, 0.86, 0.94, 0.98, 0.89, 0.95]
    gap = 5 if word == "diablo" else 11
    activation = [{"id": str(int((t - 3600 * (i * gap + 1.3)) * 1000)), "at": t - 3600 * (i * gap + 1.3),
                   "score": scores[(i + gap) % len(scores)], "outcome": "answered"} for i in range(many)]
    training = [{"id": f"{n:03d}", "take": n + 1} for n in reversed(range(takes))]
    return {"word": word, "activation": activation, "training": training}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, body):
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if SCENE == "cycle":
            return self._send(cycle())
        if self.path.startswith("/v1/ears/clips"):
            return self._send(clips("milim" if "word=milim" in self.path else "diablo"))
        s = status()
        if self.path.startswith("/v1/ears/live"):
            return self._send({**s["live"], "state": s["state"]})
        self._send(s)

    def do_POST(self):
        if SCENE == "refuses":
            data = json.dumps({"error": "OSError: [Errno 98] address already in use"}).encode()
            self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        self._send({"ok": True})


ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
