"""The calls to Discord's API as a bot. No token is ever in an error or a log."""

import asyncio
import json
from urllib.parse import urlsplit

import httpx

ADDRESS = "https://discord.com"
API = f"{ADDRESS}/api/v10"
AGENT = "DiscordBot (https://example.com, 1)"
FILE_HOSTS = {"cdn.discordapp.com", "media.discordapp.net"}
FILE_MOST = 20 * 1024 * 1024
WAIT_S = 20
WAIT_MOST_S = 30
VOICE = 1 << 13
NO_PREVIEWS = 1 << 2
ONLY_HIM = 1 << 6
NOBODY = {"parse": []}
Away = httpx.HTTPError
transport = None


class Problem(RuntimeError):
    def __init__(self, status, code=0):
        super().__init__(f"{status} {code}")
        self.status, self.code = status, code


def client():
    return httpx.AsyncClient(timeout=WAIT_S, transport=transport, follow_redirects=False)


async def call(token, method, path, body=None, file=None):
    """One call. The answer, or a Problem. It waits once when Discord asks it to. file is (name, bytes, type), sent along with the body."""
    headers = {"User-Agent": AGENT, **({"Authorization": f"Bot {token}"} if token else {})}
    if file is None:
        sent = {"json": body} if body is not None else {}
    else:
        sent = {"data": {"payload_json": json.dumps(body)}, "files": {"files[0]": file}}
    for last in (False, True):
        async with client() as http:
            response = await http.request(method, API + path, headers=headers, **sent)
        if response.status_code != 429 or last:
            break
        await asyncio.sleep(min(float(response.headers.get("retry-after") or 1), WAIT_MOST_S))
    try:
        said = response.json() if response.content else {}
    except ValueError:
        said = {}
    if response.status_code >= 400:
        raise Problem(response.status_code, said.get("code") or 0 if isinstance(said, dict) else 0)
    return said


async def who(token):
    """{"id", "username", "bot"} of the bot."""
    return await call(token, "GET", "/users/@me")


async def application(token):
    """The id of the app the bot belongs to."""
    return str((await call(token, "GET", "/applications/@me"))["id"])


async def gateway(token):
    """Where a new line opens."""
    return (await call(token, "GET", "/gateway/bot"))["url"]


async def offer(token, app_id, commands):
    """The / commands of the bot, in a chat with it and in a server."""
    await call(token, "PUT", f"/applications/{app_id}/commands", [
        {"name": name, "description": words, "type": 1, "contexts": [0, 1], "integration_types": [0]} for name, words in commands.items()])


async def post(token, channel, body, file=None):
    """A message. Nobody is called by it, whatever it quotes. Its id."""
    return str((await call(token, "POST", f"/channels/{channel}/messages", {**body, "allowed_mentions": NOBODY}, file))["id"])


async def change(token, channel, message, body):
    await call(token, "PATCH", f"/channels/{channel}/messages/{message}", {**body, "allowed_mentions": NOBODY})


async def typing(token, channel):
    await call(token, "POST", f"/channels/{channel}/typing")


async def receipt(interaction, kind, **data):
    """Tells Discord that a tap or a command came in, which it wants within three seconds."""
    await call("", "POST", f"/interactions/{interaction['id']}/{interaction['token']}/callback", {"type": kind, **({"data": data} if data else {})})


async def finish(interaction, text):
    """What a command says, in the place its receipt held."""
    await call("", "PATCH", f"/webhooks/{interaction['application_id']}/{interaction['token']}/messages/@original", {"content": text, "allowed_mentions": NOBODY})


async def fetch(url):
    """The bytes of a file he sent. The address holds its own right to it, so no token goes along."""
    parts = urlsplit(str(url or ""))
    if parts.scheme != "https" or parts.hostname not in FILE_HOSTS:
        raise Problem(0)
    async with client() as http, http.stream("GET", url) as response:
        if response.status_code != 200:
            raise Problem(response.status_code)
        data = bytearray()
        async for chunk in response.aiter_bytes():
            data += chunk
            if len(data) > FILE_MOST + 1:
                break
    return bytes(data)
