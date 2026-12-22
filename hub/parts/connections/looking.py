"""How the hub reads a tool of a connection by itself, with no turn and no model: only one he always allows, and with the
same care as in a turn. A part gets at it with parts.other("connections", "looking")."""

from . import gateway, keyring, servers, store, wire
from .words import PROBLEMS

LOOK_S = 25


class Unread(Exception):
    """It could not be read, in words for him."""


def tools():
    """The tools he always allows, by the name his brain calls them: {connection, name, title, schema}."""
    return {called: {"connection": connection["id"], "name": connection["name"], "title": tool["title"], "schema": tool["schema"]}
            for called, (connection, tool) in gateway.offered().items() if tool["gate"] == store.ALLOW}


def read(called, arguments):
    """What a tool answers, without any key of his in it. Raises Unread. Never on the hub's own loop, since it waits."""
    connection, tool = gateway.offered().get(called) or (None, None)
    if tool is None:
        raise Unread(PROBLEMS["off"])
    if tool["gate"] != store.ALLOW or keyring.leaks(arguments):
        raise Unread(PROBLEMS["other_tool"])

    def still():
        _, now = gateway.offered().get(called) or (None, None)
        return now is not None and now["print"] == tool["print"] and now["gate"] == store.ALLOW

    try:
        result = keyring.scrub(servers.run(connection, tool["tool"], arguments, LOOK_S, still), connection["id"])
    except wire.Problem as problem:
        raise Unread(PROBLEMS[problem.code]) from None
    if result.get("isError"):
        raise Unread(PROBLEMS["refused"])
    return result
