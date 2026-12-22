"""macOS: a stub. Every seam is the null one until someone writes it."""

from .null import NullPlatform


class MacOS(NullPlatform):
    name = "macos"
