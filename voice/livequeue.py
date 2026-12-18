"""Ordered task-group queue and smart newest-group cancellation for live mode."""

import re
import time
from dataclasses import dataclass, field

_CANCEL_PREFIX = re.compile(
    r"^\W*(?:(?:oh|uh|um|wait|no|nope|hold on|sorry|okay|ok)\W+)*"
    r"(?:(?:actually\W+)?(?:never\s*mind|i\s+changed\s+my\s+mind|change\s+of\s+plan|scratch\s+that|forget\s+(?:that|it)|cancel\s+(?:that|the\s+last(?:\s+one)?|those)|abort\s+that)|"
    r"actually\W+(?:no|don'?t|do\s+not|stop|cancel|go\s+back(?!\W+(?:to|til)\b)|instead))\b"
    r"(?:[\s,.!?]+(?:i\s+changed\s+my\s+mind|never\s*mind|scratch\s+that|forget\s+that|cancel\s+that|actually|instead))*[\s,.!?]*",
    re.I,
)
_CANCEL_INLINE = re.compile(
    r"\b(?:actually[\s,]+never\s*mind|never\s*mind[\s,]+i\s+changed\s+my\s+mind|i\s+changed\s+my\s+mind|scratch\s+that|forget\s+that|cancel\s+that)\b[\s,.!?]*",
    re.I,
)


def parse_cancel_replace(text):
    """Detects a mind-change/cancellation phrase and returns (cancelled, replacement_text)."""
    raw = " ".join(str(text or "").split())
    if not raw:
        return False, ""
    head = _CANCEL_PREFIX.match(raw)
    if head:
        rest = raw[head.end():].strip(" ,.;:!?")
        return True, rest
    inline = _CANCEL_INLINE.search(raw)
    if inline:
        rest = raw[inline.end():].strip(" ,.;:!?")
        return True, rest
    return False, ""


@dataclass
class TaskGroup:
    group_id: str
    utterance: str
    steps: list = field(default_factory=list)
    state: str = "queued"
    index: int = 0
    created_at: float = 0.0
    reason: str = ""
    results: list = field(default_factory=list)

    def remaining(self):
        return self.steps[self.index:] if self.state in ("queued", "running") else []

    def next_step(self):
        if self.state not in ("queued", "running") or self.index >= len(self.steps):
            return None
        return self.steps[self.index]


class TaskQueue:
    """FIFO queue of grouped task lists. New utterances enqueue without dropping earlier ones;
    cancellation cancels the newest active/queued group."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.groups = []
        self._active = None

    def enqueue(self, group_id, utterance, steps):
        steps = [dict(s) for s in (steps or ()) if isinstance(s, dict)]
        if not steps:
            return None
        existing = self._by_id(group_id)
        if existing is not None and existing.state in ("queued", "running"):
            existing_keys = {s.get("key") for s in existing.steps if s.get("key")}
            added = 0
            for step in steps:
                key = step.get("key")
                if key and key in existing_keys:
                    continue
                existing.steps.append(step)
                if key:
                    existing_keys.add(key)
                added += 1
            existing.utterance = str(utterance or existing.utterance)
            return existing if added else None
        group = TaskGroup(
            group_id=str(group_id),
            utterance=str(utterance or ""),
            steps=steps,
            state="queued",
            created_at=self.clock(),
        )
        self.groups.append(group)
        return group

    def _by_id(self, group_id):
        gid = str(group_id)
        for group in reversed(self.groups):
            if group.group_id == gid:
                return group
        return None

    def active(self):
        if self._active is not None and self._active.state == "running":
            return self._active
        self._active = None
        return None

    def next_step(self):
        """Returns (group, step) for the next step to execute in strict FIFO order, or (None, None)."""
        current = self.active()
        if current is not None:
            step = current.next_step()
            if step is not None:
                return current, step
            current.state = "done"
            self._active = None
        for group in self.groups:
            if group.state == "queued":
                step = group.next_step()
                if step is None:
                    group.state = "done"
                    continue
                group.state = "running"
                self._active = group
                return group, step
        return None, None

    def complete_step(self, group, ok=True, detail=""):
        if group is None or group.state not in ("running", "queued"):
            return
        group.results.append({"index": group.index, "ok": bool(ok), "detail": str(detail or "")})
        group.index += 1
        if group.index >= len(group.steps):
            group.state = "done" if all(r["ok"] for r in group.results) else "failed"
            if self._active is group:
                self._active = None

    def cancel_newest(self, reason="cancelled"):
        """Cancels the newest non-finished task group. Returns (cancelled_group, was_running)."""
        for group in reversed(self.groups):
            if group.state in ("queued", "running"):
                was_running = group.state == "running" and self._active is group
                group.state = "cancelled"
                group.reason = reason
                if was_running:
                    self._active = None
                return group, was_running
        return None, False

    def cancel_all(self, reason="stopped"):
        cancelled = []
        for group in self.groups:
            if group.state in ("queued", "running"):
                group.state = "cancelled"
                group.reason = reason
                cancelled.append(group)
        self._active = None
        return cancelled

    def pending_groups(self):
        return [g for g in self.groups if g.state in ("queued", "running")]

    def pending_steps(self):
        return sum(len(g.remaining()) for g in self.groups)

    def has_work(self):
        return any(g.state in ("queued", "running") and g.index < len(g.steps) for g in self.groups)

    def trim(self, keep=30):
        finished = [g for g in self.groups if g.state not in ("queued", "running")]
        if len(finished) > keep:
            drop = set(id(g) for g in finished[:-keep])
            self.groups = [g for g in self.groups if id(g) not in drop]
