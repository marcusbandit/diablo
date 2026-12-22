"""Where ears that started before the move still look for their end of a live session (voice/modules/live/livedesk.py)."""

import sys

from .modules.live import livedesk as moved

sys.modules[__name__] = moved
