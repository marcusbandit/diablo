"""Read-along captions: the lines of a spoken reply on his reply card, each shown as he starts it,
with where every word starts so the card can underline the word he is saying.

The reply card is put up by the ears with `voiced` (presence.show_reply), and stays empty until the
first line is heard. Each clip that plays carries its text and word times in its face track
(`caption`, from Speaker.fetch_face). The moment its first sample is heard (the playback clock,
device latency included), `heard` splits it into sentences and adds them to the card's `said`:
`{text, at, words: [[start, end], ...]}`, `at` on the wall clock and the word times in seconds
from `at`. The card plays them against its own clock and the saved lipsync delay.

The words are those of text.split(). A line with Japanese in it, which has no spaces, is cut into the
words it is said in (voice/morae.py, `cut`) and carries them as `parts`, one for each entry of `words`,
every one with the space that follows it, so joined they are the text.

Word times come from the clip itself when the mouth aligner measured it (voice/mouth.py, about
30 ms off the sound), else from the speech service's own word timestamps (Cartesia's, 40 to
130 ms off, issue #227), else they are spread over the clip by the length of each word.
"""

import difflib
import re
import threading
import time

from . import morae, presence

FRESH_S = 30.0
AFTER_S = 8.0
SOON_S = 0.15
_ENDS = re.compile(r"[.!?…。！？][\"'”’)\]]*$")
_SHORT = {"mr.", "mrs.", "ms.", "dr.", "st.", "vs.", "etc.", "e.g.", "i.e.", "no.", "approx.", "jr.", "sr."}
_lock = threading.Lock()
_bound = {"id": None, "lines": 0}
_heard = {"lines": [], "over": None}
_now = {"caption": None, "at": 0.0, "first": 0, "card": None, "from": 0, "held": None,
        "stale": False}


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
    if any(morae.japanese(token) for token in tokens):
        return _by_letter(tokens, words)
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


def _by_letter(tokens, words):
    """As _mapped, for a line with Japanese in it, which the service cuts into other words than the card: the
    time of the letter each one opens with."""
    letters = [(letter, float(start) + (float(end) - float(start)) * i / len(norm))
               for word, start, end in words for norm in [_norm(word)] for i, letter in enumerate(norm)]
    shown = [(letter, i if k == 0 else None) for i, token in enumerate(tokens) for k, letter in enumerate(_norm(token))]
    out = [None] * len(tokens)
    matcher = difflib.SequenceMatcher(a=[letter for letter, _ in shown], b=[letter for letter, _ in letters], autojunk=False)
    for a, b, size in matcher.get_matching_blocks():
        for k in range(size):
            if shown[a + k][1] is not None:
                out[shown[a + k][1]] = round(letters[b + k][1], 3)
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


PACE_S = 0.065
PACE_JAPANESE_S = 0.13
PACES = (0.6, 1.6)


def expected(text, seconds, words):
    """How long a line still being made will be: what is there, and the letters it has not come to yet at the
    pace of the ones it has."""
    letters = len(_norm(text))
    said = min(letters, sum(len(_norm(word)) for word, _, _ in words or []))
    usual = PACE_JAPANESE_S if morae.japanese(text) else PACE_S
    until = float(words[-1][2]) if words else seconds
    pace = until / said if said > 3 else usual
    pace = max(PACES[0] * usual, min(PACES[1] * usual, pace))
    return max(seconds, until + (letters - said) * pace + 0.12)


def timings(text, duration, measured=None, words=None, tokens=None, part=False):
    """[start, end] in seconds for every token of text.split(), or for `tokens`. `measured` is the aligner's
    start per token (None where it found nothing), `words` the speech service's
    [(word, start, end)]. The aligner wins when it placed most of the words, then the service,
    then the length of each word. part says the service has only come to the first of them yet."""
    tokens = text.split() if tokens is None else tokens
    if not tokens:
        return [], "none"
    measured = list(measured or [])[: len(tokens)]
    placed = sum(1 for s in measured if s is not None)
    service = _mapped(tokens, words)
    found = sum(1 for s in service if s is not None)
    if measured and placed >= 0.8 * len(tokens):
        starts, source = _filled(measured + [None] * (len(tokens) - len(measured)), tokens, duration), "audio"
    elif words and (found if part else found >= 0.5 * len(tokens)):
        starts, source = _filled(service, tokens, duration), "service"
    else:
        starts, source = _spread(tokens, duration), "estimate"
    ends = []
    for i, start in enumerate(starts):
        if i + 1 < len(starts):
            ends.append(round(max(start, starts[i + 1]), 3))
            continue
        tail = None
        if words and not part:
            tail = float(words[-1][2])
        if tail is None or tail <= start:
            tail = min(max(duration, start + 0.2), start + 0.25 + 0.07 * len(tokens[i]))
        ends.append(round(tail, 3))
    return [[s, e] for s, e in zip(starts, ends)], source


def timed(text, duration, pieces=None, words=None, part=False):
    """What a clip's caption says of its words: {"words": as timings() gives them for text.split(), "source"},
    and for a line with Japanese "parts", [[the word, its start, its end], ...] for morae.cut(text). `pieces`
    is the aligner's start for each of those, part as in timings()."""
    cut = morae.cut(text)
    times, source = timings(text, duration, pieces, words, tokens=[word for word, _ in cut], part=part)
    out = {"words": [], "source": source}
    for (_, token), (start, end) in zip(cut, times):
        if token == len(out["words"]):
            out["words"].append([start, end])
        out["words"][-1][1] = end
    if len(cut) > len(out["words"]):
        follows = [token for _, token in cut[1:]] + [cut[-1][1]]
        out["parts"] = [[word + " " * (after != token), start, end]
                        for (word, token), after, (start, end) in zip(cut, follows, times)]
    return out


def lines(text, times, parts=None):
    """The clip as sentences: [(text, offset of its first word, [[start, end], ...] from it)], and with `parts`
    (see timed) the words of each as a fourth."""
    tokens = [word.strip() for word, _, _ in parts] if parts else text.split()
    times = [[start, end] for _, start, end in parts] if parts else times
    out, begin = [], 0
    for i, token in enumerate(tokens):
        last = i == len(tokens) - 1
        follows = tokens[i + 1] if not last else ""
        ends = _ENDS.search(token) and token.lower() not in _SHORT and not follows[:1].islower()
        if ends or last:
            spans = times[begin:i + 1]
            zero = spans[0][0]
            mine = [word for word, _, _ in parts[begin:i]] + [token] if parts else tokens[begin:i + 1]
            out.append((("" if parts else " ").join(mine), zero, [[round(s - zero, 3), round(e - zero, 3)] for s, e in spans],
                        *([mine] if parts else [])))
            begin = i + 1
    return out


def said_lines(caption, at):
    """The lines of a caption as the card takes them, heard from `at`."""
    return [{"text": text, "at": round(at + offset, 3), "words": spans, **({"parts": parts[0]} if parts else {})}
            for text, offset, spans, *parts in lines(caption["text"], caption.get("words") or [], caption.get("parts"))]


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


def _by_part(caption):
    """The cues of a caption, counted in its parts when it has them."""
    placed, parts = caption.get("cues") or [], caption.get("parts")
    if not parts:
        return placed
    firsts = [i for i in range(len(parts)) if i == 0 or parts[i - 1][0].endswith(" ")]
    return [[firsts[index] if index < len(firsts) else len(parts), cue] for index, cue in placed]


def begin():
    """A reply starts: what was heard of the one before is forgotten."""
    with _lock:
        _heard.update(lines=[], over=None)
        _now.update(caption=None, card=None, held=None)


def over(now=None):
    """The voice stopped, at the end of the reply or mid word. Held, it stopped when it went quiet."""
    with _lock:
        _heard["over"] = _now["held"] or (time.time() if now is None else now)


def words_heard(now=None):
    """The lines heard since begin(), the last one only up to the word he stopped on."""
    with _lock:
        until = _heard["over"] or _now["held"] or (time.time() if now is None else now)
        found = [("" if line.get("parts") else " ").join(
                     word for word, (start, _) in zip(line.get("parts") or line["text"].split(), line["words"])
                     if line["at"] + start <= until).strip()
                 for line in _heard["lines"]]
    return [line for line in found if line]


def heard(caption, at):
    """A clip with text is heard from `at` (wall clock): its sentences go on the reply card. A clip
    that is not the bound card's but is on a newer voiced card moves to that one: the other persona
    took over the answer, and her lines read along on her own card."""
    if not caption or not caption.get("text"):
        with _lock:
            _now.update(caption=None, card=None, held=None)
        return
    with _lock:
        _now.update(caption=caption, at=at, first=len(_heard["lines"]), card=None, held=None, stale=False)
        _heard["lines"] += said_lines(caption, at)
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
        said = said_lines(caption, at)
        place_cues(said, _by_part(caption))
        if said:
            _now.update(card=card, **{"from": _bound["lines"]})
            _bound["lines"] += len(said)
            presence.add_said(card, said, **({"voice": caption["voice"]} if caption.get("voice") else {}))


def held(at):
    """His voice went quiet at `at` (wall clock) with the place kept: the card stops on that word, and no line
    after it comes up."""
    with _lock:
        _now["held"] = at
        if _now["card"] is not None:
            presence.hold_said(_now["card"], at)


def went_on(at):
    """His voice goes on after a hold, and the clip playing now counts from `at`, later than it did."""
    with _lock:
        caption = _now["caption"]
        _now["held"] = None
        if caption is None:
            return
        moved, first = said_lines(caption, at), _now["first"]
        _heard["lines"][first:first + len(moved)] = moved
        _now["at"] = at
        if _now["card"] is not None:
            presence.move_said(_now["card"], _now["from"], [line["at"] for line in moved], linger=AFTER_S)
            if _now["stale"]:
                presence.retime_said(_now["card"], _now["from"], moved, linger=AFTER_S)
        _now["stale"] = False


def retimed(caption, now=None):
    """The clip playing now was still being made when it began, and more is known of where its words are. A line
    already begun keeps its start, so the card does not write it anew; while he is held it waits for him."""
    if not caption or not caption.get("text"):
        return
    now = time.time() if now is None else now
    with _lock:
        if _now["caption"] is None or _now["caption"].get("text") != caption["text"]:
            return
        _now["caption"] = caption
        _now["stale"] = True
        if _now["held"] is not None:
            return
        first = _now["first"]
        moved = said_lines(caption, _now["at"])
        for line, was in zip(moved, _heard["lines"][first:]):
            if was["at"] <= now + SOON_S:
                late = line["at"] - was["at"]
                line["at"] = was["at"]
                line["words"] = [[round(max(0.0, start + late), 3), round(max(0.0, end + late), 3)] for start, end in line["words"]]
        _heard["lines"][first:first + len(moved)] = moved
        if _now["card"] is not None:
            presence.retime_said(_now["card"], _now["from"], moved, linger=AFTER_S)


def finish(now=None):
    """The reply is over, heard to the end or cut: the card keeps the lines he started and stops
    following his voice now."""
    with _lock:
        card, count = _bound["id"], _bound["lines"]
        _bound.update(id=None, lines=0)
        now = _now["held"] or (time.time() if now is None else now)
        _now.update(caption=None, card=None, held=None)
    if card is not None:
        presence.end_said(card, spoke=count > 0, linger=AFTER_S, now=now)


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
