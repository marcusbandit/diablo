"""What the live session measures about itself: times, counts and cost, one JSON line a session in live-sessions.jsonl.

Never a word he said, a label or a window's name. A repeat and a correction are told by the rows' order alone."""

import json
import statistics
import threading
import time
from pathlib import Path

FILE = "live-sessions.jsonl"
ROWS = 4000


def quantile(values, at):
    values = sorted(values)
    return values[min(len(values) - 1, int(len(values) * at))] if values else None


def spread(values):
    values = [v for v in values if isinstance(v, (int, float))]
    return {"median": round(statistics.median(values)), "p90": round(quantile(values, 0.9)), "n": len(values)} if values else None


class Log:
    """One session. row() gives the row back, so what is only known later can still be written into it."""

    def __init__(self, path, clock=time.time):
        self.path, self.clock, self.began = Path(path) if path else None, clock, clock()
        self.rows, self.lock = [], threading.Lock()
        self.judges = {}

    def row(self, what, **more):
        made = {"what": what, "at": round(self.clock() - self.began, 2), **more}
        with self.lock:
            if len(self.rows) < ROWS:
                self.rows.append(made)
        return made

    def judge(self, name, seconds, ok, usage=None):
        """One question to Jev or Opus and what it took."""
        usage = usage or {}
        with self.lock:
            kept = self.judges.setdefault(name, {"asked": 0, "failed": 0, "ms": [], "cost": 0.0, "tokens": 0})
            kept["asked"] += 1
            kept["failed"] += not ok
            kept["ms"].append(round(seconds * 1000))
            kept["cost"] += usage.get("cost") or 0.0
            kept["tokens"] += sum(usage.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens"))

    def paid(self, name, cost, tokens):
        """What a question cost when that is told beside its answer, as OpenRouter does."""
        with self.lock:
            kept = self.judges.setdefault(name, {"asked": 0, "failed": 0, "ms": [], "cost": 0.0, "tokens": 0})
            kept["cost"] += cost or 0.0
            kept["tokens"] += tokens or 0

    def summary(self, why, before=None, after=None):
        acts = [r for r in self.rows if r["what"] == "act"]
        return {
            "at": round(self.began), "seconds": round(self.clock() - self.began), "ended": why,
            "lines": sum(r["what"] == "line" for r in self.rows), "acts": len(acts),
            "mid_sentence": sum(bool(r.get("more")) for r in acts), "no_result": sum("shown_ms" in r and r["shown_ms"] is None for r in acts),
            "by": {by: sum(r.get("by") == by for r in acts) for by in sorted({r.get("by") for r in acts})},
            "press_ms": spread([r.get("ms") for r in acts if r.get("by") != "code"]), "code_ms": spread([r.get("ms") for r in acts if r.get("by") == "code"]),
            "step_ms": spread([r.get("step_ms") for r in acts]),
            "halt_ms": spread([r.get("ms") for r in self.rows if r["what"] == "halt"]),
            "halts": sum(r["what"] == "halt" for r in self.rows), "held": sum(r["what"] == "held" for r in self.rows),
            "not_pressed": sum(r["what"] == "not pressed" for r in self.rows), "his_hand": sum(r["what"] == "hand" for r in self.rows),
            "judges": {name: {**{k: kept[k] for k in ("asked", "failed", "tokens")}, "cost": round(kept["cost"], 4), "ms": spread(kept["ms"])}
                       for name, kept in self.judges.items()},
            "cost": round(sum(kept["cost"] for kept in self.judges.values()), 4),
            # His other work runs on the same plan, so this is the most the session can have used, not what it did.
            "plan_before": before, "plan_after": after, "rows": self.rows}

    def end(self, why, before=None, after=None):
        if self.path is None:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a") as file:
                file.write(json.dumps(self.summary(why, before, after)) + "\n")
        except OSError:
            pass


def report(path, days=7, now=None):
    """All sessions of the last days as one set of numbers."""
    now, found = time.time() if now is None else now, []
    try:
        for line in Path(path).read_text().splitlines():
            try:
                one = json.loads(line)
            except ValueError:
                continue
            if one.get("at", 0) >= now - days * 86400:
                found.append(one)
    except OSError:
        pass
    rows = [r for one in found for r in one.get("rows") or []]
    acts = [r for r in rows if r["what"] == "act"]
    minutes = sum(one.get("seconds", 0) for one in found) / 60
    cost = sum(one.get("cost", 0) for one in found)
    used = [one["plan_after"][k] - one["plan_before"][k] for one in found for k in ("seven_day",)
            if k in (one.get("plan_before") or {}) and k in (one.get("plan_after") or {})]
    return {"sessions": len(found), "minutes": round(minutes, 1), "acts": len(acts),
            "mid_sentence": round(sum(bool(r.get("more")) for r in acts) / len(acts), 2) if acts else None,
            "press_ms": spread([r.get("ms") for r in acts if r.get("by") != "code"]), "ring_ms": spread([r.get("ring_ms") for r in acts]), "step_ms": spread([r.get("step_ms") for r in acts]),
            "halt_ms": spread([r.get("ms") for r in rows if r["what"] == "halt"]),
            "held": sum(r["what"] == "held" for r in rows), "halts": sum(r["what"] == "halt" for r in rows),
            "cost": round(cost, 3), "cost_a_minute": round(cost / minutes, 3) if minutes else None,
            "weekly_plan_percent_at_most": round(sum(max(0, u) for u in used), 2) if used else None}
