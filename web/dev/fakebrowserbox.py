"""The real browser service for the fake hub, with the invented sites of tests/fakesites.py as its whole internet.

    python web/dev/fakebrowserbox.py --port 8763
    FAKE_BROWSER=http://127.0.0.1:8763 python web/dev/fakehub.py

It needs Chrome, bwrap and hub/parts/browser/box/requirements.txt."""

import argparse
import asyncio
import socket
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import fakesites  # noqa: E402
from hub.parts.browser.box import outside, service, window  # noqa: E402

KEY = "a-key-of-the-fake-browser"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8763)
    port = parser.parse_args().port
    with fakesites.served() as sites, tempfile.TemporaryDirectory(prefix="fakebrowser-") as home, socket.create_server(("127.0.0.1", port)) as listening:
        print(f"fake browser box on http://127.0.0.1:{port}", flush=True)
        asyncio.run(service.run(service.Desk(window.Window(home, outside.WayOut(look_up=sites.look_up, connect=sites.connect, own=list), plain=True), KEY), listening))


if __name__ == "__main__":
    main()
