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
            tool("add_event", "Add an event", "Puts something in the calendar.", what="what", day="when")]


class Calendar(fakesignin.Service):
    """Says yes to every code, since nobody opens its page."""

    def tokens(self, form):
        if form["grant_type"] == "authorization_code":
            form = {"grant_type": "refresh_token", "refresh_token": f"refresh-token-number-{self.number}"}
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

    addresses.resolved = lambda host, deadline: []
    links.transport = fakemcp.transport(answer)


def seed():
    from hub.parts.connections import asking, keyring, servers as links, store

    store.add("Notes", store.HTTP, "https://notes.example.com/mcp", "bearer")
    keyring.put("notes", "https://notes.example.com/mcp", "notes-key-123")
    store.add("Task board", store.HTTP, "https://board.example.com/mcp", "none")
    store.add("Weather station", store.HTTP, "https://weather.example.com/mcp", "none")
    for connection_id in ("notes", "task_board", "weather_station"):
        links.check(connection_id)
    seen = {tool["tool"]: tool["print"] for tool in store.tools()}
    store.set_gate("notes", ["find_note"], store.ALLOW, seen)
    store.set_gate("notes", ["delete_note"], store.BLOCKED)
    store.set_gate("task_board", ["list_cards"], store.ALLOW, seen)
    servers["board.example.com"].tools[0]["description"] = "Every card with its column, its due date and who has it."
    links.check("task_board")
    from hub import db, questions
    from hub.parts.connections import gateway

    gateway.use("notes-add_note", {"text": "Water the fern\nand the cactus", "tags": ["plants", "home"], "due": "2027-01-04"}, gateway.Turn(conv="notes-demo"))
    db.add_message("fleet", "assistant", "I will note it down once you say yes.", {"section": "projects", "objects": [questions.public(questions.pending("notes-demo")[0])]})
    asking.propose(store.add("Photo folder", store.STDIO, '["photo-server", "--folder", "holiday pictures"]', "none", enabled=False))
