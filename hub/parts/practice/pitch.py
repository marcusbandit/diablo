"""The pitch accent of a Japanese line, as steps a screen can draw beside it.

The owner asked on 2026-12-13 to see the intonation of the word he practises, one step per kana. Standard
Japanese has two heights, so a step is high or low and nothing in between. Where the voice falls comes
from Open JTalk with its NAIST dictionary (pyopenjtalk-plus, MIT, the dictionary BSD), which knows the accent
of each word and the rules that join words into accent phrases, so おはようございます is worked out as a
phrase. Nothing here is ever a model's guess, and a line gets no steps at all when Open JTalk does not
know a word in it, or reads it another way than the practice line says.

The dictionary takes about 170 MB of memory, so it never loads in the hub: learn() hands the lines it has not seen to a short
process of its own (`python -m hub.parts.practice.pitch`) and keeps the answers in pitch.json beside the database. of()
only looks there, so a question never waits for it.

A contour is a list of accent phrases, {"moras": [[kana, 0 or 1], ...], "drop": whether the voice falls
right after the last of them}. drop is what tells 犬 from 水, which sound alike until a particle follows.
"""

import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from ... import db, furigana

logger = logging.getLogger("diablo.hub.pitch")

VERSION = 1
FILE = "pitch.json"
WORK_S = 120
RETRY_S = 600
_SMALL = "ゃゅょぁぃぅぇぉゎ"
_KANA = re.compile("[ぁ-ゖー]")
_SAME = {("わ", "は"), ("え", "へ"), ("お", "を"), ("じ", "ぢ"), ("ず", "づ")}
_LONG = "あいうえおー"
_POLITE = ("ござる", "ございます")
_lock = threading.Lock()
_kept = {"path": None, "lines": {}}
_work = {"thread": None, "mark": None, "after": 0.0}


def morae(kana):
    """The morae of a word in kana, in hiragana: a small kana belongs to the one before it, while ー, っ
    and ん are morae of their own. Anything that is no kana is left out."""
    out = []
    for char in furigana.hiragana(kana):
        if char in _SMALL and out:
            out[-1] += char
        elif _KANA.match(char):
            out.append(char)
    return out


def levels(count, accent):
    """High (1) or low (0) for each mora of an accent phrase. accent is the mora the voice falls after, 0
    when it never does: heiban 0, atamadaka 1, odaka the last mora, nakadaka any other."""
    if accent == 1:
        return [1] + [0] * (count - 1)
    return [int(at > 0 and (not accent or at < accent)) for at in range(count)]


def _sounds_like(said, written):
    """Whether a mora as it is pronounced is the one written: は as わ, and a long vowel as ー."""
    return said == written or (said, written) in _SAME or said == "ー" and written in _LONG


def contour(nodes, reading):
    """The contour of a line from Open JTalk's words for it, each {pron, acc, mora_size, chain_flag}, with
    the kana of reading on the steps. None when the two do not say the same. ございます goes on in the
    phrase of a flat word before it, as おはようございます is said, where Open JTalk starts a phrase of its own."""
    phrases = []
    for node in nodes:
        said = morae(node["pron"])
        if not said:
            continue
        polite = phrases and not phrases[-1]["accent"] and node.get("orig") in _POLITE
        if polite:
            phrases[-1]["accent"] = len(phrases[-1]["said"]) + node["acc"]
        elif node["chain_flag"] != 1 or not phrases:
            phrases.append({"said": [], "accent": node["acc"]})
        phrases[-1]["said"] += said
    written = morae(reading)
    said = [mora for phrase in phrases for mora in phrase["said"]]
    if not written or len(said) != len(written) or not all(map(_sounds_like, said, written)):
        return None
    out, at = [], 0
    for phrase in phrases:
        count, accent = len(phrase["said"]), phrase["accent"]
        if not 0 <= accent <= count:
            return None
        out.append({"moras": [list(pair) for pair in zip(written[at:at + count], levels(count, accent))], "drop": accent == count})
        at += count
    return out


def _read(line, reading):
    import pyopenjtalk
    nodes, words = pyopenjtalk.run_frontend_detailed(line)
    if any(word["is_unknown"] and not word["is_ignored"] for word in words):
        return None
    return contour(nodes, reading)


def main():
    """Reads [[line, reading], ...] as JSON and writes their contours, in the same order, as the last line:
    null for a line with no sure accent, false for one that broke."""
    out = []
    for line, reading in json.load(sys.stdin):
        try:
            out.append(_read(line, reading))
        except ImportError:
            raise
        except Exception as error:
            print(f"{line}: {error}", file=sys.stderr)
            out.append(False)
    print("\n" + json.dumps(out, ensure_ascii=False))


def _ask(pairs):
    """The contours of the lines, from a process that ends when it is done."""
    root = Path(__file__).resolve().parents[3]
    done = subprocess.run([sys.executable, "-m", "hub.parts.practice.pitch"], input=json.dumps(pairs), capture_output=True, text=True,
                          timeout=WORK_S, cwd=root, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    if done.returncode:
        raise RuntimeError((done.stderr or "").strip()[-200:])
    found = json.loads(done.stdout.strip().splitlines()[-1])
    if len(found) != len(pairs):
        raise RuntimeError("not every line came back")
    return found


def _key(line, reading):
    return f"{line}\t{reading}"


def _lines():
    """What is kept, read again when the database is another one. Call it with the lock held."""
    path = os.path.join(os.path.dirname(db.path()) or ".", FILE)
    if _kept["path"] != path:
        _kept.update(path=path, lines={})
        try:
            with open(path, encoding="utf-8") as file:
                found = json.load(file)
            if found.get("version") == VERSION:
                _kept["lines"] = found["lines"]
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError, KeyError) as error:
            logger.warning("the pitch accents could not be read: %s", error)
    return _kept["lines"]


def of(line, reading):
    """The contour of a line, or None while there is none."""
    with _lock:
        return _lines().get(_key(line, reading))


def work(pairs):
    """Finds and keeps the contours of the lines not seen before, but not of one that broke, which is tried
    again another time. Nothing is kept when the database is another one by then. Returns how many there were."""
    with _lock:
        have = _lines()
        path = _kept["path"]
        left = [list(pair) for pair in dict.fromkeys(map(tuple, pairs)) if _key(*pair) not in have]
    if not left:
        return 0
    found = _ask(left)
    with _lock:
        lines = _lines()
        if _kept["path"] != path:
            return 0
        lines.update({_key(*pair): one for pair, one in zip(left, found) if one is not False})
        with open(f"{path}.new", "w", encoding="utf-8") as file:
            json.dump({"version": VERSION, "lines": lines}, file, ensure_ascii=False)
        os.replace(f"{path}.new", path)
    logger.info("%s lines got a pitch accent, %s have none", sum(map(bool, found)), sum(one is None for one in found))
    return len(left)


def once(line, reading):
    """The contour of a line of his own, worked out now and not kept, or None. It takes a second or two, so never in a
    turn of his."""
    return of(line, reading) or _ask([[line, reading]])[0] or None


def learn(pairs, mark):
    """Has the lines that pairs() gives worked out on a thread, once for each mark. After a failure it
    waits RETRY_S."""
    with _lock:
        running = _work["thread"] is not None and _work["thread"].is_alive()
        if running or mark == _work["mark"] or time.monotonic() < _work["after"]:
            return
        thread = _work["thread"] = threading.Thread(target=_learn, args=(pairs, mark), name="pitch", daemon=True)
        thread.start()


def _learn(pairs, mark):
    try:
        work(pairs())
        _work["mark"] = mark
    except Exception as error:
        _work["after"] = time.monotonic() + RETRY_S
        logger.warning("no pitch accents: %s", str(error)[:200])


if __name__ == "__main__":
    main()
