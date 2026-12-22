"""Whether a yes to something spends money, read from what it is called. It errs towards yes: all that follows is that he
answers in his own app and not in a chat app (hub/chatapps.py)."""

import re

WORDS = set("""amount amounts price prices total subtotal cost costs fee fees currency invoice refund deposit donation donate tip
pay pays paid payment payments payout purchase purchases buy buys checkout order orders charge charges billing bill subscribe subscription
transfer transfers withdraw wire iban credit wallet
beløb pris priser køb køber købe betal betaling betale bestil bestilling ordre overfør overførsel faktura gebyr dkk eur usd gbp sek nok kr""".split())
SUM = re.compile(r"(?:€|£|\b(?:dkk|eur|usd|gbp|sek|nok|kr)\b\.?)\s*\d|\$\s*\d+(?:[.,]\d\d\b|\d)|\d(?:[.,]?\d)*\s*(?:€|£|\$|(?:dkk|eur|usd|gbp|sek|nok|kr|kroner|euros?|dollars?)\b)", re.I)
PIECES = re.compile(r"[A-ZÆØÅ]?[a-zæøå]+|[A-ZÆØÅ]+(?![a-zæøå])")


def named(*names):
    """Whether one of these names, of a field, a tool or an argument, speaks of money: amount_cents, totalPrice, Total price."""
    return any(piece.lower() in WORDS for name in names for piece in PIECES.findall(str(name or "")))


def keys(value):
    """Every name in a value a tool is called with, however deep."""
    if isinstance(value, dict):
        return [str(name) for name in value] + [name for each in value.values() for name in keys(each)]
    return [name for each in value for name in keys(each)] if isinstance(value, list) else []


def spends(question):
    """Whether a question, as asked or as stored, spends money when he says yes: it says so itself, or it asks for an approval
    that shows a price."""
    if question.get("money"):
        return True
    approval = question.get("approval")
    if not isinstance(approval, dict):
        return False
    fields = [field for field in approval.get("fields") or [] if isinstance(field, dict)]
    said = [question.get("header"), question.get("question"), *(field.get("value") for field in fields)]
    return named(*(field.get("label") for field in fields)) or any(SUM.search(str(text or "")) for text in said)
