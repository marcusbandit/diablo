"""What his phone last reported, in words, and asking it for a new report."""

import json
import os
import time
import urllib.request

from ... import clock, owner
from . import phone

NO_REPORT = "no phone report yet, the phone has not checked in with the fleet viewer"
LOW_BATTERY = 15
HOT_BATTERY_C = 42
STALE_LOCATION_S = 30 * 60
DND = {"off": "off", "priority": "priority only", "alarms": "alarms only", "none": "total silence"}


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
        synced = clock.epoch(app.get("last_health_sync"))
        line = f"health data last synced {clock.fmt_age(now - synced)} ago" if synced else "health data never synced"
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
        stamp = clock.epoch(report.get("ts")) or clock.epoch(payload.get("received"))
        age = None if stamp is None else now - stamp
    parts.append(f"{device}, report {clock.fmt_age(age)} old")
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
        stamp = clock.epoch(location.get("ts"))
        if stamp is not None and now - stamp > STALE_LOCATION_S:
            parts.append(f"last known location {where}, from {clock.fmt_age(now - stamp)} ago, so he may have moved since")
        else:
            if stamp is not None:
                where += f", {clock.fmt_age(now - stamp)} old"
            parts.append("location " + where)
    else:
        parts.append("no location shared")
    phone_clock = report.get("time") or {}
    if phone_clock.get("local"):
        zone = f" {phone_clock['tz']}" if phone_clock.get("tz") else ""
        parts.append(f"local time {phone_clock['local']}{zone}")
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


HUB_URL = (os.environ.get("DIABLO_HUB_URL") or f"http://{os.environ.get('DIABLO_HUB_BIND') or '127.0.0.1'}:8755").rstrip("/")


def _stored_phone():
    from ... import settings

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
    """The running trip's line, or None; a missing database is no trip."""
    try:
        return phone.fresh_trip_line()
    except Exception:
        return None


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
])


def phone_tool(arguments):
    return phone_status(bool(arguments.get("fresh", False)), bool(arguments.get("detail", False)))
