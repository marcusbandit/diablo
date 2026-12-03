"""His terminal, for the code blocks in the cards. Two things, for shell.qml and CodeRunner.qml:

    terminal.py palette          foot's own colours and font as one JSON line, includes followed
    terminal.py run CODE FOLDER  a new foot window in FOLDER running CODE, left open afterwards

CODE and FOLDER are single arguments all the way to the shell that runs them, so nothing on the way
reads or expands them. `run` refuses unless the screen is known to be unlocked. Exits with 0 when the
window was started, LOCKED, NO_FOLDER or NO_TERMINAL when it was not.
"""

import json
import os
import re
import shutil
import socket
import subprocess
import sys
from pathlib import Path

LOCKED, NO_FOLDER, NO_TERMINAL = 2, 3, 4
SHELL_LINE = 'trap : INT; "$SHELL" -i -c "$1"; exec "$SHELL" -i'
COLOR = re.compile(r"[0-9a-fA-F]{6}")


def foot_config():
    home = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return home / "foot" / "foot.ini"


def read_ini(path, found=None, depth=0):
    """Every `key = value` as {section: {key: value}}, included files where they are included."""
    found = {} if found is None else found
    try:
        text = path.read_text()
    except (OSError, UnicodeDecodeError):
        return found
    section = "main"
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
        elif "=" in line and not line.startswith("#"):
            key, value = (part.strip() for part in line.split("=", 1))
            if key == "include" and depth < 8:
                read_ini(path.parent / Path(value).expanduser(), found, depth + 1)
            else:
                found.setdefault(section, {})[key] = value
    return found


def palette(path=None):
    """{background, foreground, color0 to color15, font}, only what the config sets."""
    config = read_ini(path or foot_config())
    theme = "light" if config.get("main", {}).get("initial-color-theme") == "light" else "dark"
    colors = {**(config.get("colors", {}) if theme == "dark" else {}), **config.get(f"colors-{theme}", {})}
    names = {"background": "background", "foreground": "foreground"}
    names.update({f"regular{n}": f"color{n}" for n in range(8)})
    names.update({f"bright{n}": f"color{n + 8}" for n in range(8)})
    out = {name: "#" + colors[key][:6] for key, name in names.items() if COLOR.match(colors.get(key, ""))}
    font = config.get("main", {}).get("font", "").split(",")[0].split(":")[0].strip()
    if font:
        out["font"] = font
    return out


def unlocked():
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from hub import lockguard

    return lockguard.probe(target=socket.gethostname()) == "unlocked"


def command(code, folder):
    """The window in a scope of its own, so a restart of the orb never takes it along."""
    return ["systemd-run", "--user", "--scope", "--quiet", "--collect", "--expand-environment=no", "--",
            "foot", f"--working-directory={folder}", "--", "sh", "-c", SHELL_LINE, "sh", code]


def run(code, folder, start=subprocess.Popen):
    if not unlocked():
        return LOCKED
    where = Path(folder or "~").expanduser()
    if not where.is_absolute() or not where.is_dir():
        return NO_FOLDER
    if not shutil.which("foot"):
        return NO_TERMINAL
    env = {"SHELL": "/bin/sh", **os.environ, "NO_TMUX": "1"}
    start(command(code, where), env=env, start_new_session=True,
          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return 0


def main(argv):
    if argv[:1] == ["palette"] and len(argv) == 1:
        print(json.dumps(palette()))
        return 0
    if argv[:1] == ["run"] and len(argv) == 3:
        return run(argv[1], argv[2])
    sys.exit(__doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
