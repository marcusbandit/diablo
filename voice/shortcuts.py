"""Known per-app keyboard shortcuts and keyboard-vs-mouse choice for real-input computer control."""

import json
import os
import re
import urllib.error
import urllib.request

APP_SHORTCUTS = {
    "youtube": {
        "match_title": ("youtube",),
        "match_url": ("youtube.com", "youtu.be"),
        "needs_page_focus": True,
        "actions": {
            "play_pause": {"combo": "k", "alt_combos": ("space",), "label": "Play / Pause", "button_names": ("pause", "play")},
            "pause": {"combo": "k", "alt_combos": ("space",), "label": "Pause", "button_names": ("pause",)},
            "resume": {"combo": "k", "alt_combos": ("space",), "label": "Play", "button_names": ("play",)},
            "fullscreen": {"combo": "f", "label": "Full screen", "button_names": ("full screen", "fullscreen")},
            "exit_fullscreen": {"combo": "f", "alt_combos": ("Escape",), "label": "Exit full screen", "button_names": ("exit full screen", "exit fullscreen")},
            "seek_back": {"combo": "Left", "label": "Seek back 5 s", "button_names": ()},
            "seek_forward": {"combo": "Right", "label": "Seek forward 5 s", "button_names": ()},
            "seek_back_10": {"combo": "j", "label": "Rewind 10 s", "button_names": ()},
            "seek_forward_10": {"combo": "l", "label": "Forward 10 s", "button_names": ()},
            "volume_up": {"combo": "Up", "label": "Volume up", "button_names": ()},
            "volume_down": {"combo": "Down", "label": "Volume down", "button_names": ()},
            "mute": {"combo": "m", "label": "Mute / Unmute", "button_names": ("mute", "unmute")},
            "frame_back": {"combo": "comma", "label": "Previous frame (paused)", "button_names": ()},
            "frame_forward": {"combo": "period", "label": "Next frame (paused)", "button_names": ()},
            "search": {"combo": "slash", "label": "Search YouTube", "button_names": ("search",)},
        },
    },
    "twitch": {
        "match_title": ("twitch",),
        "match_url": ("twitch.tv",),
        "needs_page_focus": True,
        "actions": {
            "play_pause": {"combo": "space", "label": "Play / Pause", "button_names": ("pause", "play")},
            "pause": {"combo": "space", "label": "Pause", "button_names": ("pause",)},
            "resume": {"combo": "space", "label": "Play", "button_names": ("play",)},
            "fullscreen": {"combo": "f", "label": "Fullscreen", "button_names": ("fullscreen", "full screen")},
            "mute": {"combo": "m", "label": "Mute", "button_names": ("mute", "unmute")},
        },
    },
    "netflix": {
        "match_title": ("netflix",),
        "match_url": ("netflix.com",),
        "needs_page_focus": True,
        "actions": {
            "play_pause": {"combo": "space", "label": "Play / Pause", "button_names": ("pause", "play")},
            "pause": {"combo": "space", "label": "Pause", "button_names": ("pause",)},
            "resume": {"combo": "space", "label": "Play", "button_names": ("play",)},
            "fullscreen": {"combo": "f", "label": "Full screen", "button_names": ("full screen", "fullscreen")},
            "seek_back_10": {"combo": "Left", "label": "Back 10 s", "button_names": ()},
            "seek_forward_10": {"combo": "Right", "label": "Forward 10 s", "button_names": ()},
            "mute": {"combo": "m", "label": "Mute", "button_names": ("mute", "unmute")},
        },
    },
    "mpv": {
        "match_class": ("mpv", "anibeam"),
        "needs_page_focus": False,
        "actions": {
            "play_pause": {"combo": "space", "label": "Play / Pause", "button_names": ()},
            "pause": {"combo": "space", "label": "Pause", "button_names": ()},
            "resume": {"combo": "space", "label": "Play", "button_names": ()},
            "fullscreen": {"combo": "f", "label": "Fullscreen", "button_names": ()},
            "seek_back": {"combo": "Left", "label": "Seek back", "button_names": ()},
            "seek_forward": {"combo": "Right", "label": "Seek forward", "button_names": ()},
            "mute": {"combo": "m", "label": "Mute", "button_names": ()},
            "frame_back": {"combo": "comma", "label": "Previous frame", "button_names": ()},
            "frame_forward": {"combo": "period", "label": "Next frame", "button_names": ()},
        },
    },
    "browser": {
        "match_class": ("zen", "firefox", "chrome", "chromium", "brave", "vivaldi", "librewolf"),
        "needs_page_focus": False,
        "actions": {
            "new_tab": {"combo": "ctrl+t", "label": "New tab", "button_names": ("new tab",)},
            "close_tab": {"combo": "ctrl+w", "label": "Close tab", "button_names": ()},
            "next_tab": {"combo": "ctrl+Tab", "label": "Next tab", "button_names": ()},
            "previous_tab": {"combo": "ctrl+shift+Tab", "label": "Previous tab", "button_names": ()},
            "reopen_tab": {"combo": "ctrl+shift+t", "label": "Reopen closed tab", "button_names": ()},
            "reload": {"combo": "ctrl+r", "label": "Reload", "button_names": ("reload", "refresh")},
            "go_back": {"combo": "alt+Left", "label": "Back", "button_names": ("back",)},
            "address_bar": {"combo": "ctrl+l", "label": "Address bar", "button_names": ()},
        },
    },
}

VIDEO_APPS = frozenset(("youtube", "twitch", "netflix", "mpv"))


def detect_app(window_class="", window_title="", url=""):
    """Returns matching app profile name(s), most specific first (e.g. ['youtube', 'browser'])."""
    cls = str(window_class or "").lower()
    title = str(window_title or "").lower()
    low_url = str(url or "").lower()
    found = []
    for name, spec in APP_SHORTCUTS.items():
        url_hits = spec.get("match_url") or ()
        title_hits = spec.get("match_title") or ()
        class_hits = spec.get("match_class") or ()
        if (url_hits and any(tok in low_url for tok in url_hits)) or (
            title_hits and any(tok in title for tok in title_hits)
        ) or (class_hits and any(tok in cls for tok in class_hits)):
            found.append(name)
    return found


def for_context(window_class="", window_title="", url=""):
    """Merged shortcut table for the focused app, plus primary app name and needs_page_focus."""
    apps = detect_app(window_class, window_title, url)
    merged = {}
    needs_page_focus = False
    for name in reversed(apps):
        spec = APP_SHORTCUTS[name]
        merged.update(spec["actions"])
        if spec.get("needs_page_focus"):
            needs_page_focus = True
    primary = apps[0] if apps else ""
    return {
        "app": primary,
        "apps": apps,
        "is_video": any(a in VIDEO_APPS for a in apps),
        "needs_page_focus": needs_page_focus,
        "shortcuts": merged,
    }


def shortcut_for(action, window_class="", window_title="", url=""):
    info = for_context(window_class, window_title, url)
    return info["shortcuts"].get(action), info


def options_for(action, window_class="", window_title="", url="", mouse_target=None):
    """Lists both keyboard and mouse options available for a step, for Jev to choose between."""
    spec, info = shortcut_for(action, window_class, window_title, url)
    options = []
    if spec and spec.get("combo"):
        options.append({
            "method": "keyboard",
            "combo": spec["combo"],
            "alt_combos": list(spec.get("alt_combos") or ()),
            "needs_page_focus": info["needs_page_focus"],
            "app": info["app"],
            "label": spec.get("label") or action,
        })
    if mouse_target is not None:
        options.append({
            "method": "mouse",
            "target": mouse_target,
            "app": info["app"],
            "label": getattr(mouse_target, "name", None) or (mouse_target.get("name") if isinstance(mouse_target, dict) else str(mouse_target)),
        })
    return options, info


def known_first(action, options, info):
    """The app's own shortcut whenever it has one for the action, else the control: no question to anybody."""
    methods = [o["method"] for o in options]
    return "keyboard" if "keyboard" in methods else (methods[0] if methods else None)


def jev_choose(action, options, info, timeout=1.0):
    """Asks Jev (when configured) to pick keyboard vs mouse given the app's known shortcuts.
    Falls back to keyboard first whenever the focused app has a known shortcut for the action."""
    if not options:
        return None
    if len(options) == 1:
        return options[0]["method"]
    url = os.environ.get("DIABLO_JEV_URL", "").strip()
    key = os.environ.get("DIABLO_JEV_KEY", "").strip()
    model = os.environ.get("DIABLO_JEV_MODEL", "").strip()
    if url and model:
        try:
            prompt = (
                "Pick keyboard or mouse for this desktop action. "
                "Prefer the focused app's known default shortcut when it fits.\n"
                f"App: {info.get('app') or 'unknown'}\n"
                f"Action: {action}\n"
                f"Known shortcuts: {json.dumps({k: v['combo'] for k, v in info.get('shortcuts', {}).items()})}\n"
                f"Options: {json.dumps([{'method': o['method'], 'label': o['label'], 'combo': o.get('combo', '')} for o in options])}\n"
                'Reply with JSON: {"method": "keyboard" or "mouse"}'
            )
            body = json.dumps({
                "model": model,
                "temperature": 0,
                "max_tokens": 24,
                "messages": [{"role": "user", "content": prompt}],
            }).encode()
            headers = {"Content-Type": "application/json"}
            if key:
                headers["Authorization"] = f"Bearer {key}"
            req = urllib.request.Request(url.rstrip("/") + "/chat/completions", data=body, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            text = str(((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
            m = re.search(r'"method"\s*:\s*"(keyboard|mouse)"', text, re.I)
            if m:
                chosen = m.group(1).lower()
                if any(o["method"] == chosen for o in options):
                    return chosen
        except (OSError, ValueError, urllib.error.URLError):
            pass
    if any(o["method"] == "keyboard" for o in options):
        return "keyboard"
    return options[0]["method"]


def choose_order(action, window_class="", window_title="", url="", mouse_target=None, chooser=None):
    """Returns ordered list of options (primary first, fallback second) chosen by Jev / shortcut data."""
    options, info = options_for(action, window_class, window_title, url, mouse_target=mouse_target)
    if not options:
        return [], info
    pick = (chooser or jev_choose)(action, options, info)
    primary = [o for o in options if o["method"] == pick]
    fallback = [o for o in options if o["method"] != pick]
    return primary + fallback, info
