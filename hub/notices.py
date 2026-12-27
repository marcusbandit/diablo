"""A message for him from outside a reply: the notify tool, the reminder service, task-notify, or a part of the hub itself.

send() asks every part's "notice" hook first (hub/part.py). A hook may change the notice, add an object to show under
it or something to do once it is out, or answer for itself, and then nothing is sent. What is left lands in the app
(hub/deliver.py)."""

from dataclasses import dataclass, field

from . import deliver, parts


@dataclass
class Notice:
    """`mirror` says this hub only mirrors the main one. `again` marks one that was held back before and goes out now, and
    `gather` that it does so with others in one message. `conditions` is what has to hold for a reminder, and `urgent` one that
    reaches him also while he sleeps."""

    text: str
    kind: str = "report"
    origin: str = ""
    client_id: str | None = None
    home_only: bool = False
    passed: bool = False
    mirror: bool = False
    again: bool = False
    gather: bool = False
    urgent: bool = False
    conditions: dict | None = None
    objects: list = field(default_factory=list)
    then: list = field(default_factory=list)


async def send(notice):
    for hook in parts.hooks("notice"):
        answer = await hook(notice)
        if answer is not None:
            return {"ok": True, "id": None, "telegram": False, "repeat": False, **answer}
    done = await deliver.deliver(notice.text, notice.kind, objects=notice.objects or None, origin=notice.origin,
                                 client_id=notice.client_id, urgent=notice.urgent, gather=notice.gather)
    if done.get("bundled"):
        return {"ok": True, **done}
    for follow in notice.then:
        follow()
    return {"ok": True, "id": done["id"], "telegram": done["telegram"], "repeat": done["repeat"], **({"app": done["app"]} if done.get("app") else {})}
