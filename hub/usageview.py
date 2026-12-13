"""What the numbers in GET /v1/usage?days= mean, worked out once for every client.

usage.report() counts; this decides. Each service gets `shown` over the days asked for, and the
report gets `total` and `chart`. A client draws them as they come and never works out for itself
whether a cost counts, what a flat plan is worth or what is left of a limit.

cost_state says how far a cost can be trusted: `exact`, `at least` (some calls went through
without a price), `unknown` (it cost something nobody told us), `plan` (a flat subscription) or
`credits` (plan credits, which are not money). Only the first three are money and count in a total.
"""

import datetime

MONEY = ("exact", "at least", "unknown")
CALL_WORDS = {"claude": "turn", "groq": "clip", "cartesia": "line", "fish": "line"}
PAID_UNITS = ("usd", "percent", "characters")
CENT = 0.005
NEARLY = 0.2
SLACK_S = 90


def _provider_periods(service):
    """(value, start) of each figure the provider gives for a period, start in unix time. OpenRouter
    counts in UTC, the Fireworks bill is asked for in the hub's own time."""
    found, read = service.get("provider") or {}, service.get("checked")
    if service["cost_kind"] != "provider" or not read:
        return []
    zone = datetime.timezone.utc if service["id"] == "openrouter" else None
    moment = datetime.datetime.fromtimestamp(float(read), zone)
    day = moment.replace(hour=0, minute=0, second=0, microsecond=0)
    starts = {"today": day, "week": day - datetime.timedelta(days=day.weekday()), "month": day.replace(day=1)}
    return [(float(found[name]), start.timestamp()) for name, start in starts.items()
            if isinstance(found.get(name), (int, float))]


def cost_of(service, start):
    """(cost, state) of a service since start. A call the hub could not price is filled in from the
    provider's own figures: one for the same span settles it, one for a part of it is the least it was."""
    if service["cost_kind"] == "api value":
        return None, "plan"
    if service["cost_kind"] == "credits":
        return None, "credits"
    span = service["window"]
    ours, went = span["cost"], span["calls"] - span["failed"]
    if ours is not None and not span["unpriced"]:
        return ours, "exact"
    periods = _provider_periods(service)
    whole = [value for value, begins in periods if abs(begins - start) <= SLACK_S]
    if whole:
        return round(max(ours or 0.0, *whole), 6), "exact"
    least = max([ours or 0.0] + [value for value, begins in periods if begins > start])
    if least > 0:
        return round(least, 6), "at least"
    if went > 0:
        return None, "unknown"
    missing = service["cost_kind"] == "provider" and service["error"] and not periods
    if missing or any(value > 0 for value, begins in periods if begins < start):
        return None, "unknown"
    return 0.0, "exact"


def limits_of(service, now):
    """What is left of each limit, as a share and, where it is an amount, as that amount. even is the
    share that would be left had it been used evenly since the period began. A service refusing calls
    for want of credit has none left, whatever our own count says."""
    out = []
    for limit in service["limits"]:
        if not limit["max"]:
            continue
        paid = limit["unit"] in PAID_UNITS
        if not paid and not limit["used"]:
            continue
        empty = bool(service["out"]) and paid and limit["unit"] != "percent"
        left = 0.0 if empty else max(0.0, min(1.0, 1 - float(limit["fraction"] or 0)))
        amount = None
        if limit["unit"] != "percent":
            amount = 0.0 if empty else round(max(0.0, float(limit["max"]) - float(limit["used"] or 0)), 4)
        starts, resets = limit["starts_at"], limit["resets_at"]
        even = None
        if starts and resets and resets > starts:
            even = round(max(0.0, min(1.0, (resets - now) / (resets - starts))), 4)
        label = limit["label"]
        out.append({"label": label[:-5] if label.lower().endswith(" used") else label, "left": round(left, 4),
                    "amount": amount, "unit": limit["unit"], "resets_at": resets, "starts_at": starts, "even": even,
                    "renews": limit["renews"],
                    "state": "out" if left <= 0 else "near" if left <= NEARLY and not limit["renews"] else "ok"})
    return out


def _balance(service, limits):
    found = service["balance"]
    if not found or any(limit["amount"] is not None and limit["unit"] == found["unit"] for limit in limits):
        return None
    return {"amount": 0.0 if service["out"] else max(0.0, float(found["value"])), "unit": found["unit"]}


def models_of(rows, cost, state, calls):
    """Each model's share of the service. What the models do not explain goes to the one model without
    a price when there is only one, else to a row of its own with no model."""
    money = state in MONEY
    out = []
    for row in rows:
        known = row["cost"] if money else None
        missing = bool(row["unpriced"]) if money else False
        if money and known is None and not missing:
            known = 0.0
        out.append({"model": row["model"], "calls": row["calls"], "tokens": row["tokens"], "cost": known,
                    "cost_state": state if not money else "exact" if not missing else "at least" if known else "unknown"})
    if money and cost is not None:
        rest = cost - sum(row["cost"] or 0 for row in out)
        short = [row for row in out if row["cost_state"] != "exact"]
        if rest > 0 and len(short) == 1 and sum(row["calls"] for row in out) >= calls:
            short[0].update(cost=round((short[0]["cost"] or 0) + rest, 6), cost_state="at least")
        elif rest >= CENT:
            out.append({"model": None, "calls": 0, "tokens": 0, "cost": round(rest, 6), "cost_state": "exact"})
    return sorted(out, key=lambda row: (-(row["cost"] or 0), -row["tokens"], -row["calls"]))


def shown(service, rows, start, now, hourly):
    """What a client shows for one service over the days asked for."""
    span = service["window"]
    cost, state = cost_of(service, start)
    limits = limits_of(service, now)
    placed = sum(slot["cost"] or 0 for slot in service["hours" if hourly else "history"]) if state in MONEY else 0
    gap = (cost or 0) - placed
    on = service["status"] != "off"
    return {
        "active": on and bool(span["calls"] or cost or state == "unknown" or limits or service["error"]
                              or service["status"] == "out" or service["plan_month"]),
        "counts": state in MONEY,
        "cost": cost,
        "cost_state": state,
        "plan_month": service["plan_month"] if state == "plan" else None,
        "tokens": span["tokens_in"] + span["tokens_out"],
        "calls": span["calls"],
        "call_word": CALL_WORDS.get(service["id"], "call"),
        "unplaced": round(gap, 6) if gap >= CENT else 0.0,
        "limits": limits,
        "balance": _balance(service, limits),
        "models": models_of(rows, cost, state, span["calls"]),
    }


def total(services):
    """The sum over the services in use. A flat plan is its own figure beside the cost, never in it."""
    views = [service["shown"] for service in services if service["shown"]["active"]]
    money = [view for view in views if view["counts"]]
    known = [view["cost"] for view in money if view["cost"] is not None]
    plans = [view["plan_month"] for view in views if view["cost_state"] == "plan"]
    sure = all(view["cost_state"] == "exact" for view in money)
    return {
        "cost": round(sum(known), 6) if known or not money else None,
        "cost_state": "exact" if sure else "at least" if sum(known) > 0 else "unknown",
        "plan_month": round(sum(plan for plan in plans if plan), 2) if any(plans) else None,
        "plan_unknown": any(plan is None for plan in plans),
        "tokens": sum(view["tokens"] for view in views),
        "calls": sum(view["calls"] for view in views),
    }


def chart(services, hourly, start, end):
    """What each hour of today, or each day, used by service: never a running total. Only what was
    used is there, and unpriced names the services with a call in it that has no known cost."""
    using = [service for service in services if service["shown"]["active"]]
    key = "hours" if hourly else "history"
    points = []
    for n in range(max((len(service[key]) for service in using), default=0)):
        point = {"at": 0.0, "cost": {}, "tokens": {}, "unpriced": []}
        for service in using:
            slot = service[key][n]
            point["at"] = slot["at"] if hourly else datetime.datetime.fromisoformat(slot["day"]).timestamp()
            if slot["tokens"] > 0:
                point["tokens"][service["id"]] = slot["tokens"]
            if not service["shown"]["counts"]:
                continue
            if (slot["cost"] or 0) > 0:
                point["cost"][service["id"]] = slot["cost"]
            if slot["unpriced"]:
                point["unpriced"].append(service["id"])
        points.append(point)
    return {"step": "hour" if hourly else "day", "start": start, "end": end, "points": points,
            "unplaced": round(sum(service["shown"]["unplaced"] for service in using), 6)}
