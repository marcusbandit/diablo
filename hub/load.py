"""How busy the hub's box is, for GET /v1/load: cheap, with no turn and no model call.

A daemon thread samples the box every SAMPLE_S from /proc (load, pressure, memory, swap, every
process and the ones the hub started) and the hub's own counters (turns, warm sessions, watched
T3 threads, restarts). The request only copies that sample, so it answers while the box is busy.

The same thread watches the event loop: a task on the loop beats every BEAT_S, and when no beat
has come for STALL_S the thread logs the loop's stack once per stall, which names whatever blocked
it. The worst lag in the last minute goes into the snapshot.

The level, calm, busy or overloaded, is judged here so every client reads one verdict. The
thresholds come from the Pi 4 the hub runs on (4 cores, 3.7 GB, 1.9 GB swap), measured on
2026-12-09: quiet with three claude processes it sat at load 1.2 to 1.6, cpu pressure 1 to 5 %,
2.2 GB available and health answers in 5 to 20 ms; with every core spinning (load 4.7, cpu
pressure 54 %) health still answered in 6 to 250 ms. What slowed it was the SD card: with io
pressure at 38 to 60 % and load 6 to 9, health took 1.2 to 2.2 s. So the overloaded marks sit
past the CPU, at io pressure 40 %, and on memory, where each claude process takes about 170 MB.
"""

import asyncio
import collections
import json
import logging
import os
import sys
import threading
import time
import traceback
from pathlib import Path

logger = logging.getLogger(__name__)

SAMPLE_S = 10.0
BEAT_S = 0.25
STALL_S = 2.0
LAG_WINDOW_S = 60.0
RESTARTS_TAIL = 65536
DAY_S = 24 * 3600
PAGE = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096

BUSY = {"cpu_pressure": 40.0, "load_per_core": 1.5, "available_mb": 600, "memory_pressure": 1.0,
        "io_pressure": 10.0, "swap_rate": 50.0, "lag_ms": 500, "turns": 3}
OVERLOADED = {"cpu_pressure": 80.0, "load_per_core": 3.0, "available_mb": 250, "memory_pressure": 10.0,
              "io_pressure": 40.0, "swap_rate": 500.0, "lag_ms": 2000}

_state = {"sample": {}, "beat": time.monotonic(), "lags": collections.deque(maxlen=int(LAG_WINDOW_S / BEAT_S) + 8), "stalled": False, "started": time.time(),
          "thread": None, "loop_thread": None, "pool": {}}
_lock = threading.Lock()


def read(path, default=""):
    try:
        return Path(path).read_text()
    except OSError:
        return default


def pressure(text):
    """{"some": avg10, "full": avg10} from a /proc/pressure file."""
    out = {}
    for line in text.splitlines():
        kind, _, rest = line.partition(" ")
        for part in rest.split():
            key, _, value = part.partition("=")
            if key == "avg10":
                try:
                    out[kind] = float(value)
                except ValueError:
                    pass
    return out


def meminfo(text):
    out = {}
    for line in text.splitlines():
        key, _, rest = line.partition(":")
        bits = rest.split()
        if bits:
            try:
                out[key] = int(bits[0]) // 1024
            except ValueError:
                pass
    return out


def vmstat(text):
    out = {}
    for line in text.splitlines():
        key, _, value = line.partition(" ")
        if key in ("pswpin", "pswpout"):
            try:
                out[key] = int(value)
            except ValueError:
                pass
    return out


def processes(proc="/proc"):
    """Every process as {pid: (ppid, comm, rss_mb)}."""
    out = {}
    try:
        names = os.listdir(proc)
    except OSError:
        return out
    for name in names:
        if not name.isdigit():
            continue
        stat = read(f"{proc}/{name}/stat")
        if not stat:
            continue
        head, _, tail = stat.rpartition(")")
        comm = head.partition("(")[2]
        fields = tail.split()
        try:
            ppid = int(fields[1])
            rss = int(fields[21]) * PAGE / (1024 * 1024)
        except (IndexError, ValueError):
            continue
        out[int(name)] = (ppid, comm, rss)
    return out


def descendants(table, root):
    children = {}
    for pid, (ppid, _, _) in table.items():
        children.setdefault(ppid, []).append(pid)
    found, todo = [], list(children.get(root, []))
    while todo:
        pid = todo.pop()
        found.append(pid)
        todo.extend(children.get(pid, []))
    return found


def is_mcp(pid, proc="/proc"):
    line = read(f"{proc}/{pid}/cmdline").replace("\0", " ")
    return "mcp_server" in line or "mcp-server" in line or " mcp " in f" {line} "


def started_by_hub(table, root=None, proc="/proc"):
    root = os.getpid() if root is None else root
    mine = descendants(table, root)
    claude = [pid for pid in mine if table[pid][1] == "claude"]
    return {"processes": len(mine), "memory_mb": round(sum(table[pid][2] for pid in mine)),
            "claude": len(claude), "mcp": sum(1 for pid in mine if is_mcp(pid, proc))}


def restarts(path, now=None):
    """Restarts of the last day from restarts.jsonl, and the newest one."""
    now = time.time() if now is None else now
    try:
        with open(path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            handle.seek(max(0, size - RESTARTS_TAIL))
            text = handle.read().decode("utf-8", "replace")
    except OSError:
        return {"day": 0, "last_at": None, "last_reason": ""}
    rows = []
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("outcome") == "restarting":
            rows.append(row)
    stamps = []
    for row in rows:
        try:
            stamps.append(float(row.get("ts") or 0))
        except (TypeError, ValueError):
            stamps.append(0.0)
    day = [stamp for stamp in stamps if now - stamp <= DAY_S]
    last = rows[-1] if rows else {}
    return {"day": len(day), "last_at": last.get("ts"), "last_reason": str(last.get("reason") or "")[:200]}


def hub_counts():
    from . import brains, busy, watchlist

    turns = list(busy.running.values())
    helpers = sum(1 for turn in turns if str(turn.get("step") or "").split(":")[0].split(" on ")[0].strip() in ("Task", "Agent"))
    lanes = sum(len(lanes.all()) for lanes in list(brains._lanes.values()))
    try:
        watched = len(watchlist.running())
    except Exception:
        watched = None
    return {"turns": len(turns), "sessions": len(brains._sessions) + lanes, "subagents": helpers, "watched_threads": watched}


def system(before=None, elapsed=None, proc="/proc"):
    mem = meminfo(read(f"{proc}/meminfo"))
    swaps = vmstat(read(f"{proc}/vmstat"))
    rate = None
    if before and elapsed:
        moved = sum(swaps.get(key, 0) - before.get(key, 0) for key in ("pswpin", "pswpout"))
        rate = round(max(0, moved) / elapsed, 1)
    try:
        load = [round(value, 2) for value in os.getloadavg()]
    except OSError:
        load = [0.0, 0.0, 0.0]
    cpu, memory, io = (pressure(read(f"{proc}/pressure/{kind}")) for kind in ("cpu", "memory", "io"))
    return {
        "cores": os.cpu_count() or 1,
        "load": load,
        "cpu_pressure": cpu.get("some"),
        "memory_total_mb": mem.get("MemTotal"),
        "memory_available_mb": mem.get("MemAvailable"),
        "memory_pressure": memory.get("full"),
        "swap_total_mb": mem.get("SwapTotal"),
        "swap_used_mb": (mem["SwapTotal"] - mem["SwapFree"]) if "SwapTotal" in mem and "SwapFree" in mem else None,
        "swap_rate": rate,
        "io_pressure": io.get("full"),
    }, swaps


def judge(box, hub, lag_ms):
    """("calm" | "busy" | "overloaded", [what tipped it])."""
    cores = max(1, int(box.get("cores") or 1))
    seen = {
        "cpu_pressure": box.get("cpu_pressure"),
        "load_per_core": (box.get("load") or [0])[0] / cores,
        "memory_pressure": box.get("memory_pressure"),
        "io_pressure": box.get("io_pressure"),
        "swap_rate": box.get("swap_rate"),
        "lag_ms": lag_ms,
        "turns": hub.get("turns"),
    }
    available = box.get("memory_available_mb")

    def over(marks):
        hits = [key for key, mark in marks.items() if seen.get(key) is not None and seen[key] >= mark]
        if available is not None and available <= marks["available_mb"]:
            hits.append("memory")
        return hits

    hits = over(OVERLOADED)
    if hits:
        return "overloaded", hits
    hits = over(BUSY)
    return ("busy", hits) if hits else ("calm", [])


def lag_ms(now=None):
    now = time.monotonic() if now is None else now
    with _lock:
        lags = [lag for at, lag in _state["lags"] if now - at <= LAG_WINDOW_S]
        stalled = now - _state["beat"]
    return round(max(lags + [max(0.0, stalled - BEAT_S)]) * 1000)


def sample(before=None, elapsed=None):
    from . import brains

    box, swaps = system(before, elapsed)
    table = processes()
    try:
        hub = hub_counts()
    except Exception:
        logger.exception("could not count the hub's work")
        hub = {}
    hub.update(started_by_hub(table))
    hub["box_processes"] = len(table)
    hub["restarts"] = restarts(brains.STATE / "restarts.jsonl")
    with _lock:
        _state["sample"] = {"box": box, "hub": hub, "sampled": time.time()}
    return swaps


def snapshot(now=None):
    """The newest sample with the live lag and the verdict on top."""
    from . import standby

    now = time.time() if now is None else now
    with _lock:
        taken = dict(_state["sample"])
        pool = dict(_state["pool"])
    box, hub = dict(taken.get("box") or {}), dict(taken.get("hub") or {})
    lag = lag_ms()
    level, why = judge(box, hub, lag)
    return {"at": now, "level": level, "why": why, "role": standby.role(),
            "up_s": round(now - _state["started"]), "sampled": taken.get("sampled"),
            "lag_ms": lag, "threads": pool, "hub": hub, "box": box}


def stack(ident):
    frame = sys._current_frames().get(ident)
    return "".join(traceback.format_stack(frame)) if frame is not None else "(no stack)"


def watch(stop):
    before, last = None, None
    while not stop.wait(0.5):
        now = time.monotonic()
        with _lock:
            quiet = now - _state["beat"]
            stalled = _state["stalled"]
        if quiet >= STALL_S and not stalled:
            with _lock:
                _state["stalled"] = True
            logger.warning("event loop stalled %.1f s, it is at:\n%s", quiet, stack(_state["loop_thread"]))
        if last is None or now - last >= SAMPLE_S:
            try:
                before = sample(before, now - last if last is not None else None)
            except Exception:
                logger.exception("could not sample the box")
            last = now


async def beat():
    loop_thread = threading.get_ident()
    with _lock:
        _state["loop_thread"] = loop_thread
    while True:
        started = time.monotonic()
        await asyncio.sleep(BEAT_S)
        now = time.monotonic()
        with _lock:
            if _state["stalled"]:
                logger.warning("event loop running again after %.1f s", now - _state["beat"])
            _state["stalled"] = False
            _state["beat"] = now
            _state["lags"].append((now, max(0.0, now - started - BEAT_S)))
            _state["pool"] = pool_use()


def pool_use():
    out = {}
    try:
        import anyio.to_thread

        limiter = anyio.to_thread.current_default_thread_limiter()
        out["requests"] = int(limiter.borrowed_tokens)
        out["requests_max"] = int(limiter.total_tokens)
    except Exception:
        pass
    executor = getattr(asyncio.get_running_loop(), "_default_executor", None)
    if executor is not None:
        out["background"] = len(getattr(executor, "_threads", ()))
        out["background_max"] = getattr(executor, "_max_workers", None)
        queue = getattr(executor, "_work_queue", None)
        out["background_waiting"] = queue.qsize() if queue is not None else None
    return out


def start():
    """Start the loop beat and the sampling thread once."""
    if _state["thread"] is not None:
        return
    _state["started"] = time.time()
    _state["beat"] = time.monotonic()
    asyncio.get_running_loop().create_task(beat())
    stop = threading.Event()
    thread = threading.Thread(target=watch, args=(stop,), name="hub-load", daemon=True)
    _state["thread"] = thread
    thread.start()
