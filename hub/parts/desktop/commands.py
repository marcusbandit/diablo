"""The plain commands he says at his desk: what Jev is asked about a line, and the act the ears run for it.

Both the hub and the ears read a line with this (voice/jevfast.py), so it imports nothing heavy. What each act does on
the desk is voice/commands.py.
"""

import re

from ... import jev, owner, parts, route

# Voice from the desktop carries the desktop as it was at the wake, so jev can pick a plain
# desktop command in the same call and the ears run it there, with no model in between.
CRITERIA = {
    "none": "anything else: a question, the lights, several things at once, or more than one plain desktop command",
    "close_window": "close, quit or kill a window or an app",
    "reopen_window": "reopen, open it again, bring back the window or app that was just closed",
    "focus_window": "focus, switch to, show me, bring up, go to or open a window or app that is already open, without staging it",
    "stage_window": "center or stage a window or app: put it on the stage, the centerpiece of his layout, like center T3 Code, stage it, center it",
    "workspace": "go to or switch to a workspace by its number",
    "move_to_workspace": "move the focused window to a workspace by its number",
    "play": "play, resume or unpause music or a video, or play one of the open players by name, like play Spotify",
    "pause": "pause or stop music or a video, music off, stop the music, silence the song",
    "next": "next song or track, skip this one",
    "previous": "previous song or track, the one before",
    "volume_up": "louder, turn the sound up, volume up",
    "volume_down": "quieter, turn the sound down, volume down",
    "mute": "mute the sound",
    "unmute": "unmute the sound, sound back on",
    "again": "again, more, once more, a bit more, keep going, do that again: repeat what was just done",
    "open_thread": "go to, open or show a T3 Code thread or chat, named or described by what it is about",
    "focus_left": "go left, the window to the left, previous window",
    "focus_right": "go right, the window to the right, next window",
    "focus_up": "go up, the window above",
    "focus_down": "go down, the window below",
    "fullscreen": "fullscreen the video or window, or leave fullscreen",
    "new_window": "a new window of this app",
    "terminal": "open a terminal, new terminal",
    "enter": "press enter, send it, submit, confirm",
    "escape": "press escape, cancel, get out of this",
    "tab": "press tab, next field",
    "backspace": "backspace, delete the last character",
    "delete_word": "delete the last word",
    "copy": "copy, copy that, copy this",
    "paste": "paste",
    "cut": "cut",
    "undo": "undo that, go back, take that back, put it back how it was",
    "redo": "redo",
    "select_all": "select all",
    "save": "save",
    "find": "find, search on this page",
    "new_tab": "new tab",
    "close_tab": "close this tab",
    "next_tab": "next tab",
    "previous_tab": "previous tab",
    "reopen_tab": "reopen the tab just closed",
    "reload": "reload or refresh the page",
    "scroll_up": "scroll up",
    "scroll_down": "scroll down",
    "page_up": "page up",
    "page_down": "page down",
    "top": "go to the top",
    "bottom": "go to the bottom",
    "click": "click, click this, click here",
    "double_click": "double click",
    "right_click": "right click",
}
WORKSPACE_CRITERIA = {str(n): f"workspace {n}" for n in range(1, 11)}
WORKSPACE_CRITERIA["none"] = "no workspace number said"
WINDOWS_MAX = 15
PLAYERS_MAX = 8


def questions(desktop):
    """The extra jev questions for a line spoken at the desktop: the command and its target.

    desktop is what the ears saw at the wake: {"windows": [{address, class, title,
    workspace, focused}], "players": [names]}. Window choices are w1, w2, ... in order.
    """
    windows = [w for w in (desktop or {}).get("windows") or [] if isinstance(w, dict)][:WINDOWS_MAX]
    window_criteria = {"focused": "this window, this app, it, or no window named"}
    for index, w in enumerate(windows):
        label = f"{w.get('class') or '?'}: {' '.join(str(w.get('title') or '').split())[:80]}"
        if w.get("focused"):
            label += " (focused now)"
        window_criteria[f"w{index + 1}"] = label
    player_criteria = {"any": "no player named"}
    for name in [str(p) for p in (desktop or {}).get("players") or [] if p][:PLAYERS_MAX]:
        player_criteria[name] = name.split(".")[0]
    threads = [t for t in (desktop or {}).get("threads") or [] if isinstance(t, dict)]
    extra = {}
    if threads:
        thread_criteria = {"none": "no thread named or described"}
        for index, t in enumerate(threads):
            thread_criteria[f"t{index + 1}"] = f"{t.get('title')} ({t.get('status')})"
        extra["thread"] = {"type": "choice", "criteria": thread_criteria, "instructions": (
            "Which T3 Code thread the new line means, by its title or what it is about; "
            "working means running")}
    return extra | {
        "desktop": {"type": "choice", "criteria": CRITERIA, "instructions": (
            "Is the new line one plain command for his computer that Diablo can do at once without thinking")},
        "window": {"type": "choice", "criteria": window_criteria,
                   "instructions": "Which open window or app the new line means"},
        "workspace": {"type": "choice", "criteria": WORKSPACE_CRITERIA,
                      "instructions": "The workspace number the new line says, if any"},
        "player": {"type": "choice", "criteria": player_criteria,
                   "instructions": "The music or video player the new line names, if any"},
    }


# Whisper over music writes "play Spotify" as "Chase, Spotify." (2026-11-13). Told how the
# line was heard and whether each player plays, Jev reads that as play: 0.45 to 0.71 in a probe.
HEARD = ("He said it out loud and Whisper wrote it down, often over music, so a word can come out wrong:"
         " a short line naming a player or the music with one odd word in front (Chase, Pulse, Pace, Lay,"
         " Place, Paws) is almost always play or pause.")


def note(desktop):
    """How the line was heard and what each player is doing, for Jev's state."""
    status = {str(name): state for name, state in ((desktop or {}).get("status") or {}).items()
              if isinstance(state, str) and state}
    apps = [name.split(".")[0] for name in status]
    # Short names read best; two instances of one app keep their full names to stay apart.
    playing = [f"{name if apps.count(name.split('.')[0]) > 1 else name.split('.')[0]} is {state}"
               for name, state in status.items()][:PLAYERS_MAX]
    return HEARD + (" Players now: " + ", ".join(playing) + "." if playing else "")


def control(text, desktop, timeout=None):
    """Jev on a speech control line: only the desktop questions, so the input stays small.

    Returns the choices with confidences and "ms", or None when Jev has no key, is slow or
    fails. Nothing is written to any conversation.
    """
    key = jev._key()
    if not key or not str(text or "").strip():
        return None
    asked = questions(desktop)
    recent = [" ".join(str(r).split())[:90] for r in (desktop or {}).get("recent") or [] if str(r).strip()][-4:]
    state = f"{owner.called()} is driving his computer by voice. " + note(desktop)
    if recent:
        state += " Just before this, Diablo did, oldest first: " + "; ".join(recent) + "."
    state += " New line he said: " + str(text)[:600]
    return jev.ask(state, asked, key, timeout, origin="jev control")


WINDOW = ("close_window", "focus_window", "stage_window")
WORKSPACE = ("workspace", "move_to_workspace")
MEDIA = ("play", "pause", "next", "previous")
SOUND = ("volume_up", "volume_down", "mute", "unmute")
WORDS = 12
# Keys, tabs, scrolling, clicks and window moves: (action, what was done). The ears map each
# to a key combo or a pointer action in voice/commands.py.
KEY_SAID = {
    "focus_left": "moved left", "focus_right": "moved right", "focus_up": "moved up",
    "focus_down": "moved down", "fullscreen": "toggled fullscreen", "new_window": "opened a new window",
    "terminal": "opened a terminal",
    "enter": "pressed enter", "escape": "pressed escape", "tab": "pressed tab",
    "backspace": "pressed backspace", "delete_word": "deleted the last word", "copy": "copied",
    "paste": "pasted", "cut": "cut", "undo": "went back", "redo": "redid it", "select_all": "selected all",
    "save": "saved", "find": "opened find", "new_tab": "opened a new tab", "close_tab": "closed the tab",
    "next_tab": "went to the next tab", "previous_tab": "went to the previous tab",
    "reopen_tab": "reopened the tab", "reload": "reloaded", "scroll_up": "scrolled up",
    "scroll_down": "scrolled down", "page_up": "paged up", "page_down": "paged down",
    "top": "went to the top", "bottom": "went to the bottom", "click": "clicked",
    "double_click": "double clicked", "right_click": "right clicked",
}
# These can send a message or lose work, so they need Jev sure, like closing a window.
SURE = ("close_window", "close_tab", "enter")
MEDIA_SAID = {"play": "played {}", "pause": "paused {}", "next": "skipped to the next track on {}",
              "previous": "went back a track on {}"}
SOUND_SAID = {"volume_up": "turned the sound up", "volume_down": "turned the sound down",
              "mute": "muted the sound", "unmute": "unmuted the sound"}


def command(answer, text, desktop):
    """The desktop command for the ears to run, or None when the line is not plainly one.

    Jev must be sure enough of the command (the setting route.desktop_threshold, 0.8, to close a window, a tab or press enter,
    route.desktop_light_threshold, 0.6, for the rest), the line short unless it is music or sound, and the
    target clear: a named window jev is unsure of, or a workspace with no number, goes
    to Claude instead of a guess. A "new thread" line is never one: the hub makes that T3
    thread itself (hub/parts/t3/newthread.py), where a new tab or window would be a wrong guess.
    """
    if not answer or not desktop:
        return None
    if any(said(text) is not None for said in parts.hooks("new thread line")):
        return None
    action = answer.get("desktop")
    known = (WINDOW + WORKSPACE + MEDIA + SOUND + tuple(KEY_SAID)
             + ("reopen_window", "open_thread", "again"))
    if action not in known:
        return None
    # Closing or sending needs Jev sure; the rest is harmless and undone in a word.
    sure = (route.threshold("route.desktop_threshold", 0.8) if action in SURE
            else route.threshold("route.desktop_light_threshold", 0.6))
    if answer.get("desktop_confidence", 0) < sure:
        return None
    # A long line is usually more than one command, but a long music or sound line can be just
    # one: "play anything on Spotify, just press play" is play. It needs Jev at the sure bar,
    # since "pause Spotify and switch to Discord" must still go to Claude whole.
    if len(str(text or "").split()) > WORDS:
        if action not in MEDIA + SOUND:
            return None
        if answer.get("desktop_confidence", 0) < route.threshold("route.desktop_threshold", 0.8):
            return None
    act = {"kind": "desktop", "action": action}
    if action in WINDOW:
        windows = [w for w in desktop.get("windows") or [] if isinstance(w, dict)]
        choice, sure = answer.get("window") or "focused", answer.get("window_confidence", 0)
        keys = {f"w{index + 1}": w for index, w in enumerate(windows)}
        if choice == "focused":
            focused = next((w for w in windows if w.get("focused")), None)
            if action == "focus_window" or focused is None or sure < 0.5:
                return None
            window = focused
        elif choice in keys and sure >= (0.7 if action == "close_window" else 0.6):
            window = keys[choice]
        else:
            return None
        name = str(window.get("class") or "the window")
        act.update(window=str(window.get("address") or ""), name=name)
        act["did"] = {"close_window": f"closed {name}", "focus_window": f"switched to {name}",
                      "stage_window": f"put {name} on the stage"}[action]
        return act if act["window"] else None
    if action in WORKSPACE:
        number = answer.get("workspace")
        if not str(number).isdigit() or answer.get("workspace_confidence", 0) < 0.8:
            return None
        act["workspace"] = int(number)
        act["did"] = (f"switched to workspace {number}" if action == "workspace"
                      else f"moved the window to workspace {number}")
        return act
    if action in MEDIA:
        players = [str(p) for p in desktop.get("players") or []]
        player = answer.get("player")
        if player in players and answer.get("player_confidence", 0) >= 0.7:
            act["player"] = player
        act["did"] = MEDIA_SAID[action].format(player.split(".")[0] if act.get("player") else "the player")
        return act
    if action in KEY_SAID:
        if action == "fullscreen":
            low_text = str(text or "").lower()
            if re.search(r"\b(?:window|browser|app|application)\b", low_text):
                act["target"] = "window"
            elif re.search(r"\b(?:video|player|stream|clip)\b", low_text):
                act["target"] = "video"
            else:
                act["target"] = "auto"
        act["did"] = KEY_SAID[action]
        return act
    if action == "open_thread":
        threads = [t for t in desktop.get("threads") or [] if isinstance(t, dict)]
        keys = {f"t{index + 1}": t for index, t in enumerate(threads)}
        chosen = keys.get(answer.get("thread"))
        if chosen is None or answer.get("thread_confidence", 0) < 0.5 or not chosen.get("open"):
            return None
        act.update(link=chosen["open"], name=chosen.get("title"), did=f"opened the thread {chosen.get('title')}")
        return act
    if action == "again":
        # The ears know what they did last; the hub only says to do it once more.
        act["did"] = "did it again"
        return act
    if action == "reopen_window":
        # The ears know what they closed; the hub only says to bring it back.
        act["did"] = "reopened the last app closed"
        return act
    act["did"] = SOUND_SAID[action]
    return act
