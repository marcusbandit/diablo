"""diablo-guard: turns the room guard on or off, or says how it stands. docs/room-guard.md."""

import argparse
import sys
import time

from guard import service


def lines(status):
    """What the guard says of itself, for a terminal."""
    if not status["on"]:
        return ["off"]
    out = [f"on, {'armed' if status['armed'] else 'not armed'}: {status['why']}"]
    out.append(f"phone: {status['phone']}")
    out.append(f"room: {'%d inside' % status['inside'] if status['sees'] else 'too dark to see' if status['dark'] else 'cannot see'}")
    last = status.get("last")
    if last:
        when = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(last["at"]))
        out.append(f"last entry: {when}, screen {last['lock']} in {last['took_s']} s, {'told' if last['told'] else 'not told'}")
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(prog="diablo-guard", description="The room guard.")
    parser.add_argument("action", choices=("on", "off", "status"), nargs="?", default="status")
    action = parser.parse_args(argv).action
    settings = service.Settings()
    url = f"http://{settings.bind or service.tailscale_ip() or '127.0.0.1'}:{settings.port}"
    try:
        status = service.ask(f"{url}/status") if action == "status" else service.ask(f"{url}/power", {"on": action == "on"})
    except (OSError, ValueError) as error:
        print(f"the room guard does not answer: {error}", file=sys.stderr)
        return 1
    print("\n".join(lines(status)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
