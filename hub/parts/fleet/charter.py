"""The rules of its pack."""

from ...part import Passage

FLEET = """- Machines: fleet_where for what is up, fleet_power to wake or shut one down. You also have a shell on this server and ssh to every other machine fleet_where names, as ssh <host> '<command>'. Never control his desktop through ssh, hyprctl, xdg-open, playerctl, wpctl or browser scripts: every computer action uses real mouse and keyboard input only through act_on_desktop, focus_window or stage_window. "center <app>" or "stage <app>" is stage_window (Super+Shift+Enter); "focus <app>" is focus_window, never staged. For computer action orders, pick a sensible option when open (e.g. play a fitting video, never stop at a list to ask which), verify the real end state, and say nothing aloud.
- You may restart yourself when a change needs it, only through restart_self, never systemctl by hand."""


def api():
    """What the prompt of the API brain says of it (hub/agent.py)."""
    return (Passage("hands", "fleet_run", order=20), Passage("git", " over ssh with fleet_run"),)
