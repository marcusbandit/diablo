import functools
import os
import subprocess
import sys
import tomllib
from pathlib import Path

from hub import localenv, owner

DEFAULTS = {
    "hub_url": localenv.get("DIABLO_HUB_URL"),
    "hub_token": "",
    "gvoice_base": "http://127.0.0.1:8756",
    "gvoice_token_path": "~/.local/share/gvoice/token",
    "stt_via": "gvoice",
    "stt_local_timeout_s": 5.0,
    "stt_language": "en",
    "stt_languages": "en,ja",
    "stt_japanese": "on",
    "mic_device": "",
    "sample_rate": 16000,
    "silero_path": "~/.local/share/diablo/silero_vad.onnx",
    "piper_dir": "~/.local/share/diablo/piper",
    "fish_api_key": "",
    "min_speech_s": 0.4,
    "silence_tail_s": 1.2,
    "max_utterance_s": 20.0,
    "rms_floor": 0.0008,
    "voice_rms_floor": 0.0018,
    "env_decay": 0.94,
    "release_floor": 0.004,
    "meter_ceiling": 0.05,
    "voiceprint": True,
    "voiceprint_min": 0.70,
    "home_place": "",
    "home_name": "",
    "home_lat": "",
    "home_lon": "",
    "bus_stop_id": "",
    "bus_stop_name": "",
    "bus_line": "",
    "bus_toward": "",
    "pizza_url": "",
    "camera_device": "/dev/video0",
    "reflex_enabled": False,
    "search_url": "https://duckduckgo.com/?q={q}",
    "platform": "auto",
    "modules": {},
}


def gvoice_dir():
    return Path(localenv.get("DIABLO_GVOICE_DIR", "~/Projects/voice")).expanduser()


@functools.cache
def no_hub():
    sys.stderr.write("diablo: no hub address; set DIABLO_HUB_URL in ~/.config/diablo/local.env or hub_url in config.toml\n")


@functools.cache
def owner_name():
    """What the prompts of this box call him: DIABLO_OWNER_NAME, else the first word of the name git commits
    with here, else "your owner"."""
    if owner.name():
        return owner.name()
    try:
        found = subprocess.run(["git", "config", "--global", "user.name"], capture_output=True, text=True, timeout=5, check=False)
        words = found.stdout.split() if found.returncode == 0 else []
    except (OSError, subprocess.SubprocessError):
        words = []
    called = words[0] if words else owner.called()
    sys.stderr.write(f"diablo: no owner's name; set DIABLO_OWNER_NAME in ~/.config/diablo/local.env. Until then he is {called}\n")
    return called


def load_config():
    cfg = dict(DEFAULTS)
    path = Path(os.path.expanduser("~/.config/diablo/config.toml"))
    if path.exists():
        with open(path, "rb") as handle:
            data = tomllib.load(handle)
        for key, value in data.items():
            if key in cfg:
                cfg[key] = value
    for key in ("gvoice_token_path", "silero_path", "piper_dir"):
        cfg[key] = os.path.expanduser(str(cfg[key]))
    if not cfg["hub_url"]:
        no_hub()
    return cfg
