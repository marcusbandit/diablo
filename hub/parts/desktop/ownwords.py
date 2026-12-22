"""What Diablo says at his desk by himself, offers (hub/parts/desktop/proactive.py) and check-ins
(hub/parts/desktop/checkins.py) as one: his answer goes to the one that asked, and the central card shows both."""

from ... import parts, settings
from . import checkins, deskcards, proactive, waiting


def answer(question, now=None):
    """His answer on one of these cards, carried out. The line to say back, or (line, question block)."""
    mine = checkins if (question.get("action") or {}).get("checkin") else proactive
    return mine.answer(question, now)


def reply_for(question, text):
    """A short reply to an open offer or check-in, as its option index, or None."""
    if (question.get("action") or {}).get("checkin"):
        return checkins.reply_choice(question, text)
    return deskcards.reply_choice(text)


def view():
    """The settings the central card shows, and why the last look did not offer. mail is the new mail
    announcements' two switches (hub/parts/mail/mailnews.py), checkins the spoken check-ins' (hub/parts/desktop/checkins.py), asks the
    one for his open questions and task cards (hub/parts/desktop/waiting.py) and bedtime the bedtime reading nudge's
    (hub/parts/phone/bedtime.py), which sit in the same section."""
    bedtime, mailnews = parts.other("phone", "bedtime"), parts.other("mail", "mailnews")
    cfg = proactive.config()
    return {"enabled": cfg["enabled"], "quiet_min": int(cfg["quiet_min"]), "choices": list(proactive.QUIET_CHOICES),
            "last": proactive.status(), "mail": mailnews and mailnews.view(), "checkins": checkins.view(), "checkins_last": checkins.status(),
            "asks": waiting.enabled(),
            "bedtime": bedtime and bedtime.view(), "bedtime_last": bedtime and bedtime.status()}


def change(enabled=None, quiet_min=None, mail=None, mail_spoken=None, spoken=None, bedtime=None, asks=None):
    reading, mailnews = parts.other("phone", "bedtime"), parts.other("mail", "mailnews")
    if spoken:
        checkins.change(spoken)
    if asks is not None:
        waiting.change(asks)
    if bedtime is not None and reading:
        reading.change(bedtime)
    if enabled is not None:
        settings.set_setting("proactive.enabled", "on" if enabled else "off")
    if quiet_min is not None:
        settings.set_setting("proactive.quiet_min", str(max(1, min(240, int(quiet_min)))))
    if mailnews and (mail is not None or mail_spoken is not None):
        mailnews.change(mail, mail_spoken)
    return view()
