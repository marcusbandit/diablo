"""The browser of the fake hub. Setting it up takes a moment and always works on `sparebox`; `lapbox` is off."""

import time

import httpx


def ready():
    from hub import settings
    from hub.parts.browser import link, setup

    def run(name):
        time.sleep(2.5)
        if name == "lapbox":
            raise link.Problem("box_away")
        return {"address": "http://127.0.0.1:9", "key": "a-key-of-the-fake-browser"}

    def answer(request):
        time.sleep(1.2 if request.url.path == "/start" else 0.2)
        return httpx.Response(200, json={"stopped": True})

    boxes = ["sparebox", "lapbox"]
    setup.boxes = lambda: boxes
    setup.his = lambda name: name in boxes
    link.box = lambda: settings.get("browser.box") or boxes[0]
    real = link.ask
    setup.run = run
    link.ask = lambda *a, **k: real(*a, **{**k, "transport": httpx.MockTransport(answer)})


def seed():
    from hub.parts.browser import store

    now = time.time()
    for before, address, title in ((93000, "https://garden.example.com/", "Garden club"), (7600, "https://swim.example.com/opening-hours", "Opening hours"),
                                   (420, "https://trains.example.com/times", "Departures from the central station, platforms and delays")):
        store.opened("main", address, title, now - before)
    store.add_yes("q-fake-yes", "main", "a-sum", "garden.example.com", "Cancel plan")
    store.use("q-fake-yes")
