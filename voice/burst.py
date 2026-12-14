"""Spoken turns in quick succession, answered in one go.

Marcus often says several things in a row. Each turn still goes to the hub on its own and
its reply lands in the chat, but the ears hold the spoken side: every turn started while an
earlier one is still thinking, or its answer is still unsaid, joins that turn's burst. Once
the newest turn is in and he has been quiet for QUIET_S, the answers are said newest first, each
in its own words and as its own reply (plan), so what he hears is what the chat holds. A burst of
one is spoken the moment it is in, as before, and only a lone turn says its first line while it works.

When a newer turn answers the same thing, the hub names the older turns its answer takes the place of
(hub/followup.py). Those are held, not said, until the newer answer is in, and then never said (cover);
when the newer one fails they are said after all.
"""

import itertools
import logging
import re
import threading
import time

from hub import cues, sentences

log = logging.getLogger("diablo.ears.burst")

# After the newest turn of a burst is in, the burst waits this long with no new turn or
# answer before it speaks, so a next "Diablo, and also..." still joins it.
QUIET_S = 2.0
# With answers in but a turn still thinking, the burst waits this long after the last turn
# started or landed. Then the answers that are in are spoken, and the turns still thinking are
# left behind: each speaks once it lands, or joins the next burst.
STRAGGLE_S = 6.0
# After a tool starts, the reply being spoken waits this long for a next line before it ends, so a
# quick tool between two sentences still leaves one reply.
WORK_GRACE_S = 1.5
EARLIER_CHARS = 700


def quiet_s(cfg):
    value = cfg.get("ears.burst_quiet_s") if hasattr(cfg, "get") else None
    if value is None or value == "":
        return QUIET_S
    try:
        return min(max(float(value), 0.0), 15.0)
    except (TypeError, ValueError, AttributeError):
        return QUIET_S


class Burst:
    """The jobs still thinking on the hub, or finished and unsaid, in the order they started.

    Each job runs its hub call on a thread. The main loop asks take_early() for a lone job's
    first lines and take() for a burst that is ready to be spoken."""

    def __init__(self, clock=time.monotonic):
        self.jobs = []
        self.lock = threading.Lock()
        self.clock = clock
        self.last = 0.0
        self.quiet_s = QUIET_S
        self.straggle_s = STRAGGLE_S
        self.work_grace_s = WORK_GRACE_S
        self._serial = itertools.count(1)

    def _live(self):
        return [job for job in self.jobs if not job["dropped"] and job.get("held") is None]

    def start(self, work, tl, said, run=True):
        """work(say) runs the hub call; each line it hands to say is a first line, spoken
        ahead of the answer only while the job is alone in its burst. say.working() says a tool
        has started: the reply being spoken ends once the lines in hand are said, and the lines
        written after the work make a reply of their own. say.expect(seconds) says a first line
        is on its way, so settle waits that long for it before the job goes to the background."""
        now = self.clock()
        job = {"done": threading.Event(), "words": "", "tl": tl, "said": said, "dropped": False, "early": [],
               "working": None, "held": None, "covered": False, "started": now, "finished": None, "n": next(self._serial), "stirred": threading.Event()}

        def say(words):
            with self.lock:
                if not job["dropped"]:
                    job["early"].append(words)
                job["working"] = None
            job["stirred"].set()

        def working():
            with self.lock:
                job["working"] = time.monotonic()
            job["stirred"].set()

        def expect(seconds):
            with self.lock:
                job["expect"] = time.monotonic() + max(float(seconds or 0), 0.0)
            job["stirred"].set()

        say.working = working
        say.expect = expect
        say.cover = lambda client_ids: self.cover(job, client_ids)
        say.fold = lambda: self.fold(job)

        def go():
            try:
                job["words"] = work(say)
            except Exception:
                log.exception("background answer failed")
                self.cover(job, [])
                job["words"] = "That one failed on my side."
            finally:
                self.finish(job)

        with self.lock:
            self.jobs.append(job)
            self.last = max(self.last, now)
            live = self._live()
            if len(live) > 1:
                for each in live:
                    each["grouped"] = True
        if run:
            threading.Thread(target=go, daemon=True, name="answer").start()
        return job

    def cover(self, job, client_ids):
        """This job's answer takes the place of those of the unsaid jobs with these client ids. Alone then,
        it says its lines as they come. [] gives every job it held back to be said."""
        with self.lock:
            for each in self.jobs:
                if not client_ids and each.get("held") is job:
                    each["held"] = None
                elif each is not job and not each["dropped"] and each.get("held") is None and client_id(each) in (client_ids or ()):
                    each["held"] = job
            if client_ids and self._live() == [job]:
                job["grouped"] = False

    def fold(self, job):
        """This job's line is answered by the one before it: it has nothing to say, and the one left alone
        says its answer at once."""
        with self.lock:
            job["dropped"] = True
            job["early"] = []
            live = self._live()
            if len(live) == 1:
                live[0]["grouped"] = False

    def unsaid(self):
        """The client ids of the answers that are in and not said yet."""
        with self.lock:
            return [client_id(job) for job in self._live() if job["done"].is_set() and client_id(job) and answer_of(job)]

    def take_covered(self):
        """The jobs whose answer a newer one took the place of, taken off the list."""
        with self.lock:
            covered = [job for job in self.jobs if job.get("covered") and job["done"].is_set()]
            self.jobs = [job for job in self.jobs if job not in covered]
        return covered

    def finish(self, job):
        with self.lock:
            job["finished"] = self.clock()
            self.last = max(self.last, job["finished"])
            for each in self.jobs:
                if each.get("held") is job and not each["dropped"]:
                    each["dropped"] = each["covered"] = True
        job["done"].set()
        job["stirred"].set()

    def _wait_stir(self, job, seconds):
        job["stirred"].wait(max(seconds, 0.0))
        job["stirred"].clear()

    def settle(self, job, wait, grace):
        """True once job is done within wait. False when wait runs out, or as soon as a first
        line of it has waited grace without the job finishing: that line is then said at once
        instead of after the whole wait."""
        deadline = time.monotonic() + wait
        while not job["done"].is_set():
            left = max(deadline, job.get("expect") or 0.0) - time.monotonic()
            if left <= 0:
                return False
            with self.lock:
                stirred = bool(job["early"])
            if stirred:
                return job["done"].wait(min(grace, left))
            self._wait_stir(job, left)
        return True

    def pull_early(self, job, wait):
        """The next first line of a lone job, waiting up to wait seconds for one to come. None
        when none came, a tool started after the last one and none followed within work_grace_s,
        the job finished with none left, or it was dropped or joined a burst."""
        deadline = time.monotonic() + wait
        while True:
            with self.lock:
                if job["dropped"] or job.get("grouped"):
                    return None
                if job["early"]:
                    return job["early"].pop(0)
                until = deadline if job["working"] is None else min(deadline, job["working"] + self.work_grace_s)
            left = until - time.monotonic()
            if job["done"].is_set() or left <= 0:
                return None
            self._wait_stir(job, left)

    def alone(self, job):
        with self.lock:
            return self._live() == [job]

    def forget(self, job):
        with self.lock:
            if job in self.jobs:
                self.jobs.remove(job)

    def take_early(self):
        """[(job, lines)]: the first lines of a lone job still thinking. A job in a burst of
        more than one says none; its lines go with its answer instead."""
        with self.lock:
            live = self._live()
            if len(live) != 1 or live[0]["done"].is_set() or not live[0]["early"] or live[0].get("grouped"):
                return []
            job = live[0]
            early, job["early"] = job["early"], []
            return [(job, early)]

    def drop(self, job):
        """He cut the reply off with the name: nothing more of this job is said, not the lines
        queued behind the cut and not what it writes after it."""
        with self.lock:
            job["dropped"] = True
            job["early"] = []

    def drop_early(self, job):
        """Drops the first lines waiting their turn: he cut the reply off with the name, and
        what was queued behind the cut is never said. Lines written after the cut still count."""
        with self.lock:
            job["early"] = []

    def keep(self, jobs):
        """Puts back a lone job whose first line he cut off with the name, so its answer is not
        lost: what he says next joins it, and one reply covers both."""
        with self.lock:
            back = [job for job in jobs if not job["dropped"] and job not in self.jobs]
            self.jobs = back + self.jobs

    def _in(self, now):
        """The jobs whose answers are in and make up the burst, or []: all of them once every
        job is in, else those that are in once nothing started or landed for straggle_s."""
        live = self._live()
        out = [job for job in live if job["done"].is_set()]
        if not out or (len(out) < len(live) and now - self.last < self.straggle_s):
            return []
        return out

    def _ready(self):
        """Call with the lock held: the jobs to say now. A lone one the moment it is in, a burst once he
        has been quiet for quiet_s after its newest turn."""
        self.jobs = [job for job in self.jobs if job.get("covered") or not (job["dropped"] and job["done"].is_set())]
        live, now = self._live(), self.clock()
        if len(live) == 1:
            return live if live[0]["done"].is_set() else []
        return self._in(now) if now - self.last >= self.quiet_s else []

    def take(self, whole=False):
        """(jobs, parts) to speak now, taken off the list; ([], None) when none is ready. A lone job comes
        with parts None and says its own lines; a burst comes with its plan(), newest first. whole says
        every answer in full, however long they are together."""
        with self.lock:
            jobs = self._ready()
            for job in jobs:
                self.jobs.remove(job)
        return jobs, plan(jobs, whole) if len(jobs) > 1 else None

    def has_speech(self):
        """Whether the main loop has something to say now."""
        with self.lock:
            live = self._live()
            return bool(self._ready()) or (len(live) == 1 and bool(live[0]["early"]) and not live[0].get("grouped"))

    def thinking(self):
        with self.lock:
            return sum(1 for job in self._live() if not job["done"].is_set())

    def size(self):
        with self.lock:
            return len(self._live())

    def drop_all(self):
        """Every job, dropped: nothing more of them is said."""
        with self.lock:
            dropped = [job for job in self.jobs if not job["dropped"]]
            for job in dropped:
                job["dropped"] = True
                job["early"] = []
            return dropped


def client_id(job):
    return (job["tl"].info.get("client_id") or "") if job["tl"] is not None else ""


def answer_of(job, intro=True):
    """Everything a job has to say that was not said yet: first lines left, then the answer. Without intro,
    the line that only said it was starting is left out, since by now it is done."""
    opened = "" if intro or job["tl"] is None else job["tl"].info.get("intro")
    return cues.join(w for w in list(job["early"]) + [job["words"]] if w and w.strip() and w != opened).strip()


STOPS = re.compile(r"[.!?][\"')\]\u201d\u2019]*(?=\s)|[\u3002\uff01\uff1f]+[\u300d\u300f\u201d\u2019)]*")


def stop_in(text, room):
    """Where the last sentence that fits in room characters ends, Japanese ones included, or 0."""
    return max((found.end() for found in STOPS.finditer(text) if found.end() <= room), default=0)


def lines_of(reply):
    """A reply as its sentences, or as one line when splitting would lose words: "42. Yes." is no list."""
    lines = sentences.split(reply)
    return lines if lines and sentences.key(" ".join(lines)) == sentences.key(reply) else [reply]


def opening(reply, room):
    """(lines, whether that is all of it): the sentences of a reply that fit in room characters, at least
    one, and the question it ends on when the cut would have left that out. A Japanese paragraph without
    spaces is one line, so a first line longer than the room is cut at the last stop inside it."""
    lines = lines_of(reply)
    end = stop_in(lines[0], room) if len(lines[0]) > room else 0
    if end and lines[0][end:].strip():
        return [str(lines[0][:end]).strip()], False
    size, fits = 0, 0
    for line in lines:
        size += len(line) + 1
        if fits and size > room:
            break
        fits += 1
    kept = lines[:fits]
    if fits < len(lines) and lines[-1].rstrip("\"')]\u201d\u2019\u300d\u300f").endswith(("?", "\uff1f")):
        kept.append(lines[-1])
    return kept, len(kept) == len(lines)


def plan(jobs, whole=False):
    """What to say for a burst, newest answer first: [{"job", "lines", "all", "same"}]. Every line is the
    reply's own. The newest answer is whole, earlier ones as far as EARLIER_CHARS goes, or whole with whole.
    "same" holds the jobs whose answer is word for word this one, and a job with no lines is left to the chat."""
    parts, room = [], EARLIER_CHARS
    for job in reversed(jobs):
        words = answer_of(job, intro=False)
        if not words:
            continue
        twin = next((part for part in parts if part["words"] == words), None)
        if twin is not None:
            twin["same"].append(job)
            continue
        if not parts or whole:
            lines, every = lines_of(words), True
        elif room > 0:
            lines, every = opening(words, room)
            room -= sum(len(line) + 1 for line in lines)
        else:
            lines, every = [], False
        parts.append({"job": job, "words": words, "lines": lines, "all": every, "same": []})
    return parts
