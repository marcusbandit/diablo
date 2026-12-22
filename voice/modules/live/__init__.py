"""Speech control: a live session that acts on every sentence (voice/modules/live/livedesk.py, voice/modules/live/live.py), its claps and the
open microphone."""

from ...need import capability, module

ID = "live"
TITLE = "Speech control"
NEEDS = (capability("windows"), capability("input"), module("hands", "the hands on"))
