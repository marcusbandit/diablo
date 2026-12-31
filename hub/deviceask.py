"""A device that was not paired by him waits until he says it is his.

Whoever holds the hub's own token can make a pairing code, and his brain can reach that token. So a device
paired with such a code, or let in by the tailnet door, may talk to the hub like any other but counts for none
of the things only he may do (devices.his) until he approves it: on this card, on the Devices page or in
Telegram. The first device of a new hub is his at once, since there is nothing to approve it on, and so is one
paired with a code he made on a device of his or in Telegram.

A hub whose only device was lost and that has no Telegram is opened again on its own box:

    python -m hub.deviceask             the devices, with those that wait
    python -m hub.deviceask <number>    approves one
"""

import sys

from . import db, deliver, devices, events, questions

KIND = "device"
DECISIONS = ["approve", "lock"]
WAITING_MAX = 3
WORDS = {
    "header": "New device",
    "question": "Is {name} yours?",
    "yes": "It's mine",
    "no": "Block it",
    "name": "Name",
    "from": "Paired from",
    "here": "the hub itself",
    "door": "the hub's web address",
    "approved": "{name} is approved.",
    "gone": "That device is no longer waiting.",
}


def conv(device_id):
    return f"device-{device_id}"


def about(question):
    """Whether this is the card that asks whether a new device is his."""
    return str((question or {}).get("conv") or "").startswith(conv(""))


def waiting(device_id):
    return next((row for row in db.list_devices() if row["id"] == device_id and row["waits"]), None)


def came_from(client, own, passed_on):
    """Where a device was paired from, for the card. An address that was passed on is only what somebody said, so it is
    never shown as one."""
    return WORDS["door"] if passed_on else WORDS["here"] if client in own else client


def sweep():
    """Takes down the cards of devices that wait no more, however they were locked out."""
    for question in questions.pending():
        action = question.get("action") or {}
        if action.get("kind") == KIND and waiting(action.get("device")) is None:
            questions.cancel(question_id=question["id"])


def ask(device_id, came=""):
    """The card about a device that waits, or None for one that is his already, or when enough cards wait."""
    device = waiting(device_id)
    sweep()
    if device is None or sum((question.get("action") or {}).get("kind") == KIND for question in questions.pending()) >= WAITING_MAX:
        return None
    fields = [{"label": WORDS["name"], "value": device["name"]}]
    if came:
        fields.append({"label": WORDS["from"], "value": came})
    block = deliver.choice(conv(device_id), WORDS["header"], WORDS["question"].format(name=device["name"]), [WORDS["yes"], WORDS["no"]],
                           {"kind": KIND, "device": device_id, "decisions": DECISIONS},
                           approval={"fields": fields, "approve": 1}, paired=True)
    return questions.get(block["id"])


async def show(question):
    await deliver.deliver(question["question"], KIND, objects=[questions.public(question)])
    await deliver.card_out(question, "telegram")


def settle(device_id):
    """Takes the card of a device down once it was decided some other way."""
    for question in questions.pending(conv(device_id)):
        questions.cancel(question_id=question["id"])
    events.publish({"kind": "devices"})


def approve(device_id):
    """Makes a waiting device his. False when it does not wait."""
    done = db.approve_device(device_id)
    if done:
        settle(device_id)
    return done


def decided(question):
    """Carries out his answer on the card. The line to show him."""
    device_id = question["action"].get("device")
    device = waiting(device_id)
    if device is None:
        raise questions.Refused(WORDS["gone"])
    if questions.decision(question) != "approve":
        gone = devices.revoke(device_id)
        events.publish({"kind": "devices"})
        return devices.revoked_text(gone)
    approve(device_id)
    return WORDS["approved"].format(name=device["name"])


deliver.own_actions[KIND] = (decided,)


def main(arguments):
    from .mcp_server import DB_PATH

    db.init(DB_PATH)
    if arguments and arguments[0].isdigit():
        print("approved" if approve(int(arguments[0])) else f"no waiting device {arguments[0]}")
    else:
        print(devices.devices_text())


if __name__ == "__main__":
    main(sys.argv[1:])
