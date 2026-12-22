"""Standing orders for the fake hub, with invented runs."""

import time
import types

DAY = 86400


def ready():
    """Every trigger and everything an order can do is there, though the fake hub has no mail account, T3 or GitHub. A run
    says something canned and does nothing."""
    from hub import happened, think
    from hub.parts.orders import authority

    declared = sorted((trigger for part in happened.parts.PARTS for trigger in part.triggers), key=lambda trigger: trigger.order)
    happened.triggers = lambda: declared
    authority.components = types.SimpleNamespace(on=lambda part: True, tool_on=lambda tool: True)
    think.work = lambda *given, **more: "The parcel from Example Shop is on your list, it comes on Thursday."
    think.ask = lambda *given, **more: {"fits": True}


def seed():
    from hub.parts.orders import finding, hooks, orders, polling, store, taking
    from hub import db
    from hub.parts.reminders import schedules

    now = time.time()
    parcel = orders.create(title="Parcels on my list", text="Put the parcel on my list, with the shop and the day it comes.", kind="mail",
                           filters={"category": "orders"}, only_if="it is about a parcel", may=[{"do": "grocery_add"}], source="diablo")["id"]
    build = orders.create(title="Broken builds", text="Look into it and fix it when the cause is clear.", kind="github.build",
                          filters={"repo": "garden-plan"}, may=[{"do": "start_work"}], effort="high", source="diablo")["id"]
    thanks = orders.create(title="Thank Alex", text="Thank Alex and say I will look at it tonight.", kind="mail", filters={"from": "alex@example.com"},
                           may=[{"do": "send_mail", "to": "sender"}], cap=2, notify=True)["id"]
    orders.act(thanks, "pause")
    board = orders.create(title="Cards for me", text="Say what the card asks of me and by when.", kind="connection.poll", filters={"text": "Alex"},
                          look={"tool": "notes-find_note", "arguments": {"words": "to do"}, "every": 30}, source="diablo")["id"]
    store.keep_look(board, day=polling.today(), count=11, at=now, next=now + 1800, ready=1, print=finding.print_of(store.get(board)["look"]))

    oven = hooks.create("Oven")["id"]
    hooks.sign(oven, "an-invented-key")
    for hook, state, title, ago in ((hooks.create("Doorbell")["id"], "taken", "Doorbell: Somebody is at the door", 900), (oven, "unused", "Oven: Preheated to 200", 9000), (oven, "signature", "", 4000)):
        with db.write() as conn:
            conn.execute("INSERT INTO order_calls (hook, at, state, title) VALUES (?, ?, ?, ?)", (hook, now - ago, state, title))
    orders.create(title="Who is there", text="Tell me who is at the door.", kind="web.hook", filters={"hook": "Doorbell"}, source="diablo")

    def ran(number, title, because, ago, state="done", kind="mail", **more):
        due = now - ago
        event = {"kind": kind, "key": f"{number}-{ago}", "title": because, "text": "", "fields": {}, "about": "", "proven": True, "at": due}
        schedules._add_run({**taking.row_of({**store.get(number), "title": title}, event, f"order-{number}-fake-{int(ago)}"), "due": due, "state": state,
                            "started": due + 1, "finished": due + 20, "attempt": 1, "hub": schedules.host(), **more})
        store.change(number, newest=event)

    ran(parcel, "Parcels on my list", "Mail from Example Shop: Your order has shipped", 2 * DAY, reply="The parcel from Example Shop is on your list, it comes on Thursday.")
    ran(parcel, "Parcels on my list", "Mail from Sample Books: On its way to you", 5000, reply="Two books from Sample Books are on your list, due tomorrow.")
    ran(build, "Broken builds", "Tests failed on main in example/garden-plan", DAY, kind="github.build",
        reply="The tests in garden-plan broke on a date in the new year. I have started work on it.")
    ran(build, "Broken builds", "Tests failed on main in example/garden-plan", 7000, "did_not_run", kind="github.build", error="the work it started on this is still going")
