"""Where each mora of a known line is in a recording, with pydomino's model (MIT, Dwango Media Village).

The model gives, for every 10 ms, how likely each phoneme is to turn into each other one there, and how likely nothing
turns. align() walks the line through that, every way a mora may be said beside the others, and keeps the likeliest
walk. free() walks with no line at all and gives what the model itself hears. How far the two lie apart says whether
the line is what was said: a recording of another word fits its own sounds far better than it fits these."""

import numpy as np

from . import sounds

RATE = 16000
STEP = 0.01
LEAST = 3
EDGE_S = 0.15


class Aligner:
    def __init__(self, model, tokens, threads=1):
        import onnxruntime

        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        options.enable_cpu_mem_arena = False
        self.session = onnxruntime.InferenceSession(str(model), options, providers=["CPUExecutionProvider"])
        self.pairs = tokens
        self.at = {pair: at for at, pair in enumerate(tokens)}
        self.names = sorted({name for pair in tokens for name in pair})
        place = {name: at for at, name in enumerate(self.names)}
        self.source = np.array([place[a] for a, _ in tokens])
        self.goal = np.array([place[b] for _, b in tokens])

    def hear(self, audio):
        """(turns, stays): the log chance of every turn, and of none, at each 10 ms."""
        room = np.zeros(int(EDGE_S * RATE), np.float32)
        turns, stays = self.session.run(None, {"input_waveform": np.concatenate([room, audio.astype(np.float32), room])[None]})
        return turns[0], stays[0]

    def align(self, heard, morae):
        """The likeliest walk of the line: ([(mora, [(phoneme, start, end), ...]), ...], its score per frame), or (None, 0) when
        the recording is too short for it. Times are in seconds of the recording."""
        turns, stays = heard
        options = sounds.ways(morae)
        frames = len(stays)
        if frames < LEAST * sum(len(found[0]) for found in options) + 2:
            return None, 0.0
        sums = np.concatenate([[0.0], np.cumsum(stays)])
        layers, states = [], {sounds.REST: (np.concatenate([[0.0], sums[1:-1]]), None)}
        for mora, found in enumerate(options):
            following = {}
            for way, phones in enumerate(found):
                for last, (score, _) in states.items():
                    track, held, before = [], score, last
                    for phone in phones:
                        turn = self.at.get((before, phone))
                        if turn is None:
                            held = None
                            break
                        held, back = self._turn(held, turns[:, turn], stays)
                        track.append(back)
                        before = phone
                    if held is None:
                        continue
                    if before not in following or held[-1] > following[before][0][-1]:
                        following[before] = (held, (last, way, track))
            if not following:
                return None, 0.0
            layers.append(following)
            states = following
        best = None
        for last, (score, _) in states.items():
            turn = self.at.get((last, sounds.REST))
            if turn is None:
                continue
            ends = score + turns[:, turn] + (sums[-1] - sums[1:])
            at = int(np.argmax(ends))
            if best is None or ends[at] > best[0]:
                best = float(ends[at]), last, at
        if best is None or not np.isfinite(best[0]):
            return None, 0.0
        total, last, until = best
        out = []
        for mora in range(len(morae) - 1, -1, -1):
            _, (before, way, track) = layers[mora][last]
            spans = []
            for phone, back in zip(reversed(options[mora][way]), reversed(track)):
                start = int(back[until])
                spans.append((phone, start * STEP - EDGE_S, until * STEP - EDGE_S))
                until = start
            out.append((morae[mora], spans[::-1]))
            last = before
        return out[::-1], total / frames

    def _turn(self, score, turn, stays):
        """One phoneme further. score[t] is the best walk whose phoneme may end with the turn at t; the result is the same for the
        phoneme that starts there, and back[t] is where it started. A phoneme holds LEAST frames."""
        frames = len(stays)
        sums = np.concatenate([[0.0], np.cumsum(stays)])
        start = score + turn - sums[1:]
        best = np.maximum.accumulate(start)
        where = np.maximum.accumulate(np.where(start >= best, np.arange(frames), 0))
        held, back = np.full(frames, -np.inf), np.zeros(frames, int)
        held[LEAST:] = best[:frames - LEAST] + sums[LEAST:frames]
        back[LEAST:] = where[:frames - LEAST]
        return held, back

    def free(self, heard):
        """What the model hears by itself: ([phoneme, ...], its score per frame)."""
        turns, stays = heard
        count, frames = len(self.names), len(stays)
        rest = self.names.index(sounds.REST)
        score = np.full(count, -np.inf)
        score[rest] = 0.0
        steps = []
        for t in range(frames):
            moved = score[self.source] + turns[t]
            best = np.full(count, -np.inf)
            np.maximum.at(best, self.goal, moved)
            stay = score + stays[t]
            steps.append((best > stay, moved))
            score = np.maximum(best, stay)
        at, out = rest, []
        total = score[rest]
        for t in range(frames - 1, -1, -1):
            turned, moved = steps[t]
            if turned[at]:
                into = np.flatnonzero(self.goal == at)
                out.append(self.names[at])
                at = int(self.source[into[np.argmax(moved[into])]])
        return [name for name in reversed(out) if name != sounds.REST], float(total) / frames


def tokens(path):
    """The turns in the order of the model's output, from pydomino's own list."""
    with open(path, encoding="utf-8") as file:
        rows = file.read().replace('R"(', "").replace(')"', "").split("\n")
    return [tuple(row.split()) for row in rows if row.strip()]
