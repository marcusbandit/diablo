"""The hosts there are. A new one is a file like cloudflare.py and a name here."""

from .cloudflare import Cloudflare
from .hosts import Problem


def every():
    return {host.id: host for host in (Cloudflare(),)}


def of(host_id):
    found = every().get(host_id)
    if found is None:
        raise Problem("off")
    return found
