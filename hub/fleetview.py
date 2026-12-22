import json
import os
import time
import urllib.error
import urllib.request

from . import fleet, owner

DEFAULT_URL = "http://127.0.0.1:8790"
ACTIONS = ("wake", "shutdown", "reboot")
NO_REPORT = "no phone report yet, the phone has not checked in with the fleet viewer"
LOW_BATTERY = 15
HOT_BATTERY_C = 42
STALE_LOCATION_S = 30 * 60
DND = {"off": "off", "priority": "priority only", "alarms": "alarms only", "none": "total silence"}


def fleet_url():
    return os.environ.get("DIABLO_FLEET_URL", DEFAULT_URL).rstrip("/")


def fmt_age(seconds):
    if seconds is None:
        return "unknown age"
    seconds = max(0, int(seconds))
    if seconds < 60:
        return f"{seconds} s"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} min"
    hours = minutes // 60
    if hours < 24:
        rest = minutes % 60
        return f"{hours} h {rest} min" if rest else f"{hours} h"
    days = hours // 24
    rest = hours % 24
    return f"{days} d {rest} h" if rest else f"{days} d"


def _epoch(value):
    try:
        stamp = float(value)
    except (TypeError, ValueError):
        return None
    if stamp > 1e12:
        stamp /= 1000.0
    return stamp


def _gb(mb):
    try:
        return f"{float(mb) / 1024:.1f} GB"
    except (TypeError, ValueError):
        return None


def _num(value):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if number == number and abs(number) != float("inf") else None


def battery_part(battery):
    level = _num(battery.get("level"))
    if level is None:
        return None
    text = f"battery {battery['level']}%"
    if battery.get("charging"):
        text += ", charging"
    elif battery.get("charging") is False and level <= LOW_BATTERY:
        text += ", low"
    temp = _num(battery.get("temp_c"))
    if temp is not None and temp >= HOT_BATTERY_C:
        text += f", hot at {temp:.0f} °C"
    return text


def diagnostics(report, now):
    parts = []
    battery = report.get("battery") or {}
    bits = []
    if _num(battery.get("temp_c")) is not None:
        bits.append(f"{_num(battery['temp_c']):.1f} °C")
    for key in ("health", "status"):
        if battery.get(key):
            bits.append(f"{key} {battery[key]}")
    if battery.get("plugged"):
        bits.append(f"plugged in by {battery['plugged']}")
    if bits:
        parts.append("battery " + ", ".join(str(b) for b in bits))
    net = report.get("network") or {}
    bits = []
    if _num(net.get("signal")) is not None:
        bits.append(f"signal {int(_num(net['signal']))} of 4")
    if _num(net.get("rssi_dbm")) is not None:
        bits.append(f"{_num(net['rssi_dbm']):.0f} dBm")
    if net.get("metered") is not None:
        bits.append("metered" if net.get("metered") else "not metered")
    if bits:
        parts.append(f"{net.get('type') or 'network'} " + ", ".join(bits))
    storage = report.get("storage") or {}
    free = _gb(storage.get("free_mb"))
    if free:
        total = _gb(storage.get("total_mb"))
        parts.append(f"storage {free} free" + (f" of {total}" if total else ""))
    memory = report.get("memory") or {}
    free = _gb(memory.get("free_mb"))
    if free:
        total = _gb(memory.get("total_mb"))
        parts.append(f"memory {free} free" + (f" of {total}" if total else "") + (", running low" if memory.get("low") else ""))
    if report.get("dnd"):
        parts.append("do not disturb " + DND.get(str(report["dnd"]), str(report["dnd"])))
    devices = [d for d in report.get("bluetooth") or [] if isinstance(d, dict) and d.get("name")]
    if devices:
        parts.append("Bluetooth " + ", ".join(f"{d['name']} ({d.get('kind') or 'other'})" for d in devices[:6]))
    elif isinstance(report.get("bluetooth"), list):
        parts.append("no Bluetooth devices connected")
    info = report.get("device_info") or {}
    app = report.get("app") or {}
    bits = []
    if info.get("android"):
        bits.append(f"Android {info['android']}")
    version = app.get("version") or info.get("app") or info.get("app_version")
    if version:
        bits.append(f"Diablo app {version}")
    if bits:
        parts.append(", ".join(bits))
    if "last_health_sync" in app:
        synced = _epoch(app.get("last_health_sync"))
        line = f"health data last synced {fmt_age(now - synced)} ago" if synced else "health data never synced"
        if _num(app.get("health_kinds")) is not None:
            line += f", {int(_num(app['health_kinds']))} kinds shared"
        parts.append(line)
    if app.get("location"):
        parts.append({"none": "location not allowed", "while_using": "location allowed while the app is open",
                      "always": "location allowed all the time"}.get(str(app["location"]), f"location {app['location']}"))
    return ("Diagnostics: " + "; ".join(parts) + ".") if parts else "Diagnostics: the phone sent none."


def phone_summary(payload, now=None, detail=False):
    if not isinstance(payload, dict) or not isinstance(payload.get("report"), dict):
        return NO_REPORT
    report = payload["report"]
    now = time.time() if now is None else now
    parts = []
    info = report.get("device_info") or {}
    device = report.get("device") or info.get("model") or "phone"
    age = payload.get("age")
    if age is None:
        stamp = _epoch(report.get("ts")) or _epoch(payload.get("received"))
        age = None if stamp is None else now - stamp
    parts.append(f"{device}, report {fmt_age(age)} old")
    battery = report.get("battery") or {}
    if battery.get("level") is not None:
        parts.append(battery_part(battery) or f"battery {battery['level']}%")
    location = report.get("location") or {}
    if location.get("lat") is not None and location.get("lon") is not None:
        place = location.get("place") or "unknown place"
        where = f"{place} ({float(location['lat']):.5f}, {float(location['lon']):.5f}"
        if location.get("accuracy_m") is not None:
            where += f", ±{float(location['accuracy_m']):.0f} m"
        where += ")"
        stamp = _epoch(location.get("ts"))
        if stamp is not None and now - stamp > STALE_LOCATION_S:
            parts.append(f"last known location {where}, from {fmt_age(now - stamp)} ago, so he may have moved since")
        else:
            if stamp is not None:
                where += f", {fmt_age(now - stamp)} old"
            parts.append("location " + where)
    else:
        parts.append("no location shared")
    clock = report.get("time") or {}
    if clock.get("local"):
        zone = f" {clock['tz']}" if clock.get("tz") else ""
        parts.append(f"local time {clock['local']}{zone}")
    net = report.get("network") or {}
    if net.get("type"):
        ssid = f" ({net['ssid']})" if net.get("ssid") else ""
        parts.append(f"network {net['type']}{ssid}")
    if report.get("screen_on") is not None:
        parts.append("screen on" if report.get("screen_on") else "screen off")
    storage = report.get("storage") or {}
    free = _gb(storage.get("free_mb"))
    if free:
        total = _gb(storage.get("total_mb"))
        parts.append(f"storage {free} free" + (f" of {total}" if total else ""))
    text = "; ".join(parts)
    return text + "\n" + diagnostics(report, now) if detail else text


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


HUB_URL = (os.environ.get("DIABLO_HUB_URL") or f"http://{os.environ.get('DIABLO_HUB_BIND') or '127.0.0.1'}:8755").rstrip("/")


def _stored_phone():
    from . import settings

    raw = settings.get("phone.report")
    received = float(settings.get("phone.received") or 0)
    if not raw:
        return None, 0.0
    return json.loads(raw), received


def ask_phone(wait=8):
    """Asks the phone for a new report over /api/events and waits a few seconds for it: (report, received),
    the last stored one when none came. A phone that has never reported gets a short wait, so a quick turn
    is not held for long."""
    report, received = _stored_phone()
    try:
        urllib.request.urlopen(urllib.request.Request(HUB_URL + "/api/phone/request", data=b""), timeout=5).read()
    except OSError:
        pass
    deadline = time.time() + (wait if report is not None else 3)
    while time.time() < deadline:
        time.sleep(0.5)
        newer, at = _stored_phone()
        if at > received:
            return newer, at
    return report, received


def phone_status(fresh=False, detail=False):
    """The phone posts its reports to the hub; fresh asks it for a new one first."""
    report, received = ask_phone() if fresh else _stored_phone()
    if report is None:
        text = "the phone has not reported to the hub yet"
    else:
        text = phone_summary({"report": report, "received": received, "age": round(time.time() - received, 1)}, detail=detail)
    trip = _trip_line()
    return f"{text}\n{trip}" if trip else text


def _trip_line():
    """The running trip's line from hub/modules/phone.py, or None; a missing database is no trip."""
    from .modules import phone

    try:
        return phone.fresh_trip_line()
    except Exception:
        return None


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
        "name": "phone_status",
        "description": "{owner}'s phone: location, battery, time, network, screen. fresh=true asks the phone for a new report and takes a few seconds; use it when he asks where he is right now. detail=true adds diagnostics: battery temperature and health, signal, storage, memory, do not disturb, Bluetooth devices, app version and when health data last synced.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "fresh": {"type": "boolean", "default": False},
                "detail": {"type": "boolean", "default": False},
            },
        },
    },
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


def phone_tool(arguments):
    return phone_status(bool(arguments.get("fresh", False)), bool(arguments.get("detail", False)))


def power_tool(arguments):
    return fleet_power(arguments.get("host", ""), arguments.get("action", ""))


def where_tool():
    return fleet_where()
