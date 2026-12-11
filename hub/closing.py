"""The hub is shutting down: long responses end on their own instead of being cancelled.

uvicorn waits `--timeout-graceful-shutdown` seconds (5 in the unit) for open responses after a
SIGTERM, then cancels the rest and logs an error. The event streams never end by themselves and the
standby's database snapshot takes about half a minute to send, so every restart used to end that
way. install() hooks SIGTERM and SIGINT ahead of uvicorn's own handler, so begin() runs the moment a
stop is asked for, and every stream wrapped in cut() ends cleanly at its next step.
"""

import asyncio
import logging
import signal
import threading

logger = logging.getLogger(__name__)

SIGNALS = (signal.SIGTERM, signal.SIGINT)
FLUSH_S = 0.2

_state = {"closing": False}
_waiters: set = set()


def closing():
    return _state["closing"]


def begin():
    """Start closing: every cut() stream ends at its next step. Safe to call more than once."""
    if _state["closing"]:
        return
    _state["closing"] = True
    logger.info("closing: ending %d open stream(s)", len(_waiters))
    for loop, future in list(_waiters):
        try:
            loop.call_soon_threadsafe(_finish, future)
        except RuntimeError:
            pass


def reset():
    """For tests: back to serving."""
    _state["closing"] = False


def _finish(future):
    if not future.done():
        future.set_result(None)


def install(loop=None):
    """Run begin() on SIGTERM and SIGINT, then hand the signal on to the handler already there.

    Call it from the startup hook: uvicorn has its handlers in place by then and restores the
    originals on exit, so this wrapper goes away with it.
    """
    if threading.current_thread() is not threading.main_thread():
        return False
    loop = loop or asyncio.get_running_loop()
    for sig in SIGNALS:
        previous = signal.getsignal(sig)
        if not callable(previous) or getattr(previous, "diablo_closing", False):
            continue

        def handler(signum, frame, previous=previous):
            try:
                loop.call_soon_threadsafe(begin)
            except RuntimeError:
                pass
            previous(signum, frame)

        handler.diablo_closing = True
        signal.signal(sig, handler)
    return True


async def cut(stream):
    """Yield from stream until the hub starts closing, then end, so the response completes."""
    iterator = stream.__aiter__()
    loop = asyncio.get_running_loop()
    closed = loop.create_future()
    entry = (loop, closed)
    _waiters.add(entry)
    step = None
    deadline = None
    try:
        while True:
            step = asyncio.ensure_future(iterator.__anext__())
            if not _state["closing"]:
                await asyncio.wait({step, closed}, return_when=asyncio.FIRST_COMPLETED)
            if _state["closing"]:
                # Items already on their way, such as the restarting event, still go out, for
                # FLUSH_S at most so a stream that never pauses still ends.
                if deadline is None:
                    deadline = loop.time() + FLUSH_S
                left = deadline - loop.time()
                if left > 0:
                    await asyncio.wait({step}, timeout=left)
            if not step.done():
                return
            if step.cancelled():
                return
            error = step.exception()
            if isinstance(error, StopAsyncIteration):
                return
            if error is not None:
                raise error
            yield step.result()
    finally:
        _waiters.discard(entry)
        if not closed.done():
            closed.cancel()
        if step is not None and not step.done():
            step.cancel()
            await asyncio.wait({step})
        if step is not None and step.done() and not step.cancelled():
            step.exception()
        aclose = getattr(iterator, "aclose", None)
        if aclose is not None:
            await aclose()
