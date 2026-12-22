"""One request to a calendar service, with an end and a size."""

from urllib.parse import urljoin, urlsplit

import httpx

from ... import webline
from ..connections import addresses
from ..connections.wire import Deadline, Problem, read

CALL_S = 25
BYTES_MOST = 16 * 1024 * 1024
HOPS = 4
STATUS = {401: "key", 403: "not_allowed", 404: "gone", 409: "changed", 410: "gone", 412: "changed", 429: "busy"}
transport = None


def near(address, other):
    """Whether two addresses are of one service: the same host, or one beside it, such as p01-caldav.example.com and caldav.example.com."""
    one, two = (urlsplit(each) for each in (address, other))
    if one.hostname == two.hostname and one.port == two.port:
        return True
    under = (one.hostname or "").partition(".")[2]
    return two.scheme == "https" and "." in under and (two.hostname or "").endswith(f".{under}")


def call(method, address, *, home="", follow=False, fine=(200, 201, 202, 204, 207), seconds=CALL_S, why=None, **given):
    """(address it ended at, headers, body). home is the address the key was given for: with it, the key goes nowhere else. why(status, answer) may
    know better than the status what a refusal means. Raises Problem."""
    deadline = Deadline(seconds)
    for _ in range(HOPS):
        address = addresses.address(address, his=False)
        if home and not near(home, address):
            raise Problem("strange")
        status, headers, body = _once(method, address, addresses.at_home(home or address, deadline), deadline, given)
        if status in (301, 302, 303, 307, 308) and follow and headers.get("location"):
            address = urljoin(address, headers["location"])
            continue
        if status in fine:
            return address, headers, body
        raise Problem((why and why(status, said(body))) or STATUS.get(status, "away" if status >= 500 else "moved" if status < 400 else "refused"))
    raise Problem("moved")


def said(body):
    """The JSON object of an answer, an empty one for anything else."""
    try:
        found = read(body)
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def _once(method, address, home, deadline, given):
    left = deadline.left()
    try:
        with webline.within(deadline, public=not home), httpx.Client(follow_redirects=False, trust_env=False, transport=transport or webline.Transport()) as client:
            with client.stream(method, address, timeout=httpx.Timeout(left, connect=min(left, 6)), **{**given, "headers": {"User-Agent": "diablo-hub", **given.get("headers", {})}}) as reply:
                body = bytearray()
                for chunk in reply.iter_bytes(65536):
                    body += chunk
                    if len(body) > BYTES_MOST:
                        raise Problem("large")
                    deadline.left()
                return reply.status_code, reply.headers, bytes(body)
    except httpx.TimeoutException:
        raise Problem("slow") from None
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
        raise Problem("away") from None
