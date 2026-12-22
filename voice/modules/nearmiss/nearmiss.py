"""Moments that sounded a little like a name but woke nobody, kept for Marcus to judge by voice.

The wake detector scores every 80 ms for "Diablo" and "Milim". A wake needs the name's threshold
held for its patience; anything that got part of the way used to leave no trace, and those are the
calls he most wants heard next time. Collector watches the same scores: one utterance over FLOOR
becomes one short clip, from PRE_S before its highest moment to POST_S after it, with the name, the
score and the time beside it. A wake refused on the voice check is kept the same way, since his own
voice a little under the bar ends there too. Nothing here wakes him, chimes or runs a model.

The clips wait in DATA/unconfirmed, outside every samples folder, so training never reads one.
Review plays them to him one at a time, the most promising first. His answer alone decides: yes
files the clip with the name's real calls (samples/live-pos), no with its misfires
(samples/live-neg), both where the next learning already looks, and neither is asked of the
recogniser again. Where he left off is kept, so he can stop and carry on another day.

FLOOR is measured (2026-12-12). Of 62 takes of "Milim" her model had never seen, 24 did not wake her:
12 of those held 0.2 for two frames, 11 held 0.3, and going down to 0.05 found none more, since the
rest scored almost nothing. Two frames at 0.2, both names together, came up about 6 times an hour over
10.7 hours of other people's speech, music and noise, and about once an hour over 25 hours of his own
dictation.

Privacy: the microphone hears everyone in the room. Clips stay on this box, are under 3 s, are never
kept while guests are over or when the hub has not lately said that none are, and go unreviewed
after MAX_AGE_S or past the MAX_KEPT most promising.
"""

import collections
import json
import logging
import os
import re
import threading
import time
import uuid
import wave
from pathlib import Path

import numpy as np

from ... import clips, wake

log = logging.getLogger("diablo.nearmiss")

BLOCK_S = wake.CHUNK / wake.RATE
FLOOR = 0.2
NEED = 2
PRE_S = wake.CLIP_S
POST_S = 0.48
GAP_S = 0.96
LONGEST_S = 2.4
MAX_KEPT = 200
MAX_AGE_S = 14 * 86400
REVIEW = Path.home() / ".local/state/diablo/wake-review.json"
PLAY_PEAK = 0.5
PLAY_GAIN = 12.0
LABELS = {"yes": "pos", "no": "neg"}
ACTIONS = ("next", "yes", "no", "skip", "again", "stop", "status")

_ID = re.compile(r"^[0-9]{10,16}$")
_lock = threading.RLock()


def folder():
    return wake.DATA / "unconfirmed"


class Collector:
    """Feed every block the sleeping detector heard, with its scores. One utterance gives one clip."""

    def __init__(self, keep=None, floor=FLOOR, need=NEED):
        self.keep = keep or save
        self.floor, self.need = floor, need
        self.pre = round(PRE_S / BLOCK_S)
        self.post = round(POST_S / BLOCK_S)
        self.gap = round(GAP_S / BLOCK_S)
        self.longest = round(LONGEST_S / BLOCK_S)
        self.blocks = collections.deque(maxlen=self.pre + self.longest + self.gap + self.post)
        self.drop()

    def drop(self):
        """Forget everything heard: it became a wake, or must not be kept."""
        self.blocks.clear()
        self.at = 0
        self.run = 0
        self.last = None
        self.best = None
        self.opened = None
        self.spent = False

    def feed(self, block, scores, thresholds, stamp):
        """One block. Returns what keep returned when an utterance just ended, else None."""
        self.at += 1
        self.blocks.append(block)
        name = max(scores, key=lambda n: scores[n] / thresholds[n])
        score = scores[name]
        if score < self.floor:
            self.run = 0
            if self.opened is None:
                self.last, self.best = None, None
                return None
            if self.at - self.last < self.gap:
                return None
            return self._close()
        self.run += 1
        self.last = self.at
        if self.spent:
            return None
        if self.best is None or score / thresholds[name] >= self.best["share"]:
            if self.best is None or not self.best.get("why"):
                self.best = {"share": score / thresholds[name], "word": name, "score": score, "at": self.at,
                             "stamp": stamp}
        if self.opened is None and self.run >= self.need:
            self.opened = self.at
        if self.opened is not None and self.at - self.opened >= self.longest:
            out = self._emit()
            self.spent = True
            return out
        return None

    def refused(self, word, score, voice, stamp):
        """The detector fired on the block just heard and the voice check said no: kept as that name."""
        if self.spent:
            return
        self.last = self.at
        self.opened = self.opened or self.at
        self.best = {"share": 1.0, "word": word, "score": score, "at": self.at, "stamp": stamp, "why": "voice",
                     "voice": voice}

    def flush(self, woke=False):
        """The sound was interrupted, by a turn or by the ears' own audio: what is heard so far is
        kept, unless it just became a wake, which saves its own clip. A refusal before it stays."""
        if self.opened is not None and not self.spent and (not woke or (self.best or {}).get("why")):
            self._emit()
        self.drop()

    def _close(self):
        out = None if self.spent else self._emit()
        self.last, self.best, self.opened, self.spent = None, None, None, False
        return out

    def _emit(self):
        best = self.best
        blocks = list(self.blocks)
        after = min(self.at - best["at"], self.post)
        end = len(blocks) - (self.at - best["at"])
        start = max(end - self.pre, 0)
        audio = np.concatenate(blocks[start: end + after])
        about = {"word": best["word"], "score": float(best["score"]), "share": min(float(best["share"]), 1.0),
                 "end_s": round((end - start) * BLOCK_S, 2), "stamp": best["stamp"], "why": best.get("why") or "score"}
        if best.get("voice") is not None:
            about["voice"] = float(best["voice"])
        return self.keep(audio, about)


def save(audio, about, now=None):
    """Writes one clip and its notes to the unconfirmed folder. Returns its path or None."""
    now = time.time() if now is None else now
    stamp = about.get("stamp")
    heard_at = now - (time.monotonic() - stamp) if stamp is not None else now
    notes = {k: round(v, 3) if isinstance(v, float) else v for k, v in about.items() if k != "stamp"}
    notes.update(heard_at=round(heard_at, 3), seconds=round(len(audio) / wake.RATE, 2))
    place = folder()
    path = place / f"{int(now * 1000)}.wav"
    with _lock:
        try:
            place.mkdir(parents=True, exist_ok=True, mode=0o700)
            path.with_suffix(".json").write_text(json.dumps(notes))
            part = path.with_suffix(".part")
            wake.write_wav(part, audio)
            os.chmod(part, 0o600)
            part.replace(path)
        except (OSError, ValueError) as error:
            log.warning("near miss not kept: %s", error)
            path.with_suffix(".json").unlink(missing_ok=True)
            return None
        expire(now)
    log.info("near miss kept: %s %.3f (%s)", notes["word"], notes["score"], notes["why"])
    return path


def _remove(wav):
    wav.unlink(missing_ok=True)
    wav.with_suffix(".json").unlink(missing_ok=True)


def promise(row):
    """How likely this was really him: how near the score came, times how near his voice did."""
    share = min(float(row.get("share") or 0.0), 1.0)
    low = wake.meta(row["word"]).get("speaker_min")
    if row.get("voice") is None or not low:
        return share
    return share * min(float(row["voice"]) / float(low), 1.0)


def waiting():
    """Every unreviewed clip, the most promising first."""
    rows = []
    for wav in folder().glob("*.wav"):
        if not _ID.match(wav.stem):
            continue
        try:
            row = json.loads(wav.with_suffix(".json").read_text())
            row["word"] = wake.word_of(row["word"]).name
        except (OSError, ValueError, KeyError, TypeError):
            continue
        row.update(id=wav.stem, path=wav)
        row["promise"] = promise(row)
        rows.append(row)
    return sorted(rows, key=lambda r: (-r["promise"], -int(r["id"])))


def expire(now=None):
    """Drops what is older than MAX_AGE_S and the least promising past MAX_KEPT. Returns how many."""
    now = time.time() if now is None else now
    gone = 0
    with _lock:
        try:
            for path in folder().iterdir():
                stamp = path.stem
                if _ID.match(stamp) and now - int(stamp) / 1000 > MAX_AGE_S:
                    gone += path.suffix == ".wav"
                    path.unlink(missing_ok=True)
            for row in waiting()[MAX_KEPT:]:
                _remove(row["path"])
                gone += 1
        except FileNotFoundError:
            return gone
        except OSError as error:
            log.warning("old near misses not cleared: %s", error)
    if gone:
        log.info("%d unreviewed near misses expired", gone)
    return gone


def _state():
    try:
        found = json.loads(REVIEW.read_text())
    except (OSError, ValueError):
        found = {}
    found = found if isinstance(found, dict) else {}
    skipped = found.get("skipped") if isinstance(found.get("skipped"), list) else []
    return {"current": found.get("current"), "skipped": [str(s) for s in skipped]}


def _keep_state(state):
    REVIEW.parent.mkdir(parents=True, exist_ok=True)
    tmp = REVIEW.with_suffix(".tmp")
    tmp.write_text(json.dumps(state))
    tmp.replace(REVIEW)


def playable(row):
    """The clip in the ears' inbox, turned up when it is faint. Only this copy is louder. None for a
    clip that cannot be read, which is removed so it never holds up the rest."""
    try:
        audio = wake.read_wav(row["path"])
    except (OSError, EOFError, ValueError, wave.Error) as error:
        log.warning("near miss %s cannot be read, removed: %s", row["id"], error)
        _remove(row["path"])
        return None
    peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
    if 0 < peak < PLAY_PEAK:
        audio = audio * min(PLAY_PEAK / peak, PLAY_GAIN)
    path = clips.INBOX / f"review-{uuid.uuid4().hex[:12]}" / f"{row['id']}.wav"
    wake.write_wav(path, audio)
    return path


def file(row, answer):
    """Moves a judged clip to the name's real calls or its misfires. Training reads the 2 s up to its
    highest moment, the same stretch a wake keeps. Returns the new path or None when it did not save."""
    try:
        audio = wake.read_wav(row["path"])
    except (OSError, EOFError, ValueError, wave.Error) as error:
        log.warning("near miss %s cannot be read: %s", row["id"], error)
        return None
    end = int(float(row.get("end_s") or len(audio) / wake.RATE) * wake.RATE)
    about = {k: row[k] for k in ("score", "voice", "heard_at") if row.get(k) is not None}
    kept = wake.keep_live(audio[max(end - int(wake.CLIP_S * wake.RATE), 0): end], LABELS[answer], word=row["word"],
                          info={**about, "outcome": "his answer", "reviewed": True})
    if kept is not None:
        _remove(row["path"])
        log.info("near miss %s of %s filed as %s", row["id"], row["word"], LABELS[answer])
    return kept


def _public(row):
    return {key: row[key] for key in ("id", "word", "score", "voice", "why", "heard_at", "seconds") if key in row}


def review(action, clip=None, play=None):
    """One step of the review. play takes a path and returns (ok, why). Returns the answer for the
    tool: ok, filed, clip (the one now playing), left, skipped, done, why. A clip becomes the one his
    answer is about only once it was handed to the speakers."""
    if action not in ACTIONS:
        return {"ok": False, "why": f"action is one of {', '.join(ACTIONS)}"}
    with _lock:
        expire()
        rows, state = waiting(), _state()
        by_id = {row["id"]: row for row in rows}
        state["skipped"] = [s for s in state["skipped"] if s in by_id]
        current = by_id.get(str(state["current"]))
        out = {"ok": True}
        if action in ("yes", "no", "skip"):
            if current is None or str(clip or "") != current["id"]:
                return {"ok": False, "why": "that is not the clip he just heard", "left": len(rows),
                        **({"clip": _public(current)} if current else {})}
            if action == "skip":
                state["skipped"].append(current["id"])
            elif file(current, action) is None:
                return {"ok": False, "why": "the clip could not be saved, so it still waits", "left": len(rows),
                        "clip": _public(current)}
            else:
                rows.remove(current)
                out["filed"] = action
                out["word"] = current["word"]
            current = None
            state["current"] = None
        out["left"] = len(rows)
        out["skipped"] = len(state["skipped"])
        if action in ("stop", "status"):
            _keep_state(state)
            return out
        fresh = [row for row in rows if row["id"] not in state["skipped"]]
        if not fresh and action in ("next", "again"):
            fresh, state["skipped"] = list(rows), []
        if current is not None:
            fresh = [current] + [row for row in fresh if row is not current]
        for row in fresh:
            path = playable(row)
            if path is None:
                rows.remove(row)
                continue
            _keep_state(state)
            out.update(left=len(rows), skipped=len(state["skipped"]))
            ok, why = play(path)
            if not ok:
                return {**out, "ok": False, "why": why}
            state["current"] = row["id"]
            _keep_state(state)
            return {**out, "clip": _public(row)}
        state["current"] = None
        _keep_state(state)
        return {**out, "left": len(rows), "done": True}
