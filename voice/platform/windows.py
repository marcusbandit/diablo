"""Windows: a stub. Every seam is the null one until someone writes it."""

from .null import NullPlatform


class Windows(NullPlatform):
    name = "windows"
