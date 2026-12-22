"""Self-test: the last look over the fleet and the faults still open (hub/parts/selftest/selftest.py). Its panel rides
under the Machines panel; the self_test tool reads it or starts a run."""

import time

from ... import clock, owner
from . import selftest
from ...modules.common import ActFailed

ID = "selftest"
TITLE = "Self-test"
CACHES = ()
TOOLS = owner.fill_all([{
    "name": "self_test",
    "description": "The hub's self-test over every box: services, repeated errors in their logs, Claude logins on the T3 boxes, disk, memory, T3, CI on main and the phone app. Without run it lists the last run and the open faults; run true starts a run now, whose new faults reach {owner} in the app and get fix threads on their own; red CI is always fixed, without telling him.",
    "inputSchema": {"type": "object", "properties": {"run": {"type": "boolean"}}},
}])


def running(fix):
    try:
        return selftest.fix_running(fix)
    except Exception:
        return False


def summary(found=None, now=None):
    found = found or selftest.view()
    now = time.time() if now is None else now
    at = float((found["last"] or {}).get("at") or 0)
    if not at:
        head = "The self-test has not run yet."
    else:
        head = f"Last self-test {clock.fmt_age(now - at)} ago, {len(found['open'])} open."
    lines = [head]
    for item in found["open"]:
        fix = found["fixes"].get(item["key"]) or {}
        lines.append(f"- {item['what']}" + (f" (fix thread {fix['thread']} on {fix['env']})" if running(fix) else ""))
    return "\n".join(lines)


def call(name, arguments):
    if arguments.get("run"):
        return "Self-test running now; new faults land in his app." if selftest.request_run() else "The self-test loop is not running here."
    return summary()


def block(found=None, now=None):
    found = found or selftest.view()
    now = time.time() if now is None else now
    at = float((found["last"] or {}).get("at") or 0)
    items = []
    for item in found["open"]:
        fix = found["fixes"].get(item["key"]) or {}
        items.append({"title": item["what"], "trailing": "Fixing" if running(fix) else clock.fmt_age(now - float(item.get("first") or now))})
    return {"kind": "list", "title": "Self-test", "icon": "done" if not items else "alarm",
            "caption": f"Last run {clock.fmt_age(now - at)} ago" if at else "Not run yet",
            "empty": "Nothing wrong", "items": items, "module": ID}


def panel(section):
    return [block(), {"kind": "actions", "items": [{"label": "Run self-test", "act": {"module": ID, "action": "run"}}],
                      "module": ID}]


def act(action, args):
    if action != "run":
        raise ActFailed(f"no action {action}")
    if not selftest.request_run():
        raise ActFailed("The self-test loop is not running here.")
    return "Self-test running."
