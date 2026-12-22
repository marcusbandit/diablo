"""Where the bridge tells what came in: a small listener on this machine alone, which takes nothing without the bridge's signature."""

import asyncio
import contextlib
import hashlib
import hmac
import json
import logging

logger = logging.getLogger(__name__)

HEAD_MOST = 16 * 1024
BODY_MOST = 2 * 1024 * 1024
WAIT_S = 20
SIGNED = "x-hub-signature-256"


def signature(secret, body):
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


async def request(reader):
    """(headers by their small name, body) of one request, or ValueError."""
    head = (await reader.readuntil(b"\r\n\r\n")).decode("latin-1").split("\r\n")
    headers = {name.strip().lower(): value.strip() for name, _, value in (line.partition(":") for line in head[1:]) if name}
    size = int(headers.get("content-length") or -1)
    if not 0 <= size <= BODY_MOST:
        raise ValueError("no size, or too big")
    return headers, await reader.readexactly(size)


@contextlib.asynccontextmanager
async def listening(secret, told):
    """The address the bridge calls while this is open. told(event) gets each one that carries the right signature."""
    async def serve(reader, writer):
        status = "400 Bad Request"
        try:
            async with asyncio.timeout(WAIT_S):
                headers, body = await request(reader)
            if hmac.compare_digest(headers.get(SIGNED, "").encode(), signature(secret, body).encode()):
                event = json.loads(body)
                if isinstance(event, dict):
                    told(event)
                    status = "200 OK"
            else:
                status = "401 Unauthorized"
        except (ValueError, TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, ConnectionError):
            pass
        with contextlib.suppress(ConnectionError):
            writer.write(f"HTTP/1.1 {status}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode())
            await writer.drain()
        writer.close()

    server = await asyncio.start_server(serve, "127.0.0.1", 0, limit=HEAD_MOST)
    try:
        yield f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/"
    finally:
        server.close()
