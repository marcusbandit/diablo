"""Who his bot belongs to. The first chat that writes to it is his at once on a hub where nobody could say otherwise yet.
Once a device counts as his, he says so there: whoever holds the hub's own token can give it a bot of their own."""

from ... import db, deliver, questions, settings

KIND = "telegram owner"
WAITING_MAX = 3
WORDS = {
    "header": "Telegram",
    "question": "Is this you on Telegram?",
    "yes": "It's me",
    "no": "Not me",
    "name": "Name",
    "user": "Username",
    "chat": "Chat",
    "done": "Your Telegram is linked.",
    "left": "That chat won't get a reply.",
    "gone": "Your Telegram is already linked.",
}


def made(chat_id, user):
    """Whether this chat owns the bot from now on. Else he is asked, once for each chat."""
    if not db.any_device_his():
        settings.set_setting("telegram_owner", chat_id)
        return True
    conv = f"telegram-owner-{chat_id}"
    waiting = [question for question in questions.pending() if (question.get("action") or {}).get("kind") == KIND]
    if len(waiting) < WAITING_MAX and not questions.listed(("pending", "answered"), conv, limit=1):
        fields = [{"label": label, "value": value} for label, value in (
            (WORDS["name"], " ".join(str(getattr(user, "full_name", "") or "").split())[:60]), (WORDS["user"], str(getattr(user, "username", "") or "")), (WORDS["chat"], chat_id)) if value]
        block = deliver.choice(conv, WORDS["header"], WORDS["question"], [WORDS["yes"], WORDS["no"]], {"kind": KIND, "chat": chat_id, "decisions": ["mine", "leave"]},
                               approval={"fields": fields, "approve": 1}, paired=True)
        deliver.store(WORDS["question"], KIND, objects=[block])
    return False


def decided(question):
    if questions.decision(question) != "mine":
        return WORDS["left"]
    if settings.get("telegram_owner") or settings.get("telegram_chat_id"):
        raise questions.Refused(WORDS["gone"])
    settings.set_setting("telegram_owner", question["action"]["chat"])
    return WORDS["done"]
