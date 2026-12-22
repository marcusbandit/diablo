"""The rules of its pack."""

from ...part import Passage

BAN = " Never control his desktop through ssh, hyprctl, xdg-open, playerctl, wpctl or browser scripts"
DESK = """: every computer action uses real mouse and keyboard input only through act_on_desktop, focus_window or stage_window. "center <app>" or "stage <app>" is stage_window (Super+Shift+Enter); "focus <app>" is focus_window, never staged. For computer action orders, pick a sensible option when open (e.g. play a fitting video, never stop at a list to ask which), verify the real end state, and say nothing aloud."""
RESTART = """
- You may restart yourself when a change needs it, only through restart_self, never systemctl by hand."""


def pack(on):
    looks = on("fleetview")
    return ("- Machines: " + ("fleet_where for what is up, fleet_power to wake or shut one down. " if looks else "")
            + "You " + ("also " if looks else "") + "have a shell on this server and ssh to every other machine " + ("fleet_where names" if looks else "of his")
            + ", as ssh <host> '<command>'." + BAN + (DESK if on("desktop") else ".") + RESTART)


def api():
    """What the prompt of the API brain says of it (hub/agent.py)."""
    return (Passage("hands", "fleet_run", order=20), Passage("git", " over ssh with fleet_run"),)


def fleet_lines():
    """The machines of the fleet that no T3 line names, with their notes (hub/fleet.py)."""
    from ... import components, fleet

    if not components.on("fleet"):
        return ""
    extra = [box.host for box in fleet.boxes() if box.roles == ("other",) and not box.t3]
    if not extra:
        return ""
    found = fleet.notes()
    notes = "; ".join(f"{h}: {found[h]}" for h in extra if found.get(h))
    return f"More fleet hosts on this box: {', '.join(extra)}." + (f" Notes: {notes}." if notes else "")
