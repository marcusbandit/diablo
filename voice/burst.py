"""Spoken turns in quick succession, answered in one go.

Marcus often says several things in a row. Each turn still goes to the hub on its own and
its reply lands in the chat, but the ears hold the spoken side: every turn started while an
earlier one is still thinking, or its answer is still unsaid, joins that turn's burst. Once
the newest turn is in and he has been quiet for QUIET_S, the answers are said newest first, each
in its own words and as its own reply (plan), so what he hears is what the chat holds. A burst of
one is spoken the moment it is in, as before, and only a lone turn says its first line while it works.

Diablo and Milim each have a burst of their own: a turn to one never joins, holds back or quiets a turn to
the other. Which of the two speaks next is the floor's to say (voice/floor.py).

When a newer turn answers the same thing, the hub names the older turns its answer takes the place of
(hub/followup.py). Those are held, not said, until the newer answer is in, and then never said (cover);
when the newer one fails they are said after all.
"""

import itertools
import logging
import re
import threading
import time

from hub import cues, personas, sentences

from . import floor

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
        self.last = {}
        self.floor = floor.Floor(clock)
        self.quiet_s = QUIET_S
        self.straggle_s = STRAGGLE_S
        self.work_grace_s = WORK_GRACE_S
        self._serial = itertools.count(1)

    def _live(self, who=None):
        return [job for job in self.jobs if not job["dropped"] and job.get("held") is None and not self._stale(job)
                and (who is None or whose(job) == who)]

    def _stale(self, job):
        return job.get("cut") is not None and job["done"].is_set() and self.clock() - max(job["cut"], job["finished"] or job["cut"]) > floor.RESUME_S

    def _stir(self, job, now):
        who = whose(job)
        self.last[who] = max(self.last.get(who, 0.0), now)

    def grouped(self, job):
        """Whether the job was ever beside another one to the same persona: its first lines go with its answer."""
        return any(whose(each) == whose(job) for each in job["beside"])

    def start(self, work, tl, said, run=True):
        """work(say) runs the hub call; each line it hands to say is a first line, spoken
        ahead of the answer only while the job is alone in its burst. say.working() says a tool
        has started: the reply being spoken ends once the lines in hand are said, and the lines
        written after the work make a reply of their own. say.expect(seconds) says a first line
        is on its way, so settle waits that long for it before the job goes to the background."""
        now = self.clock()
        job = {"done": threading.Event(), "words": "", "tl": tl, "said": said, "dropped": False, "early": [],
               "working": None, "held": None, "covered": False, "started": now, "finished": None, "beside": [],
               "cut": None, "rest": 0, "n": next(self._serial), "stirred": threading.Event()}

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
            for each in self._live():
                each["beside"].append(job)
                job["beside"].append(each)
            self.jobs.append(job)
            self._stir(job, now)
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
            if client_ids and self._live(whose(job)) == [job]:
                job["beside"] = []

    def fold(self, job):
        """This job's line is answered by the one before it: it has nothing to say, and the one left alone
        says its answer at once."""
        with self.lock:
            job["dropped"] = True
            job["early"] = []
            live = self._live(whose(job))
            if len(live) == 1:
                live[0]["beside"] = []

    def unsaid(self):
        """The client ids of the answers that are in and not said yet."""
        with self.lock:
            return [client_id(job) for job in self._live() if job["done"].is_set() and client_id(job) and answer_of(job)]

    def take_covered(self):
        """The jobs never to be said, taken off the list: a newer answer took their place, or they were cut
        off too long ago to pick up."""
        with self.lock:
            covered = [job for job in self.jobs if job.get("covered") and job["done"].is_set()
                       or self._stale(job) and not job["dropped"]]
            self.jobs = [job for job in self.jobs if job not in covered]
        return covered

    def finish(self, job):
        with self.lock:
            job["finished"] = self.clock()
            self._stir(job, job["finished"])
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

    def say_from(self, job, early):
        """The lines in hand, back on the job to be pulled one by one. Returns what marks this saying of it: once
        he cuts it off, a pull for this one gets nothing more."""
        with self.lock:
            job["early"][:0] = early
            job["saying"] = object()
            return job["saying"]

    def rest_in_hand(self, job, saying):
        """Puts the rest of a finished answer in hand, sentence by sentence. False when nothing is left to say."""
        with self.lock:
            if not job["done"].is_set() or job["dropped"] or job.get("saying") is not saying or self.grouped(job):
                return False
            rest, job["words"] = job["words"], ""
            job["early"].extend(sentences.split(rest) if rest and rest.strip() else [])
            return bool(job["early"])

    def pull_early(self, job, wait, saying=None):
        """The next first line of a lone job, waiting up to wait seconds for one to come. None
        when none came, a tool started after the last one and none followed within work_grace_s,
        the job finished with none left, or it was dropped or joined a burst."""
        deadline = time.monotonic() + wait
        while True:
            with self.lock:
                if job["dropped"] or self.grouped(job) or saying is not None and job.get("saying") is not saying:
                    return None
                if job["early"]:
                    job["rest"] = max(job["rest"] - 1, 0)
                    return job["early"].pop(0)
                until = deadline if job["working"] is None else min(deadline, job["working"] + self.work_grace_s)
            left = until - time.monotonic()
            if job["done"].is_set() or left <= 0:
                return None
            self._wait_stir(job, left)

    def alone(self, job):
        with self.lock:
            return self._live(whose(job)) == [job]

    def forget(self, job):
        with self.lock:
            if job in self.jobs:
                self.jobs.remove(job)

    def take_early(self):
        """[(job, lines)]: the first lines of a lone job still thinking, when its persona has the floor. A job
        in a burst of more than one says none, nor does a late one; its lines go with its answer instead."""
        with self.lock:
            who = self._up()
            job = self._opening(who) if who else None
            if job is None:
                return []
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

    def put_back(self, job, lines=None):
        """Back on the list, since he called the other one over it. lines are what he did not hear of it, said
        ahead of what it still writes; None when none of it was said."""
        with self.lock:
            if job["dropped"]:
                return
            job["saying"] = None
            if lines is not None:
                job["early"], job["cut"] = list(lines) + job["early"], self.clock()
                job["rest"] = len(job["early"])
            if job not in self.jobs:
                self.jobs.insert(0, job)

    def let_go(self, who):
        """He speaks to who again: their cut off answer is not picked up, since his new line takes over from
        it. What a job still working wrote after the cut is kept, as the hub may answer his new line in it.
        The jobs that leaves with nothing to say."""
        with self.lock:
            cut = [job for job in self._live(who) if job["cut"] is not None]
            for job in cut:
                if job["rest"] and job["tl"] is not None:
                    job["tl"].info["unread"] = True
                job["early"], job["cut"], job["rest"] = job["early"][job["rest"]:], None, 0
            over = [job for job in cut if job["done"].is_set()]
            for job in over:
                job["dropped"], job["early"] = True, []
            return over

    def late(self, job):
        return self.floor.late(whose(job), job["started"])

    def _in(self, live, who, now):
        """The jobs whose answers are in and make up the burst, or []: all of them once every
        job is in, else those that are in once nothing started or landed for straggle_s."""
        out = [job for job in live if job["done"].is_set()]
        if not out or (len(out) < len(live) and now - self.last.get(who, 0.0) < self.straggle_s):
            return []
        return out

    def _ready(self, who):
        """Call with the lock held: the jobs of who to say now. A lone one the moment it is in, a burst once he
        has been quiet for quiet_s after its newest turn."""
        self.jobs = [job for job in self.jobs if job.get("covered") or not (job["dropped"] and job["done"].is_set())]
        live, now = self._live(who), self.clock()
        if len(live) == 1:
            return live if live[0]["done"].is_set() else []
        return self._in(live, who, now) if now - self.last.get(who, 0.0) >= self.quiet_s else []

    def _opening(self, who):
        """The lone job of who with first lines to say while it works, or None."""
        live = self._live(who)
        if len(live) != 1 or live[0]["done"].is_set() or not live[0]["early"] or self.grouped(live[0]) \
                or self.late(live[0]):
            return None
        return live[0]

    def _speech(self, who):
        return bool(self._ready(who)) or self._opening(who) is not None

    def _up(self):
        """Call with the lock held: the persona to speak now, or None. The one he spoke to last goes first, and
        the other waits for that answer as long as the floor holds it."""
        able = [who for who in dict.fromkeys(whose(job) for job in self._live()) if self._speech(who)]
        if not able:
            return None
        who = self.floor.who if self.floor.who in able else able[0]
        if who != self.floor.who and self.floor.who and self._live(self.floor.who) and self.floor.held():
            return None
        return who if self.floor.free(who) else None

    def take(self, whole=False):
        """(jobs, parts) to speak now, taken off the list; ([], None) when none is ready. A lone job comes
        with parts None and says its own lines; a burst comes with its plan(), newest first. whole says
        every answer in full, however long they are together."""
        with self.lock:
            who = self._up()
            jobs = self._ready(who) if who else []
            for job in jobs:
                self.jobs.remove(job)
        return jobs, plan(jobs, whole) if len(jobs) > 1 else None

    def has_speech(self, who=None):
        """Whether the main loop has something to say now, or whether who has, floor or not."""
        with self.lock:
            return self._up() is not None if who is None else self._speech(who)

    def thinking(self, who=None):
        with self.lock:
            return sum(1 for job in self._live(who) if not job["done"].is_set())

    def size(self, who=None):
        with self.lock:
            return len(self._live(who))

    def drop_all(self, who=None, cut=False):
        """Every job, or every one of who, dropped: nothing more of them is said. With cut only those he cut off."""
        with self.lock:
            dropped = [job for job in self.jobs if not job["dropped"] and who in (None, whose(job))
                       and (not cut or job["cut"] is not None)]
            for job in dropped:
                job["dropped"] = True
                job["early"] = []
            return dropped


def whose(job):
    """Who answers the job: the persona its turn went to."""
    return personas.valid((getattr(job["tl"], "info", None) or {}).get("persona")) or personas.DIABLO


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
    one, and the last question it asks when the cut would have left that out. A Japanese paragraph without
    spaces is one line, so a first line longer than the room is cut at the last stop inside it."""
    lines = lines_of(reply)
    end = stop_in(lines[0], room) if len(lines[0]) > room else 0
    if end and lines[0][end:].strip():
        return [str(lines[0][:end]).strip(), *last_question(lines[1:])], False
    size, fits = 0, 0
    for line in lines:
        size += len(line) + 1
        if fits and size > room:
            break
        fits += 1
    kept = lines[:fits] + last_question(lines[fits:])
    return kept, len(kept) == len(lines)


def last_question(lines):
    """The last of these lines that asks something, in a list, or []."""
    return [line for line in lines if floor.is_question(line)][-1:]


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
