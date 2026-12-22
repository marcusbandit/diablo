"""Where a page can go. Everything else in this part knows a host only by these calls:

    id, name, token_page        how it is called, and where he makes a token for it
    connect(token)              looks at a token and says whose it is, a Place
    put(place, token, name, page, headers, new)    puts one file online under a name, or replaces it
    remove(place, token, name)  takes it down
    address(place, name)        where people find it

A name gets an origin of its own. Problem means that nothing changed; Unsure that it may have.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Place:
    account: str
    home: str


class Problem(Exception):
    """Why it did not happen, by the names of words.py."""

    def __init__(self, code, detail=""):
        super().__init__(code)
        self.code, self.detail = code, detail


class Unsure(Exception):
    """The host did not say how it went."""


def every():
    from .cloudflare import Cloudflare

    return {host.id: host for host in (Cloudflare(),)}


def of(host_id):
    found = every().get(host_id)
    if found is None:
        raise Problem("off")
    return found
