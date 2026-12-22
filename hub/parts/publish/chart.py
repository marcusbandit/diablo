"""A chart as a drawing that stands by itself, with the look the web app gives it (web/src/views/artifacts/Chart.tsx)."""

import json
import math
from html import escape

WIDE, HIGH, TOP, FLOOR, CHAR = 860, 400, 10, 28, 7.2
COLOURS = 8


def _number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None


def amount(value, unit=""):
    text = f"{value:,.4g}" if value and abs(value) < 0.1 else f"{value:,.2f}".rstrip("0").rstrip(".")
    return f"{text}{'' if unit[:1] in ('%', '°') else ' '}{unit}" if unit else text


def _tick(value):
    for size, sign in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(value) >= max(size, 1e4):
            return f"{amount(round(value / size, 1))}{sign}"
    return amount(value)


def axis(values, from_zero, steps=5):
    low, high = (min(values), max(values)) if values else (0, 1)
    if from_zero or 0 < low < high * 0.5:
        low = min(low, 0)
    if from_zero or (high < 0 and high > low * 0.5):
        high = max(high, 0)
    if low == high:
        room = abs(low) * 0.1 or 1
        low -= 0 if from_zero and low >= 0 else room
        high += room
    rough = (high - low) / steps
    power = 10 ** math.floor(math.log10(rough))
    step = power * next((each for each in (1, 2, 2.5, 5, 10) if each * power >= rough * 0.999), 10)
    return [float(f"{each * step:.12g}") for each in range(math.floor(low / step + 1e-9), math.ceil(high / step - 1e-9) + 1)]


def _colour(i):
    return f"var(--art-{i + 1})" if i < COLOURS else "var(--faint)"


def _key(names):
    return '<div class="key">' + "".join(f'<span><i style="background:{_colour(i)}"></i>{escape(name)}</span>' for i, name in enumerate(names)) + "</div>"


def _runs(values):
    run = []
    for i, value in enumerate(values + [None]):
        if value is not None:
            run.append(i)
        elif run:
            yield run
            run = []


def _plot(kind, labels, series, unit):
    count = len(labels)
    ticks = axis([value for _, values in series for value in values if value is not None], kind != "line")
    low, high = ticks[0], ticks[-1]
    left = max(len(_tick(each)) for each in ticks) * CHAR + 14
    inner, bottom = WIDE - left - 8, HIGH - FLOOR
    band = inner / count

    def x(i):
        return left + band * (i + 0.5) if kind == "bar" else left + inner / 2 if count == 1 else left + 6 + (inner - 12) * i / (count - 1)

    def y(value):
        return TOP + (high - value) / (high - low) * (bottom - TOP)

    def said(i, name, value):
        return f"<title>{escape(': '.join(part for part in (labels[i], name) if part))}: {escape(amount(value, unit))}</title>"

    zero = y(min(high, max(low, 0)))
    out = [f'<line x1="{left:.1f}" x2="{WIDE - 8}" y1="{y(t):.1f}" y2="{y(t):.1f}" class="{"base" if t == 0 else "grid"}"/>'
           f'<text x="{left - 8:.1f}" y="{y(t) + 4:.1f}" text-anchor="end">{escape(_tick(t))}</text>' for t in ticks]
    every = max(1, math.ceil(count / max(1, math.floor(inner / (min(16, max(map(len, labels))) * CHAR + 16)))))
    for i in range(0, count, every):
        anchor = "start" if kind != "bar" and i == 0 and count > 1 else "end" if kind != "bar" and i == count - 1 and count > 1 else "middle"
        text = labels[i] if len(labels[i]) <= 16 else f"{labels[i][:15]}…"
        out.append(f'<text x="{x(i):.1f}" y="{HIGH - 8}" text-anchor="{anchor}">{escape(text)}</text>')
    if kind == "bar":
        room = min(band * 0.76, 64 * len(series))
        gap = 2 if room / len(series) > 5 else 0
        wide = max(0.5, room / len(series) - gap)
        for si, (name, values) in enumerate(series):
            for i, value in enumerate(values):
                if value:
                    top = y(value)
                    out.append(f'<rect x="{x(i) - room / 2 + si * (wide + gap) + gap / 2:.2f}" y="{min(top, zero):.1f}" width="{wide:.2f}" height="{abs(top - zero):.1f}"'
                               f' rx="{min(3, wide / 2):.1f}" fill="{_colour(si)}">{said(i, name, value)}</rect>')
    else:
        for si, (name, values) in enumerate(series):
            for run in _runs(values):
                points = " ".join(f"{x(i):.1f},{y(values[i]):.1f}" for i in run)
                if kind == "area" and len(run) > 1:
                    out.append(f'<polygon points="{x(run[0]):.1f},{zero:.1f} {points} {x(run[-1]):.1f},{zero:.1f}" fill="{_colour(si)}" opacity="{0.16 if len(series) > 1 else 0.24}"/>')
                if len(run) > 1:
                    out.append(f'<polyline points="{points}" fill="none" stroke="{_colour(si)}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>')
                out += [f'<circle cx="{x(i):.1f}" cy="{y(values[i]):.1f}" r="{3 if count <= 60 or len(run) == 1 else 1.2}" fill="{_colour(si)}">{said(i, name, values[i])}</circle>' for i in run]
    names = [name or str(i + 1) for i, (name, _) in enumerate(series)]
    return (_key(names) if len(series) > 1 else "") + f'<svg viewBox="0 0 {WIDE} {HIGH}" role="img">{"".join(out)}</svg>'


def _pie(labels, values, unit):
    parts = [(label, value) for label, value in zip(labels, values) if value and value > 0]
    if len(parts) > COLOURS:
        big = sorted(range(len(parts)), key=lambda i: -parts[i][1])[:COLOURS - 1]
        parts = [part for i, part in enumerate(parts) if i in big] + [("Other", sum(part[1] for i, part in enumerate(parts) if i not in big))]
    total, before, rows, drawn, r = sum(value for _, value in parts), 0.0, [], [], 136
    if not total:
        return ""
    for i, (label, value) in enumerate(parts):
        share = value / total
        # One circle for each part, of which only its own stretch is drawn. That also draws a part that is all of it.
        round_ = 2 * math.pi * r * 0.81
        drawn.append(f'<circle r="{r * 0.81:.1f}" fill="none" stroke="{_colour(i)}" stroke-width="{r * 0.38:.1f}" stroke-dasharray="{max(0.5, share * round_ - (1.5 if len(parts) > 1 else 0)):.2f} {round_:.2f}"'
                     f' transform="rotate({before * 360 - 90:.3f})"><title>{escape(label)}: {escape(amount(value, unit))}</title></circle>')
        before += share
        rows.append(f'<li><i style="background:{_colour(i)}"></i><span>{escape(label)}</span><b>{escape(amount(value, unit))}</b><em>{amount(round(share * 100, 1))}%</em></li>')
    return (f'<div class="pie"><svg viewBox="-140 -140 280 280" role="img">{"".join(drawn)}<text class="total" text-anchor="middle" y="7">{escape(amount(total, unit))}</text></svg>'
            f'<ul>{"".join(rows)}</ul></div>')


def drawn(content):
    """The chart as HTML, or nothing when it cannot be drawn."""
    try:
        spec = json.loads(content)
        labels = [str("" if each is None else each) for each in spec["labels"]]
        series = [(str(each.get("name") or ""), [_number(each["values"][i]) if i < len(each["values"]) else None for i in range(len(labels))]) for each in spec["series"]]
        kind, unit = spec["type"], str(spec.get("unit") or "")
    except (ValueError, KeyError, TypeError, AttributeError):
        return ""
    if not labels or not series:
        return ""
    return _pie(labels, series[0][1], unit) if kind == "pie" else _plot(kind, labels, series, unit) if kind in ("line", "area", "bar") else ""
