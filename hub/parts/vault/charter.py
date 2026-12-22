"""What the charter says while this part is on, by its place in hub/charter.py."""

from ...part import Passage

CHARTER = (
    Passage("tools", """- The brain_ tools read and write the shared Obsidian vault: terse notes, one idea each.""", order=10),
)


def api():
    """What the prompt of the API brain says of it (hub/agent.py)."""
    return (Passage("memory", "Your memory is a shared Obsidian vault of plain markdown notes kept together with the other "
                    "agents. Home is the router: read it, then the Core notes, to know who you are and the vault "
                    "rules. Before answering about the fleet, the projects, past decisions or {owner}'s preferences, "
                    "search the vault with brain_search and read the notes with brain_read. Write a short line to "
                    "the daily log with brain_log when something worth remembering happened. Never claim the vault "
                    "as yours alone."),)
