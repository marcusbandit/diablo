"""The last report his phone sent, as the core and the other parts ask for it."""

import json

from ... import settings


def last():
    """The report as it came, or None."""
    try:
        report = json.loads(settings.get("phone.report") or "{}")
    except (ValueError, TypeError):
        return None
    return report if isinstance(report, dict) else None


def received():
    """When it came, or 0."""
    try:
        return float(settings.get("phone.received") or 0)
    except (TypeError, ValueError):
        return 0.0


def sender():
    """The id of the device that sent it, or an empty text."""
    return str(settings.get("phone.report_device") or "")
