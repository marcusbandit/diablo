"""The choice cards of a question (hub/parts/desktop/choices.py), up when it is asked from his desk and down when it is over."""

import logging

from ... import duty, events
from . import choices, onscreen

logger = logging.getLogger(__name__)


def on_question(question, start=None, publish=None):
    """questions listener, called on every change: a pending question asked from his desk is drawn
    as cards beside the apps, once, and its cards come down once it is answered, withdrawn or gone."""
    if duty.is_standby():
        return
    if question.get("state") != "pending":
        settle(question, publish)
        return
    if question.get("action") or not choices.from_desk(question):
        return
    if not choices.mine(question.get("id")):
        choices.show(question, start, publish)


def settle(question, publish=None):
    """The cards of a question that is no longer pending come down at once, wherever they were
    drawn from; one still being laid out is dropped before it goes up."""
    question_id = str(question.get("id") or "")
    if not question_id:
        return
    up = choices.forget(question_id)
    take_down(lambda source: source.get("question") == question_id, up, publish)


def take_down(match, up=False, publish=None):
    """Hides every choice item on screen whose source matches. up says the cards this process drew
    are still up, so they are cleared even when the store kept no record of them."""
    hidden = False
    try:
        for row in onscreen.items():
            if row["kind"] != "choices":
                continue
            item = onscreen.get(row["id"])
            source = (item or {}).get("data", {}).get("source")
            if isinstance(source, dict) and match(source):
                onscreen.hide(row["id"], publish)
                hidden = True
    except Exception:
        logger.exception("could not take the choice cards down")
    if up and not hidden:
        (publish or events.publish)({"kind": "screen", "marks": {"clear": True}})
    return hidden
