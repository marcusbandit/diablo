"""python3 -m voice.modules [--json]: the desk's modules, on, switched off, or what each still needs."""

import json
import sys

from . import states


def main(argv):
    rows = list(states().values())
    if "--json" in argv:
        print(json.dumps(rows))
        return 0
    for row in rows:
        lacks = "; ".join(one["needs"] for one in row["needs"] if not one["met"])
        print(f"{row['id']:<10} {'on' if row['on'] else 'off' if not row['enabled'] else 'needs ' + lacks}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
