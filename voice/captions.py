"""Read-along captions: the lines of a spoken reply on his reply card, each shown as he starts it,
with where every word starts so the card can underline the word he is saying.

The reply card is put up by the ears with `voiced` (presence.show_reply), and stays empty until the
first line is heard. Each clip that plays carries its text and word times in its face track
(`caption`, from Speaker.fetch_face). The moment its first sample is heard (the playback clock,
device latency included), `heard` splits it into sentences and adds them to the card's `said`:
`{text, at, words: [[start, end], ...]}`, `at` on the wall clock and the word times in seconds
from `at`. The card plays them against its own clock and the saved lipsync delay.

Word times come from the clip itself when the mouth aligner measured it (voice/mouth.py, about
30 ms off the sound), else from the speech service's own word timestamps (Cartesia's, 40 to
130 ms off, issue #227), else they are spread over the clip by the length of each word.
"""

import difflib
import re
import threading
import time

from . import presence

FRESH_S = 30.0
AFTER_S = 8.0
_ENDS = re.compile(r"[.!?…。！？][\"'”’)\]]*$")
_SHORT = {"mr.", "mrs.", "ms.", "dr.", "st.", "vs.", "etc.", "e.g.", "i.e.", "no.", "approx.", "jr.", "sr."}
_lock = threading.Lock()
_bound = {"id": None, "lines": 0}
_heard = {"lines": [], "over": None}


def _norm(word):
    return re.sub(r"[^\w]", "", str(word).lower())


def _spread(tokens, duration, start=0.05, tail=0.12):
    """Starts for tokens spread over the voiced part of the clip by their length."""
    if not tokens:
        return []
    span = max(0.1, duration - start - tail)
    weights = [len(t) + 1 for t in tokens]
    total = float(sum(weights))
    starts, at = [], start
    for w in weights:
        starts.append(round(at, 3))
        at += span * w / total
    return starts


def _mapped(tokens, words):
    """The speech service's word starts mapped onto the shown tokens, None where no word matched.
    The service read the text after the pronunciation table, so the words may differ a little."""
    if not words:
        return [None] * len(tokens)
    said = [_norm(w[0]) for w in words]
    shown = [_norm(t) for t in tokens]
    out = [None] * len(tokens)
    matcher = difflib.SequenceMatcher(a=shown, b=said, autojunk=False)
    for a, b, size in matcher.get_matching_blocks():
        for k in range(size):
            out[a + k] = float(words[b + k][1])
    if len(tokens) == len(words):
        for i, start in enumerate(out):
            if start is None:
                out[i] = float(words[i][1])
    return out


def _filled(starts, tokens, duration):
    """Fills the gaps in a list of starts by spreading the words between known neighbours by
    their length, and keeps the whole list in order."""
    known = [i for i, s in enumerate(starts) if s is not None]
    if not known:
        return _spread(tokens, duration)
    out = list(starts)
    n = len(out)
    anchors = [(-1, 0.05)] + [(i, float(out[i])) for i in known] + [(n, max(float(out[known[-1]]), duration - 0.12))]
    for (i, a), (j, b) in zip(anchors, anchors[1:]):
        if j - i <= 1:
            continue
        span = list(range(max(i, 0), j))
        weights = [len(tokens[k]) + 1 for k in span]
        total = float(sum(weights))
        at = a
        for k, w in zip(span, weights):
            if k > i:
                out[k] = at
            at += (b - a) * w / total
    last = 0.0
    for i, s in enumerate(out):
        last = max(float(s), last)
        out[i] = round(last, 3)
    return out


def timings(text, duration, measured=None, words=None):
    """[start, end] in seconds for every token of text.split(). `measured` is the aligner's
    start per token (None where it found nothing), `words` the speech service's
    [(word, start, end)]. The aligner wins when it placed most of the words, then the service,
    then the length of each word."""
    tokens = text.split()
    if not tokens:
        return [], "none"
    measured = list(measured or [])[: len(tokens)]
    placed = sum(1 for s in measured if s is not None)
    service = _mapped(tokens, words)
    found = sum(1 for s in service if s is not None)
    if measured and placed >= 0.8 * len(tokens):
        starts, source = _filled(measured + [None] * (len(tokens) - len(measured)), tokens, duration), "audio"
    elif words and found >= 0.5 * len(tokens):
        starts, source = _filled(service, tokens, duration), "service"
    else:
        starts, source = _spread(tokens, duration), "estimate"
    ends = []
    for i, start in enumerate(starts):
        if i + 1 < len(starts):
            ends.append(round(max(start, starts[i + 1]), 3))
            continue
        tail = None
        if words:
            tail = float(words[-1][2])
        if tail is None or tail <= start:
            tail = min(max(duration, start + 0.2), start + 0.25 + 0.07 * len(tokens[i]))
        ends.append(round(tail, 3))
    return [[s, e] for s, e in zip(starts, ends)], source


def lines(text, times):
    """The clip as sentences: [(text, offset of its first word, [[start, end], ...] from it)]."""
    tokens = text.split()
    out, begin = [], 0
    for i, token in enumerate(tokens):
        last = i == len(tokens) - 1
        follows = tokens[i + 1] if not last else ""
        ends = _ENDS.search(token) and token.lower() not in _SHORT and not follows[:1].islower()
        if ends or last:
            part = tokens[begin:i + 1]
            spans = times[begin:i + 1]
            zero = spans[0][0]
            out.append((" ".join(part), zero, [[round(s - zero, 3), round(e - zero, 3)] for s, e in spans]))
            begin = i + 1
    return out


def place_cues(said, placed):
    """Gives each line its own expression cues, [[index of the word it comes before, the cue], ...] counted
    from the line's first word. One between two lines opens the next, unless it closes a pair."""
    begin = 0
    for n, line in enumerate(said):
        count = len(line["words"])
        last = n == len(said) - 1
        mine = [[index - begin, cue] for index, cue in placed
                if begin < index < begin + count
                or index == begin and not (n and cue.startswith("</"))
                or index == begin + count and (last or cue.startswith("</"))]
        if mine:
            line["cues"] = mine
        begin += count


def begin():
    """A reply starts: what was heard of the one before is forgotten."""
    with _lock:
        _heard.update(lines=[], over=None)


def over(now=None):
    """The voice stopped, at the end of the reply or mid word."""
    with _lock:
        _heard["over"] = time.time() if now is None else now


def words_heard(now=None):
    """The lines heard since begin(), the last one only up to the word he stopped on."""
    with _lock:
        until = _heard["over"] or (time.time() if now is None else now)
        found = [" ".join(word for word, (start, _) in zip(line["text"].split(), line["words"]) if line["at"] + start <= until)
                 for line in _heard["lines"]]
    return [line for line in found if line]


def heard(caption, at):
    """A clip with text is heard from `at` (wall clock): its sentences go on the reply card. A clip
    that is not the bound card's but is on a newer voiced card moves to that one: the other persona
    took over the answer, and her lines read along on her own card."""
    if not caption or not caption.get("text"):
        return
    with _lock:
        _heard["lines"] += [{"text": text, "at": at + offset, "words": spans}
                            for text, offset, spans in lines(caption["text"], caption.get("words") or [])]
        card = _bound["id"]
        if card is not None and not presence.holds(card, caption["text"]):
            newer = presence.take_voiced(FRESH_S, caption["text"])
            if newer is not None and newer != card:
                presence.end_said(card, spoke=_bound["lines"] > 0, linger=AFTER_S, now=at)
                card = newer
                _bound.update(id=card, lines=0)
        if card is None:
            card = presence.take_voiced(FRESH_S, caption["text"])
            _bound.update(id=card, lines=0)
        if card is None:
            return
        said = [{"text": text, "at": round(at + offset, 3), "words": spans}
                for text, offset, spans in lines(caption["text"], caption.get("words") or [])]
        place_cues(said, caption.get("cues") or [])
        if said:
            _bound["lines"] += len(said)
            presence.add_said(card, said, **({"voice": caption["voice"]} if caption.get("voice") else {}))


def finish(now=None):
    """The reply is over, heard to the end or cut: the card keeps the lines he started and stops
    following his voice now."""
    with _lock:
        card, count = _bound["id"], _bound["lines"]
        _bound.update(id=None, lines=0)
    if card is not None:
        presence.end_said(card, spoke=count > 0, linger=AFTER_S, now=time.time() if now is None else now)


def unheard(text=None):
    """Nothing of a reply could be heard (deaf, muted, no speech came back, a cut before the first
    sound): the voiced card waiting for his voice shows its whole text at once. With `text` only
    the card holding that line."""
    card = presence.take_voiced(FRESH_S, text)
    if card is not None:
        presence.end_said(card, spoke=False, linger=AFTER_S)


def bound():
    """Whether the reply playing now has a card following it."""
    with _lock:
        return _bound["id"] is not None
