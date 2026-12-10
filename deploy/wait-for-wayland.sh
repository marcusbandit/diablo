#!/bin/sh
# Waits until the desktop session has told systemd where its Wayland socket is, then exits 0.
# graphical-session.target can come up a few seconds before Hyprland imports WAYLAND_DISPLAY,
# and a Quickshell started in that gap finds no display, falls back to xcb and aborts with a
# core dump. Used as ExecStartPre: systemd hands ExecStart the environment as it is once this
# returns, so the shell starts straight onto the Wayland socket. Gives up after $1 seconds
# (default 60) so a box with no session fails the unit instead of hanging it.
limit="${1:-60}"
runtime="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
tries=$((limit * 2))
while [ "$tries" -gt 0 ]; do
  display="$(systemctl --user show-environment 2>/dev/null | sed -n 's/^WAYLAND_DISPLAY=//p')"
  if [ -n "$display" ]; then
    case "$display" in /*) socket="$display" ;; *) socket="$runtime/$display" ;; esac
    [ -S "$socket" ] && exit 0
  fi
  tries=$((tries - 1))
  sleep 0.5
done
echo "no Wayland session after ${limit}s" >&2
exit 1
