"""The connections of the fake hub. Every address is answered here, so nothing goes out: notes.example.com takes the
key `notes-key-123`, board.example.com takes any, calendar.example.com wants him to sign in at login.example.org (any code
is good), moved.example.com sends on, and every other one is down."""

import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tests import fakemcp, fakesignin  # noqa: E402


def tool(name, title, description, **asks):
    return {"name": name, "title": title, "description": description,
            "inputSchema": {"type": "object", "properties": {key: {"type": "string", "description": words} for key, words in asks.items()}}}


NOTES = [tool("find_note", "Find a note", "Finds the notes that hold these words.", words="what to look for"),
         tool("add_note", "Add a note", "Writes a new note and answers with its number.", text="the note"),
         tool("delete_note", "Delete a note", "Deletes a note for good.", number="which one")]
BOARD = [tool("list_cards", "List the cards", "Every open card with its column and its due date."),
         tool("move_card", "Move a card", "Moves a card to another column.", card="which card", column="where to")]
CALENDAR = [tool("list_days", "Look at the calendar", "What is on these days.", first="from", last="to"),
            tool("add_event", "Add an event", "Puts something in the calendar.", title="what", day="when")]


class Calendar(fakesignin.Service):
    """Says yes to every code, since nobody opens its page."""

    def tokens(self, form):
        if form["grant_type"] == "authorization_code":
            form = {"grant_type": "refresh_token", "refresh_token": f"refresh-token-{self.number}"}
        return super().tokens(form)


calendar = Calendar(CALENDAR, home="https://calendar.example.com")
servers = {"notes.example.com": fakemcp.Server(NOTES, wants={"authorization": "Bearer notes-key-123"}), "board.example.com": fakemcp.Server(BOARD)}


def answer(request):
    if request.url.host == "moved.example.com":
        return httpx.Response(302, headers={"Location": "https://notes.example.com/mcp"})
    if request.url.host in ("calendar.example.com", "login.example.org"):
        return calendar(request)
    return servers[request.url.host](request) if request.url.host in servers else httpx.Response(503)


def ready():
    from hub.parts.connections import addresses, servers as links

    addresses.resolved = lambda host: []
    links.transport = httpx.MockTransport(answer)


def seed():
    from hub.parts.connections import asking, keyring, servers as links, store

    store.add("notes", "Notes", store.HTTP, "https://notes.example.com/mcp", "bearer")
    keyring.put("notes", "https://notes.example.com/mcp", "notes-key-123")
    store.add("board", "Task board", store.HTTP, "https://board.example.com/mcp", "none")
    store.add("weather", "Weather station", store.HTTP, "https://weather.example.com/mcp", "none")
    for connection_id in ("notes", "board", "weather"):
        links.check(connection_id)
    store.set_gate("notes", ["find_note"], store.ALLOW)
    store.set_gate("notes", ["delete_note"], store.BLOCKED)
    store.set_gate("board", ["list_cards"], store.ALLOW)
    servers["board.example.com"].tools[0]["description"] = "Every card with its column, its due date and who has it."
    links.check("board")
    asking.propose(store.add("files", "Photo folder", store.STDIO, '["photo-server", "--folder", "holiday pictures"]', "none", enabled=False))
