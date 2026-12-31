"""A mail as its headers and its row tell of it: whether a machine wrote it, whether GitHub only says what he did himself,
and the card and the lines he gets about it."""

import datetime as dt
import html
import re
import time

from ... import owner, parts

ZONE = owner.zone()
THEIRS = {"brought": "a mail you received"}
SPAM = "spam"
MACHINE_RE = re.compile(r"^(no[-_.]?reply.*|do[-_.]?not[-_.]?reply.*|notifications?|notify|mailer-daemon|postmaster|bounces?"
                        r"|news(letter)?|updates?|marketing|offers?|promo|hello|info|support|alerts?|robots?|invoice"
                        r"|receipts?|billing|team|accounts?|security[-_.]?(notice|noreply)|.*[-_.]noreply)([-+_.].*)?$")
GITHUB = "notifications@github.com"
RUN_SUBJECT_RE = re.compile(r"^(?:re:\s*)?\[[^\]]+\]\s+(?:PR\s+)?run\s+(?:failed|cancell?ed|timed out)\b(?!.*\((?:Issue|Discussion) #\d+\))", re.I)
PR_SUBJECT_RE = re.compile(r"\(PR #\d+\)|\bpull request\b|\bmerge request\b", re.I)


def automated(headers, sender):
    """True for mail a machine sent: a list, a bulk sender, an auto reply, a no reply address. False means a person."""
    if headers.get("list-unsubscribe") or headers.get("list-id"):
        return True
    if headers.get("precedence", "").lower() in ("bulk", "list", "junk"):
        return True
    if headers.get("auto-submitted", "no").lower() not in ("", "no"):
        return True
    return bool(MACHINE_RE.match(sender.partition("@")[0].lower()))


def own_github(headers, sender):
    """GitHub, verified, telling the owner about his own activity: his CI runs, his own comments and pushes."""
    if sender != GITHUB or not verified(headers, sender):
        return False
    who, me = headers.get("x-github-sender", "").lower(), headers.get("x-github-recipient", "").lower()
    return bool(who) and who == me


def pull_request_mail(sender, subject, message_id=""):
    """GitHub telling the owner about a pull request: a review asked for, a comment, a merge. Never surfaced."""
    if not str(sender or "").lower().endswith("@github.com"):
        return False
    return "/pull/" in str(message_id or "") or bool(PR_SUBJECT_RE.search(str(subject or "")))


def failed_run_mail(sender, subject, headers=None):
    """GitHub telling the owner how a workflow run went, whoever started it."""
    if not str(sender or "").lower().endswith("@github.com"):
        return False
    return str((headers or {}).get("x-github-reason") or "").lower() == "ci_activity" or bool(RUN_SUBJECT_RE.match(str(subject or "")))


def never_surfaced(sender, subject, message_id="", headers=None):
    """GitHub mail the owner never hears about: a pull request, and a workflow run while failed builds are off."""
    if pull_request_mail(sender, subject, message_id):
        return True
    checkins = parts.other("desktop", "checkins")
    return failed_run_mail(sender, subject, headers) and not (checkins and checkins.builds_told())


def clauses(results):
    """The clauses of an Authentication-Results header without their comments and quoted words, or [] when a comment or a quote in it
    is not closed, or holds what belongs in a clause of its own."""
    out, comments, depth, quoted, held, at = [""], [], 0, False, "", 0
    while at < len(results):
        char = results[at]
        if char == "\\":
            at += 2
            continue
        if quoted:
            quoted = char != '"'
            held += char
        elif char == '"':
            if depth:
                return []
            quoted = True
        elif char == "(":
            if not depth:
                comments.append([out[-1], ""])
            depth += 1
        elif char == ")":
            depth -= 1
            if depth < 0:
                return []
        elif depth:
            comments[-1][1] += char
        elif char == ";":
            out.append("")
        else:
            out[-1] += char
        at += 1
    if depth or quoted or "dmarc=" in held or any("dmarc=" in said and not clause.strip().startswith("arc=") for clause, said in comments):
        return []
    return [each.split() for each in out]


def verified(headers, sender):
    """True when Gmail itself saw DMARC pass for the sender's own domain. A From line alone proves nothing."""
    first, *rest = clauses(headers.get("authentication-results", "").lower()) or [[]]
    domain = sender.rpartition("@")[2].lower()
    found = [words for words in rest if words and words[0].startswith("dmarc=")]
    return bool(domain) and first[:1] == ["mx.google.com"] and len(found) == 1 \
        and found[0][0] == "dmarc=pass" and [w for w in found[0] if w.startswith("header.from=")] == [f"header.from={domain}"]


def due_words(ts, now=None):
    moment = dt.datetime.fromtimestamp(ts, ZONE)
    today = dt.datetime.fromtimestamp(now or time.time(), ZONE).date()
    if moment.date() == today:
        day = "today"
    elif moment.date() == today + dt.timedelta(days=1):
        day = "tomorrow"
    else:
        day = f"{moment.strftime('%a')} {moment.day} {moment.strftime('%b')}"
    return f"{day} {moment.strftime('%H:%M')}"


def plain(text, limit=160):
    """Text from a mail made safe to sit inside a bracket line: no brackets, no line breaks, short."""
    return re.sub(r"\s+", " ", re.sub(r"[\[\]<>{}]", "", str(text or ""))).strip()[:limit]


def mail_object(row, account_email, link, due=None, lead="", code="", now=None):
    """A mail as the app's mail card: who sent it, what it wants, which inbox, its deadline, whether it is a
    reminder that it is still unread, and the Gmail link. Every field is text from the mail made short."""
    now = now or time.time()
    unread = lead.startswith("Still unread")
    out = {"kind": "mail", "id": f"mail{row.get('mail_id') or row['id']}", "from": plain(row["sender_name"] or row["sender"], 80),
           "address": plain(row["sender"], 120), "subject": plain(row.get("subject"), 160),
           "summary": plain(row["summary"], 300), "account": plain(account_email, 120), "url": link,
           "unread": unread}
    if due:
        out["due"] = float(due)
        out["due_words"] = due_words(due, now)
        out["due_state"] = "past" if due <= now else "soon" if due - now < 3 * 3600 else "later"
    if lead and not unread:
        out["note"] = plain(lead, 80)
    if code:
        out["code"] = plain(code, 40)
    return out


def mail_line(mail):
    """The mail card as one plain line, for the notification and the history the brain reads."""
    head = "Still unread. " if mail.get("unread") else f"{mail['note']}. " if mail.get("note") else ""
    due = f" Due {mail['due_words']}." if mail.get("due_words") else ""
    code = f" Code {mail['code']}." if mail.get("code") else ""
    summary = mail["summary"]
    if summary and (due or code) and summary[-1] not in ".!?":
        summary += "."
    said = f"{mail['from']}: {summary}" if summary else mail["from"]
    return f"{head}{said}{due}{code}".strip()


def mail_text(mail):
    """The stored text of a mail push, as Telegram HTML: the plain line and its Gmail link, so an app that
    does not draw the mail card yet still opens the mail."""
    link = f"\n<a href=\"{html.escape(mail['url'])}\">Open in Gmail</a>, {html.escape(mail['account'])}" if mail.get("url") else ""
    return f"{html.escape(mail_line(mail))}{link}"


def ping_text(row, account_email, link, due=None, lead=""):
    who = html.escape(row["sender_name"] or row["sender"])
    head = f"<b>{html.escape(lead)}</b>\n" if lead else ""
    when_due = f"<b>Due {html.escape(due_words(due))}</b>\n" if due else ""
    return (f"{head}{when_due}<b>{who}</b>: {html.escape(row['summary'])}\n"
            f"<a href=\"{html.escape(link)}\">Open in Gmail</a>, {html.escape(account_email)}")
