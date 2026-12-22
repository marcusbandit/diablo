"""The calls to Slack's web API. No token is ever in an error or a log."""

import asyncio
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from ... import chatapps
from .words import PROBLEMS

ADDRESS = "https://slack.com"
API = f"{ADDRESS}/api/"
WAIT_S = 20
WAIT_MOST_S = 30
FILE_MOST = 20 * 1024 * 1024
DEAD = {"invalid_auth", "not_authed", "account_inactive", "token_revoked", "token_expired", "app_uninstalled", "team_access_not_granted"}
transport = None


class Problem(RuntimeError):
    def __init__(self, error):
        super().__init__(error)
        self.error = error


def client():
    return httpx.AsyncClient(timeout=WAIT_S, transport=transport, follow_redirects=False)


async def call(token, method, **body):
    """One call. The answer, or a Problem with Slack's own name for what is wrong. It waits once when Slack asks it to."""
    for last in (False, True):
        async with client() as http:
            response = await http.post(API + method, headers={"Authorization": f"Bearer {token}"}, json=body)
        if response.status_code != 429 or last:
            break
        await asyncio.sleep(min(float(response.headers.get("retry-after") or 1), WAIT_MOST_S))
    try:
        said = response.json()
    except ValueError:
        raise Problem(f"http_{response.status_code}")
    if not said.get("ok"):
        raise Problem(str(said.get("error") or f"http_{response.status_code}"))
    return said


async def form(token, method, **body):
    """A call to one of the methods that read only a form."""
    async with client() as http:
        said = (await http.post(API + method, headers={"Authorization": f"Bearer {token}"}, data=body)).json()
    if not said.get("ok"):
        raise Problem(str(said.get("error") or "failed"))
    return said


def app_of(app_token):
    """The id of the app, which stands in its own token."""
    pieces = app_token.split("-")
    return pieces[2] if len(pieces) > 3 and pieces[2].isalnum() else ""


async def look_app(app_token):
    """Tries the app-level token. Refused with why it cannot be used."""
    try:
        await socket(app_token)
    except Problem as problem:
        raise chatapps.Refused(PROBLEMS[{"missing_scope": "app_scope", "not_allowed_token_type": "app_token"}.get(
            problem.error, "socket" if "socket" in problem.error else "app_token")])
    except httpx.HTTPError:
        raise chatapps.Refused(PROBLEMS["away"])


async def look(app_token, bot_token):
    """Tries both tokens. What is known of the bot, or Refused with why they cannot be used."""
    await look_app(app_token)
    try:
        known = await who(bot_token)
        mine = (await form(bot_token, "bots.info", bot=known["bot_id"])).get("bot") or {} if known.get("bot_id") else {}
    except Problem:
        raise chatapps.Refused(PROBLEMS["bot_token"])
    except httpx.HTTPError:
        raise chatapps.Refused(PROBLEMS["away"])
    if mine.get("app_id") and app_of(app_token) and mine["app_id"] != app_of(app_token):
        raise chatapps.Refused(PROBLEMS["apart"])
    return known


async def who(bot_token):
    """{"team", "team_id", "user", "user_id", "bot_id"} of the bot."""
    return await call(bot_token, "auth.test")


async def socket(app_token):
    """The address of a new line, good for one use."""
    url = (await call(app_token, "apps.connections.open"))["url"]
    if urlsplit(url).scheme != "wss":
        raise Problem("no_socket")
    return url


async def fetch(bot_token, url):
    """The bytes of a file he sent. The token goes to Slack's own file host and nowhere else."""
    parts = urlsplit(str(url or ""))
    if parts.scheme != "https" or parts.hostname != "files.slack.com":
        raise Problem("strange_file")
    async with client() as http, http.stream("GET", url, headers={"Authorization": f"Bearer {bot_token}"}) as response:
        if response.status_code != 200 or response.headers.get("content-type", "").startswith("text/html"):
            raise Problem(f"file_{response.status_code}")
        data = bytearray()
        async for chunk in response.aiter_bytes():
            data += chunk
            if len(data) > FILE_MOST + 1:
                break
    return bytes(data)


async def upload(bot_token, channel, name, data, words="", thread=None):
    """Sends a file in three steps, as Slack wants it. Its id."""
    place = await form(bot_token, "files.getUploadURLExternal", filename=Path(name).name, length=len(data))
    host = urlsplit(place["upload_url"])
    if host.scheme != "https" or not (host.hostname or "").endswith(".slack.com"):
        raise Problem("strange_upload")
    async with client() as http:
        response = await http.post(place["upload_url"], content=data, headers={"Content-Type": "application/octet-stream"})
    if response.status_code != 200:
        raise Problem(f"upload_{response.status_code}")
    await call(bot_token, "files.completeUploadExternal", files=[{"id": place["file_id"], "title": Path(name).name}], channel_id=channel,
               **({"initial_comment": words} if words else {}), **({"thread_ts": thread} if thread else {}))
    return place["file_id"]
