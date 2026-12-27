"""The brain's three tools. Putting something online waits for his yes on a card that shows what goes out."""

import threading

import httpx

from ... import devices, gate
from ...config import get_config
from . import online, store
from .hosts import Problem, Unsure
from .words import CARD, LABELS, MISSING, said

WAIT_S = 90
BODY_CHARS = 2350
FOUND_CHARS = 900
LINE_CHARS = 190
FOUND_LINE = 160
_card = threading.local()  # the mark of the card this thread made last: the gate makes it and runs put() right after
ID = {"type": "string", "description": "the artifact's id"}
TOOLS = [
    {
        "name": "publish_put",
        "description": "Put an artifact of his online for anyone with its address, or replace the one that is there with its newest version. It works for a web page, a document, a "
                       "drawing and a chart. He sees a card with exactly what goes out and says yes first. The result has the address.",
        "inputSchema": {"type": "object", "properties": {"artifact": ID}, "required": ["artifact"]},
    },
    {
        "name": "publish_down",
        "description": "Take an artifact that is online down again. Its address stops working at once; the artifact itself stays with him.",
        "inputSchema": {"type": "object", "properties": {"artifact": ID}, "required": ["artifact"]},
    },
    {
        "name": "publish_list",
        "description": "Everything of his that is online now, with its address and version.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def _wanted(arguments):
    return str((arguments or {}).get("artifact") or "").strip()


def words_of(problem):
    return said(problem.code, online.host_name(), problem.detail)


def _short(text, most=LINE_CHARS):
    """As it stands on the card, where a sign nobody sees is written out, cut to fit there."""
    text = gate.spelled(text)
    return text if len(text) <= most else f"{text[:most - 1]}…"


def _row_of(texts):
    """As many of them as fit on one line of the card, and how many are left."""
    out = []
    for text in texts:
        if len(", ".join([*out, text])) > LINE_CHARS - 20:
            break
        out.append(text)
    left = len(texts) - len(out)
    return ", ".join([*out, *([CARD["others"].format(n=left)] if left else [])]) if out else str(len(texts))


def card_of(plan):
    """The card of one plan. The web app shows the same one before he puts something online there."""
    fields = [{"label": CARD["title"], "value": _short(plan["title"])}, {"label": CARD["address"], "value": plan["address"]},
              {"label": CARD["version"], "value": CARD["instead"].format(new=plan["version"], old=plan["online"]) if plan["online"] not in (0, plan["version"]) else str(plan["version"])}]
    kinds = list(dict.fromkeys(LABELS[kind] for kind, _ in plan["personal"]))
    if kinds or not plan["read"]:
        fields.append({"label": CARD["personal"], "value": _row_of([*([] if plan["read"] else [CARD["unread"]]), *kinds])})
    else:
        fields.append({"label": CARD["personal"], "value": CARD["nothing"]})
    if plan["missing"]:
        fields.append({"label": CARD["missing"], "value": _row_of([MISSING[name] for name in plan["missing"]])})
    # Five lines at most, since the gate may have one more to say (hub/outside.py). The sites stand first in what follows.
    links = f"{CARD['links']}: {_row_of([_short(site, 60) for site in plan['links']])}" if plan["links"] else ""
    lines, left = [], 0
    for kind, text in plan["personal"]:
        line = _short(f"{LABELS[kind]}: {text}" if text else LABELS[kind], FOUND_LINE)
        if sum(map(len, lines)) + len(line) > FOUND_CHARS:
            left += 1
        else:
            lines.append(line)
    if left:
        lines.append(CARD["others"].format(n=left))
    text, room = gate.spelled(plan["words"]), BODY_CHARS - sum(len(line) + 1 for line in lines) - len(links)
    if len(text) > room:
        text = f"{text[:room].rstrip()}\n{CARD['more'].format(n=f'{len(text) - len(text[:room].rstrip()):,}')}"
    body = "\n\n".join(part for part in (links, "\n".join(lines), f"{CARD['text']}:\n{text}" if text else "") if part)
    which = "update" if plan["online"] else "new"
    return {"header": CARD["header"], "question": CARD[which], "yes": CARD[f"{which}_yes"], "no": CARD[f"{which}_no"], "fields": fields, "body": body,
            "page": {"artifact": plan["artifact"], "version": plan["version"]}}


def card(arguments):
    _card.mark = ""
    try:
        plan = online.plan(_wanted(arguments))
        _card.mark = plan["mark"]
        return card_of(plan)
    except Problem as problem:
        raise gate.NotDone(words_of(problem)) from None


def down_card(arguments):
    """Which page it is, for when he is asked."""
    row = next((row for row in online.listing() if row["artifact"] == _wanted(arguments)), None)
    if not row:
        raise gate.NotDone(words_of(Problem("not_online")))
    return {"question": CARD["down"].format(title=_short(row["title"])), "yes": CARD["down_yes"], "no": CARD["down_no"],
            "fields": [{"label": CARD["title"], "value": _short(row["title"])}, {"label": CARD["address"], "value": row["address"]}]}


def put(arguments):
    """Puts online what the card of this call was about. A version that came in between goes back to him."""
    try:
        row = online.put(_wanted(arguments), mark=getattr(_card, "mark", ""))
    except Problem as problem:
        raise gate.NotDone(words_of(problem)) from None
    except Unsure:
        return "nobody knows whether it is online: the host did not say. It is on his Online page, where he can try again or take it down. Tell him."
    return f"online, version {row['version']}, at {row['address']} . Give him the address. It can take a minute before it opens."


def take_down(arguments):
    try:
        row = online.down(_wanted(arguments))
    except Problem as problem:
        return f"not done: {words_of(problem)}"
    except Unsure:
        return "nobody knows whether it is down: the host did not say. It is still on his Online page. Try once more, then tell him."
    return f"taken down: {row['address']} answers no more"


def down(arguments, ctx, post=None):
    """Done in the hub, also for a session, so the apps hear of it and two changes never cross."""
    if ctx.brain != "session":
        return take_down(arguments)
    try:
        response = (post or httpx.post)(f"{devices.public_url()}/v1/publish/down", headers={"X-Diablo-Token": str(get_config().get("hub_token") or "")},
                                        json={"artifact": _wanted(arguments)}, timeout=WAIT_S)
    except httpx.HTTPError as error:
        return f"the hub did not say how it went ({type(error).__name__}). Look with publish_list."
    return str((response.json() or {}).get("text") or "") if response.status_code == 200 else f"not done: the hub answered {response.status_code}"


def listed():
    rows = online.listing()
    if not rows:
        return "nothing is online"
    return "\n".join(f"{row['title']} (artifact {row['artifact']}): {row['address']} , version {row['version']}"
                     + (f", the newest is {row['newest']}" if row["newest"] != row["version"] else "") + (", the artifact is deleted" if row["deleted"] else "")
                     + (", not sure it is there" if row["state"] == store.UNSURE else "") for row in rows)
