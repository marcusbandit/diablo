"""What the charter says while this part is on, by its place in hub/charter.py, and the rules of its pack."""

from ...part import Passage

CHARTER = (Passage("weather", "Never call phone_status for the weather. "),)

PHONE = """; phone_command makes the phone act: navigation, routes with stops, alarms, timers, links, apps, calls, text drafts, media keys and saved recipes. Any "call X" is phone_command call with args {name}, never a contacts or web search. phone_hooks says what an app offers when he wants it added to you."""


def pack(on):
    return ("- His phone: phone_trip for the Google Maps trip that runs" + (", desk_call for a call that rings or runs at his desk" if on("desktop") else "")
            + (", room_camera to turn the camera in his room off or on and room_guard the guard that locks the desktop when somebody comes in" if on("camera") else "") + PHONE)
