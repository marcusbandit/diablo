"""Locks the desktop's screen over ssh and proves it, for the room guard. There is no way in here to unlock it.

The session at the desk is asked by name: a bare `loginctl lock-session` over ssh locks the ssh session.
The screen counts as locked when the compositor says so, or logind does (the lock screen sets LockedHint
once it covers every monitor) of the session on show, as in hub/lockguard.py. With nobody logged in at the
seat there is no screen to lock.
"""

import subprocess

LOCKED, OPEN, NOBODY, SILENT = "locked", "open", "nobody", "silent"

SESSIONS = """
sessions() { loginctl list-sessions --no-legend | awk -v u="$(id -un)" '$3 == u && $4 ~ /^seat/ {print $1}'; }
locked() {
  [ "$(hyprctl -i 0 locked 2>/dev/null | tail -n 1)" = true ] && return 0
  for s in $(sessions); do
    [ "$(loginctl show-session "$s" -p Active --value)" = yes ] && [ "$(loginctl show-session "$s" -p LockedHint --value)" = yes ] && return 0
  done
  return 1
}
"""
LOCK = SESSIONS + """
if locked; then echo was; elif [ -z "$(sessions)" ]; then echo nobody; exit 0; fi
for s in $(sessions); do loginctl lock-session "$s"; done
i=0
while [ $i -lt 30 ]; do
  if locked; then echo locked; exit 0; fi
  sleep 0.1; i=$((i + 1))
done
echo open
"""
LOOK = SESSIONS + """
if locked; then echo locked; elif [ -n "$(sessions)" ]; then echo open; else echo nobody; fi
"""


class Desk:
    def __init__(self, host, run=subprocess.run):
        self.host, self.run = host, run

    def _ask(self, script, timeout):
        args = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=3", self.host, "sh", "-s"]
        try:
            done = self.run(args, input=script, capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired):
            return []
        return done.stdout.split() if done.returncode == 0 else []

    def lock(self):
        """(locked, open, nobody or silent, whether it was locked already)."""
        said = self._ask(LOCK, 10)
        return said[-1] if said and said[-1] in (LOCKED, OPEN, NOBODY) else SILENT, "was" in said

    def look(self):
        said = self._ask(LOOK, 6)
        return said[-1] if said and said[-1] in (LOCKED, OPEN, NOBODY) else SILENT
