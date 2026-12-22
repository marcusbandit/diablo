"""What money of another country is worth in kroner, for his caps: the daily rates of the European Central Bank."""

import logging
import re
import time

import httpx

log = logging.getLogger(__name__)

WHERE = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
FRESH_S, OLD_S = 12 * 3600, 5 * 86400
MARGIN = 1.03
_held = {"at": 0.0, "rates": {}}


def rates(now=None, get=None):
    """How much of each currency a euro buys. Empty when there is nothing recent."""
    now = time.time() if now is None else now
    if now - _held["at"] > FRESH_S:
        try:
            answer = (get or httpx.get)(WHERE, timeout=10)
            answer.raise_for_status()
            found = {code: float(rate) for code, rate in re.findall(r"currency=['\"]([A-Z]{3})['\"] rate=['\"]([\d.]+)['\"]", answer.text)}
            if found.get("DKK"):
                _held.update(at=now, rates=found)
        except (httpx.HTTPError, ValueError) as error:
            log.info("no exchange rates: %s", error)
    return _held["rates"] if now - _held["at"] < OLD_S else {}


def in_ore(total, currency):
    """An amount in øre with what a card adds for the exchange, or None when the rate is not known."""
    if currency == "DKK":
        return total
    known = {"EUR": 1.0, **rates()}
    if not known.get("DKK") or not known.get(currency):
        return None
    return round(total / known[currency] * known["DKK"] * MARGIN)
