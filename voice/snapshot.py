"""One look at the desk through the platform seams (docs/platform.md): windows, players, lock and idle.

take() hands back a Desk. A part is read the first time it is asked for and kept, so everybody who
shares a Desk sees the same moment and nobody waits for a part he does not use. Standard library
only: voice/quiet.py runs on the system python.
"""

from dataclasses import dataclass
from functools import cached_property

from .platform import Platform, standing


@dataclass(frozen=True)
class Desk:
    """active, windows and monitors are the compositor's own answers, None when it gave none. players
    are the ones with something loaded, by name; statuses is every player instance. locked and
    idle_s are None when unknown: a lock nobody could read is not "unlocked"."""

    platform: Platform
    timeout: float = 10
    instance: int | None = None

    def _look(self, part):
        return self.platform.windows.look(part, timeout=self.timeout, instance=self.instance)

    @cached_property
    def active(self):
        return self._look("active")

    @cached_property
    def windows(self):
        return self._look("windows")

    @cached_property
    def monitors(self):
        return self._look("monitors")

    @cached_property
    def players(self):
        return self.platform.media.players()

    @cached_property
    def statuses(self):
        return self.platform.media.statuses()

    @cached_property
    def locked(self):
        return self.platform.lock.locked()

    @cached_property
    def idle_s(self):
        return self.platform.idle.idle_s()


def take(timeout=10, instance=None, platform=None):
    """A Desk, nothing read yet. timeout is how long the compositor gets for one part."""
    return Desk(platform or standing(), timeout, instance)
