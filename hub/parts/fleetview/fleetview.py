import json
import os
import urllib.error
import urllib.request

from ... import fleet, owner

DEFAULT_URL = "http://127.0.0.1:8790"
ACTIONS = ("wake", "shutdown", "reboot")


def fleet_url():
    return os.environ.get("DIABLO_FLEET_URL", DEFAULT_URL).rstrip("/")


def where_summary(seat, state):
    seat = seat if isinstance(seat, dict) else {}
    state = state if isinstance(state, dict) else {}
    at = seat.get("at") or "unknown"
    mode = seat.get("mode") or "unknown"
    reason = seat.get("reason")
    if seat.get("at") or seat.get("mode"):
        line = f"Diablo attends at {at} ({mode}" + (f", {reason})" if reason else ")")
    else:
        line = "The fleet viewer does not report where Diablo attends"
    devices = [d for d in state.get("devices") or [] if isinstance(d, dict)]
    rtt = state.get("rtt") or {}
    me = state.get("self") if isinstance(state.get("self"), dict) else {}
    named = fleet.by_role("desktop")
    desktop = next((d for d in devices if named and d.get("name") == named), None)
    if desktop is None and named and me.get("name") == named:
        desktop = {"name": named, "self": True}
    if named and desktop is None:
        line += f". {named} is not in the fleet list"
    elif named and desktop.get("self"):
        line += f". {named} is this very machine"
    elif named and desktop.get("online"):
        ms = rtt.get(named)
        line += f". {named} is reachable" + (f" ({float(ms):.0f} ms)" if ms is not None else "")
    elif named:
        line += f". {named} is down"
    peers = [d for d in devices if d.get("name") and not d.get("self") and d.get("name") != named]
    online = list(dict.fromkeys(d["name"] for d in peers if d.get("online")))
    offline = list(dict.fromkeys(d["name"] for d in peers if not d.get("online")))
    line += ". Online: " + (", ".join(online) if online else "nobody")
    if offline:
        line += "; offline: " + ", ".join(offline)
    return line + "."


def power_line(host, action, payload):
    payload = payload if isinstance(payload, dict) else {}
    detail = str(payload.get("detail") or "").strip()
    if payload.get("ok"):
        return f"{action} sent to {host}" + (f": {detail}" if detail else "")
    return f"{action} for {host} failed" + (f": {detail}" if detail else "")


def _request(path, body=None, timeout=8, parse_error=False):
    data = None if body is None else json.dumps(body).encode()
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(fleet_url() + path, data=data, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8") or "null")
    except urllib.error.HTTPError as error:
        if not parse_error:
            raise
        raw = error.read().decode("utf-8", errors="replace")
        try:
            return json.loads(raw)
        except ValueError:
            return {"ok": False, "detail": f"http {error.code}: {raw[:200]}"}


def fleet_power(host, action):
    host = str(host or "").strip()
    action = str(action or "").strip().lower()
    if not host:
        return "which host?"
    if action not in ACTIONS:
        return "action must be wake, shutdown or reboot"
    try:
        payload = _request("/api/power", {"host": host, "action": action}, timeout=30, parse_error=True)
    except (OSError, ValueError) as error:
        return f"the fleet viewer at {fleet_url()} did not answer: {error}"
    return power_line(host, action, payload)


def fleet_where():
    try:
        state = _request("/api/state")
        try:
            seat = _request("/api/seat")
        except urllib.error.HTTPError:
            seat = {}
    except (OSError, ValueError) as error:
        return f"the fleet viewer at {fleet_url()} did not answer: {error}"
    return where_summary(seat, state)


TOOLS = owner.fill_all([
    {
        "name": "fleet_power",
        "description": "Turn a fleet machine on or off. wake sends a wake-on-LAN packet, shutdown and reboot go over ssh."
        + (f" {fleet.by_role('desktop')} is his desktop." if fleet.by_role("desktop") else ""),
        "inputSchema": {
            "type": "object",
            "properties": {
                "host": {"type": "string"},
                "action": {"type": "string", "enum": ["wake", "shutdown", "reboot"]},
            },
            "required": ["host", "action"],
        },
    },
    {
        "name": "fleet_where",
        "description": "Where Diablo is attending right now and which machines are up.",
        "inputSchema": {"type": "object", "properties": {}},
    },
])


def power_tool(arguments):
    return fleet_power(arguments.get("host", ""), arguments.get("action", ""))


def where_tool():
    return fleet_where()
