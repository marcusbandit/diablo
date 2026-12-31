"""Standing approvals: a yes the owner gave once, for one kind of action on one target, that holds.

When he answers an approval "Always", the hub records a rule scoped as tightly as the approval
itself: the kind of action and its key target, and for some kinds one more detail. There is no
blanket yes: a rule always names its target, and only the kinds below and those the parts declare
(Part.grants, hub/part.py) exist.

    merge_pr      merge pull requests in one repo, target owner/name
    send_mail     send mail to one address
    speak, publish, sign_in     one tool of the hub with exactly one it reaches, target the tool and detail that
                  one: a person, a site, a service (hub/gate.py). Money has none

The brain may attach the first two to a question it asks (ASKED); a part's kinds come from the part's
own code only, and those of a tool from the gate. A later approval that matches an active rule is approved without
asking, counts as a use of that rule, and is recorded with the line because() gives. Rules are
listed and revoked through /v1/approvals/rules; a revoked rule stays in the table, so the record
of what it allowed survives.
"""

import re
import time
from email.utils import parseaddr

from . import db, tools
from .part import PUBLISH, SIGN_IN, SPEAK
from .parts import PARTS

ASKED = ("merge_pr", "send_mail")
GRANTS = {grant.kind: grant for part in PARTS for grant in part.grants}
CALLS = (SPEAK, PUBLISH, SIGN_IN)
KINDS = (*ASKED, *CALLS, *GRANTS)
NAME_CHARS = 80
DETAIL_CHARS = 60
REPO_RE = re.compile(r"^[a-z0-9_.-]+/[a-z0-9_.-]+$")
ADDRESS_RE = re.compile(r"^[^@\s,;<>*]+@[^@\s,;<>*.][^@\s,;<>*]*$")
DETAIL_RE = re.compile(r"^[a-z0-9][a-z0-9 _.-]*$")
BLANKET = {"*", "all", "any", "every", "everything", "anyone", "everyone"}


def _flat(value, limit):
    text = " ".join(str(value or "").split())
    return text[:limit].rstrip()


def repo(value):
    """owner/name from a repo slug or its GitHub address, lower case; '' when it is not one."""
    text = str(value or "").strip().lower()
    text = re.sub(r"^(?:https?://)?(?:www\.)?github\.com/", "", text)
    text = text.removesuffix(".git").strip("/")
    parts = text.split("/")
    text = "/".join(parts[:2]) if len(parts) >= 2 else text
    return text if REPO_RE.match(text) and not any(part in BLANKET for part in text.split("/")) else ""


def address(value):
    """One mail address, lower case, from a bare address or 'Name <address>'; '' when it is not one."""
    found = parseaddr(str(value or "").strip())[1].strip().lower()
    return found if ADDRESS_RE.match(found) else ""


def _takes(grant, detail):
    """Whether a rule of this kind may be about that detail."""
    return detail in grant.details if grant.details else bool(DETAIL_RE.match(detail)) and detail not in BLANKET


def scope(kind, target, detail=""):
    """The (kind, target, detail) a rule is kept under, normalised, or None when it is no proper scope."""
    kind = str(kind or "").strip()
    if kind not in KINDS:
        return None
    if kind in CALLS:
        target, detail = str(target or ""), str(detail or "")
        whole = detail == _flat(detail, NAME_CHARS) and detail.isprintable() and detail.lower() not in BLANKET
        return (kind, target, detail) if tools.BY_NAME.get(target) and detail and whole else None
    detail = _flat(detail, DETAIL_CHARS).lower()
    if kind == "merge_pr":
        target, detail = repo(target), ""
    else:
        target = address(target)
    if not target:
        return None
    if kind in GRANTS and not _takes(GRANTS[kind], detail):
        return None
    if kind == "send_mail":
        detail = ""
    return kind, target, detail


def _conn():
    return db._conn


def _row(row):
    return dict(row) if row is not None else None


def get(rule_id):
    with db._lock:
        return _row(_conn().execute("SELECT * FROM approval_rules WHERE id = ?", (int(rule_id),)).fetchone())


def match(kind, target, detail=""):
    """The active rule that covers this approval, or None."""
    found = scope(kind, target, detail)
    if found is None:
        return None
    with db._lock:
        row = _conn().execute(
            "SELECT * FROM approval_rules WHERE kind = ? AND target = ? AND detail = ? AND revoked IS NULL"
            " ORDER BY id LIMIT 1", found).fetchone()
    return _row(row)


def known(kind, target, detail=""):
    """Whether any rule, active or revoked, was ever kept for this scope."""
    found = scope(kind, target, detail)
    if found is None:
        return False
    with db._lock:
        return _conn().execute("SELECT 1 FROM approval_rules WHERE kind = ? AND target = ? AND detail = ?",
                               found).fetchone() is not None


def add(kind, target, detail="", name="", source="", now=None, unless_known=False):
    """Keep a standing yes. The active rule for that scope when there is one already. With unless_known,
    nothing (None) when the scope was ever kept, so a rule he revoked is never brought back. Raises
    ValueError when kind and target make no proper scope."""
    found = scope(kind, target, detail)
    if found is None:
        raise ValueError(f"no standing approval for {kind} on {target!r}")
    now = time.time() if now is None else now
    with db._lock:
        conn = _conn()
        if unless_known and conn.execute("SELECT 1 FROM approval_rules WHERE kind = ? AND target = ? AND detail = ?",
                                         found).fetchone():
            return None
        row = conn.execute("SELECT * FROM approval_rules WHERE kind = ? AND target = ? AND detail = ? AND revoked IS NULL"
                           " ORDER BY id LIMIT 1", found).fetchone()
        if row is not None:
            return dict(row)
        cur = conn.execute("INSERT INTO approval_rules (kind, target, detail, name, created, source) VALUES (?, ?, ?, ?, ?, ?)",
                           (*found, _flat(name, NAME_CHARS) or found[1], now, _flat(source, 120)))
        conn.commit()
        return dict(conn.execute("SELECT * FROM approval_rules WHERE id = ?", (cur.lastrowid,)).fetchone())


def use(rule, now=None):
    """Count one approval this rule gave. The rule as it is now."""
    now = time.time() if now is None else now
    with db._lock:
        conn = _conn()
        conn.execute("UPDATE approval_rules SET uses = uses + 1, last_used = ? WHERE id = ?", (now, int(rule["id"])))
        conn.commit()
    return get(rule["id"])


def revoke(rule_id, now=None):
    """Stop a rule. The rule, or None when there is no such rule; one revoked already stays as it was."""
    now = time.time() if now is None else now
    with db._lock:
        conn = _conn()
        conn.execute("UPDATE approval_rules SET revoked = ? WHERE id = ? AND revoked IS NULL", (now, int(rule_id)))
        conn.commit()
    return get(rule_id)


def revoke_scope(kind, target, detail="", now=None):
    """Stop every active rule for this scope. How many."""
    found = scope(kind, target, detail)
    if found is None:
        return 0
    now = time.time() if now is None else now
    with db._lock:
        conn = _conn()
        done = conn.execute("UPDATE approval_rules SET revoked = ? WHERE kind = ? AND target = ? AND detail = ?"
                            " AND revoked IS NULL", (now, *found)).rowcount
        conn.commit()
    return done


def listing(revoked=False):
    """The rules, newest first; with revoked, the stopped ones too."""
    query = "SELECT * FROM approval_rules" + ("" if revoked else " WHERE revoked IS NULL") + " ORDER BY id DESC"
    with db._lock:
        return [dict(row) for row in _conn().execute(query).fetchall()]


WORDS = {
    "merge_pr": "Merge pull requests in {target}",
    "send_mail": "Send mail to {name}",
    SPEAK: "Write to {name} with {tool}",
    PUBLISH: "Publish on {name} with {tool}",
    SIGN_IN: "Sign in to {name} with {tool}",
    "because": "Approved because you said always on {day}.",
}


def label(kind, target, detail="", name=""):
    """What a rule allows, as a short line: Merge pull requests in owner/name."""
    template = GRANTS[kind].words if kind in GRANTS else WORDS.get(kind)
    if template is None:
        return f"{kind} on {target}"
    tool = tools.BY_NAME.get(target) if kind in CALLS else None
    text = template.format(target=target, name=name or target, detail=detail.replace("-", " "), tool=tool.label if tool else target)
    return text[:1].upper() + text[1:]


def day(ts):
    return time.strftime("%d %b %Y", time.localtime(ts)).removeprefix("0")


def because(rule):
    """The line an approval this rule gave is recorded with."""
    return WORDS["because"].format(day=day(rule["created"]))


def public(rule):
    return {
        "id": rule["id"],
        "kind": rule["kind"],
        "target": rule["target"],
        "detail": rule["detail"],
        "name": rule["name"],
        "label": label(rule["kind"], rule["target"], rule["detail"], rule["name"]),
        "created": rule["created"],
        "since": day(rule["created"]),
        "source": rule["source"],
        "uses": rule["uses"],
        "last_used": rule["last_used"],
        "revoked": rule["revoked"],
    }
