"""Where ears that started before the move still look for the near misses (voice/modules/nearmiss/nearmiss.py)."""

import sys

from .modules.nearmiss import nearmiss as moved

sys.modules[__name__] = moved
