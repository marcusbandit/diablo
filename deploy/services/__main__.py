import sys
from pathlib import Path

from . import SERVICES, units

DEPLOY = Path(__file__).resolve().parent.parent


def main(args):
    if args == ["--write"]:
        for name, text in units().items():
            (DEPLOY / name).write_text(text)
        return 0
    if args:
        print("usage: python3 -m deploy.services [--write]", file=sys.stderr)
        return 2
    for one in SERVICES:
        print(f"{one.name:<19} {one.box:<8} {one.by:<28} {', '.join(one.needs)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
