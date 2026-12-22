"""Where ears that started before the move still look for a live session (voice/modules/live/live.py)."""

import sys

from .modules.live import live as moved

if __name__ == "__main__":
    sys.exit(moved.main())

sys.modules[__name__] = moved
