"""The hands: diablo-hands reads and presses what is on the screen for the hub (voice/hands.py, docs/hands.md)."""

from ..need import capability

ID = "hands"
TITLE = "Hands on the screen"
NEEDS = (capability("windows"), capability("input"))
