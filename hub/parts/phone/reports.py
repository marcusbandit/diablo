"""The last report his phone sent, as the core asks for it."""

import json

from ... import settings


def last():
    """The report as it came, or None."""
    try:
        report = json.loads(settings.get("phone.report") or "{}")
    except (ValueError, TypeError):
        return None
    return report if isinstance(report, dict) else None


def sender():
    """The id of the device that sent it, or an empty text."""
    return str(settings.get("phone.report_device") or "")
