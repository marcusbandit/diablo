"""Invented artifacts for the fake hub: one of every kind, a page that runs scripts and one that breaks."""

import json
import re

from hub.parts.artifacts import artifacts
from hub.parts.artifacts.tool import announce

TIMER = """<style>
  body { display: grid; place-items: center; min-height: 100vh; }
  main { display: grid; gap: 20px; justify-items: center; }
  time { font: 600 clamp(56px, 16vw, 104px)/1 var(--font-sans); font-variant-numeric: tabular-nums; }
  progress { width: 280px; accent-color: #338ced; }
  button { font: inherit; padding: 9px 22px; border: 0; border-radius: 99px; background: var(--ink); color: var(--bg); cursor: pointer; }
  a { color: var(--muted); }
</style>
<main>
  <time id="left">4:00</time>
  <progress id="bar" max="240" value="0"></progress>
  <button id="go">Start</button>
  <a href="https://example.com/tea">How long for which tea</a>
</main>
<script>
  let left = 240, running = null;
  const show = () => {
    document.getElementById("left").textContent = Math.floor(left / 60) + ":" + String(left % 60).padStart(2, "0");
    document.getElementById("bar").value = 240 - left;
  };
  document.getElementById("go").onclick = (e) => {
    if (running) { clearInterval(running); running = null; e.target.textContent = "Start"; return; }
    e.target.textContent = "Pause";
    running = setInterval(() => { left = Math.max(0, left - 1); show(); }, 1000);
  };
</script>
"""

BROKEN = """<h1 style="padding: 24px">Packing list</h1>
<ul id="list"></ul>
<script>
  const items = ["Socks", "Map", "Water"];
  for (const item of items) document.getElementById("lst").append(item);
</script>
"""

PLAN = """# Saturday in Sometown

Two people, one day, back before dark.

## The plan

1. Train at **09:12** from Example Station
2. Coffee at Example Roasters
3. The long loop by the water, about two hours

| What | Price |
| --- | --- |
| Train | 240 kr |
| Lunch | 380 kr |

> Alex Example brings the map.

```bash
echo "train at 09:12"
```
"""

DRAWING = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 200" width="640">
  <rect width="320" height="200" rx="16" fill="#23344a"/>
  <circle cx="250" cy="52" r="22" fill="#ffd166"/>
  <path d="M0 150 L70 80 L120 130 L180 60 L250 140 L320 100 V200 H0Z" fill="#3b6b57"/>
  <path d="M0 175 Q80 150 160 175 T320 170 V200 H0Z" fill="#4fb3c8"/>
</svg>"""

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
STEPS = {"type": "bar", "labels": MONTHS, "unit": "steps", "series": [
    {"name": "Sam", "values": [182000, 164500, 201300, 224800, 251000, 263400, 240100, 229900, 218000, 197600, 176200, 158000]},
    {"name": "Alex", "values": [143000, 151200, 169900, 188400, 203500, 231800, 262000, 254700, 199100, 172300, 150800, 139400]}]}
WARMTH = {"type": "line", "labels": MONTHS, "unit": "°C", "series": [
    {"name": "Sometown", "values": [1.2, 1.9, 4.6, 8.8, 13.4, 16.9, 19.1, 18.6, 14.9, 10.1, 5.7, 2.6]},
    {"name": "Exampleburg", "values": [6.8, 7.4, 10.2, 13.1, 17.0, 21.2, None, 24.6, 20.8, 16.0, 10.9, 7.9]}]}
COSTS = {"type": "pie", "labels": ["Train", "Lunch", "Coffee", "Museum"], "unit": "kr", "series": [{"name": "Cost", "values": [240, 380, 120, 160]}]}

TABLE = "Town,Trains a day,Ride,Ticket,Note\n" + "\n".join([
    'Sometown,38,1 h 12 min,240 kr,"Coffee by the station, open early"', "Exampleburg,64,28 min,96 kr,", "Fictional Bay,12,2 h 05 min,310 kr,Last train 21:40",
    'Sample Hills,9,2 h 40 min,365 kr,"Called ""the hills"""', "Invented Falls,21,1 h 34 min,\"1,020 kr\",Sleeper only"]) + "\n"

SCRIPT = '''"""Counts the trains to each town."""

import csv
import sys


def trains(path):
    with open(path, newline="") as file:
        return {row["Town"]: int(row["Trains a day"]) for row in csv.DictReader(file)}


if __name__ == "__main__":
    for town, count in sorted(trains(sys.argv[1]).items()):
        print(f"{town:<16}{count:>4}")
'''


def seed(now):
    """Makes them and returns {name: block of a reply}."""
    day, made = 86400, {}

    def make(name, kind, title, content, ago, **more):
        content = json.dumps(content, ensure_ascii=False) if isinstance(content, dict) else content
        made[name] = artifacts.create(kind, title, content, conv="main", now=now - ago, **more)
        return made[name]["id"]

    timer = make("timer", "html", "Tea timer", TIMER.replace("4:00", "3:00").replace("240", "180"), 2 * day)
    artifacts.update(timer, 1, edits=[{"find": "3:00", "replace": "4:00"}, {"find": "180", "replace": "240", "all": True}], note="Four minutes instead of three", now=now - day)
    made["timer"] = artifacts.update(timer, 2, edits=[{"find": "<button id", "replace": "<button autofocus id"}], note="The start button has the focus", now=now - 1700)
    make("broken", "html", "Packing list", BROKEN, 3 * day)
    make("plan", "markdown", "Saturday in Sometown", PLAN, 1750)
    make("drawing", "svg", "Hills by the water", DRAWING, 5 * day)
    make("steps", "chart", "Steps a month", STEPS, 4 * day)
    make("warmth", "chart", "How warm it gets", WARMTH, 6 * day)
    make("costs", "chart", "What the day costs", COSTS, 1740)
    make("trains", "table", "Trains to every town", TABLE, 7 * day)
    make("script", "code", "Count the trains", SCRIPT, 8 * day, lang="python")
    artifacts.change(timer, pinned=True, now=now - 1600)
    artifacts.change(make("gone", "markdown", "An old draft", "# Draft\n\nNothing here yet.", 9 * day), deleted=True, now=now - 8 * day)
    return {name: artifacts.block(found) for name, found in made.items()}


def answer(text, notes=None):
    """What the canned brain makes of a request, or None. A line written beside an artifact really changes it, so
    the new version, the reply and a page that is mended can all be tried."""
    about = re.search(r"\bid ([0-9a-f]{12})\b.* base_version (\d+)", " ".join(notes or []), re.S)
    if about:
        found = artifacts.get(about[1])
        content = found["content"].replace('"lst"', '"list"')
        if content == found["content"]:
            content += "\n<style>:root { --bg: #12233b }</style>\n" if found["kind"] == "html" else "\n"
        found = artifacts.update(about[1], int(about[2]), content=content, note=text[:80])
        announce(found)
        return "Done.", [artifacts.block(found)]
    if "make a page" not in text.lower():
        return None
    found = artifacts.create("html", "Tea timer again", TIMER, conv="main")
    announce(found)
    return "Here is the page.", [artifacts.block(found)]
