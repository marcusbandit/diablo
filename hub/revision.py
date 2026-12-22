"""Which commit this hub runs."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def revision(root=None):
    """The commit, as ship-hub.sh or a previous autoship wrote it."""
    try:
        return ((root or ROOT) / "hub" / "REVISION").read_text().strip()
    except OSError:
        return ""
