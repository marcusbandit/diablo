"""The browser of the fake hub. Setting it up takes a moment and always works on `sparebox`; `lapbox` is off.

With FAKE_BROWSER set to the address of web/dev/fakebrowserbox.py it is set up already and drives that one, a real Chrome."""

import os
import time

import httpx


KEY = "a-key-of-the-fake-browser"


def ready():
    from hub import components, settings
    from hub.parts.browser import link, setup

    def run(name):
        time.sleep(2.5)
        if name == "lapbox":
            raise link.Problem("box_away")
        return {"address": "http://127.0.0.1:9", "key": KEY}

    logins = [{"site": "example.com", "since": time.time() - 9 * 86400, "used": time.time() - 420}, {"site": "tickets.example.org", "since": time.time() - 86400, "used": time.time() - 7600}]

    def answer(request):
        time.sleep(1.2 if request.url.path == "/start" else 0.2)
        if request.url.path == "/forget":
            logins[:] = [each for each in logins if each["site"] not in request.content.decode()]
        return httpx.Response(200, json={"stopped": True, "logins": logins, "site": "garden.example.com"})

    boxes = ["sparebox", "lapbox"]
    setup.boxes = lambda: boxes
    setup.his = lambda name: name in boxes
    link.box = lambda: settings.get("browser.box") or boxes[0]
    if at := os.environ.get("FAKE_BROWSER"):
        from hub.parts.connections import keyring

        keyring.put(link.KEYS, at, KEY)
        settings.set_setting("browser.address", at)
        settings.set_setting("browser.version", setup.version())
        components.forget()
        return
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
