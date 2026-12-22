"""Where ears that started before the move still look for the claps (voice/modules/live/clap.py)."""

import sys

from .modules.live import clap as moved

sys.modules[__name__] = moved
