#!/bin/sh
# Installs the browser service on this box for the hub that sent it, or brings it up to date. The hub runs it over ssh
# from the folder it just copied (hub/parts/browser/setup.py), and the last line it prints is for the hub: the address
# and the key as JSON, or the problem. Run by hand it does the same.
set -eu
here="$(cd "$(dirname "$0")" && pwd)"
port="${DIABLO_BROWSER_PORT:-8763}"
state="$HOME/.local/state/diablo-browser"
folder="$HOME/.local/share/diablo-browser"
units="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}" PATH="$HOME/.local/bin:$PATH"

problem() {
  printf '{"problem": "%s"}\n' "$1"
  exit 0
}

case "$HOME" in *[\#\&\\[:space:]]*) problem home ;; esac
command -v systemctl >/dev/null && systemctl --user show-environment >/dev/null 2>&1 || problem no_systemd
command -v bwrap >/dev/null || problem no_sandbox
[ -x /usr/bin/python3 ] || problem no_python
found=""
for name in google-chrome-stable google-chrome chromium chromium-browser; do
  if command -v "$name" >/dev/null; then found="$name"; break; fi
done
[ -n "$found" ] || problem no_program
bwrap --unshare-all --ro-bind / / true 2>/dev/null || problem no_sandbox

loginctl enable-linger >/dev/null 2>&1 || true
address="${1:-}"
[ -n "$address" ] || address="$(tailscale ip -4 2>/dev/null | head -n 1)"
[ -n "$address" ] || problem no_address

mkdir -p "$folder" "$units"
mkdir -p -m 700 "$state"
if [ ! -x "$folder/venv/bin/python" ] || ! cmp -s "$here/requirements.txt" "$folder/venv/requirements.txt"; then
  rm -rf "$folder/venv"
  if command -v uv >/dev/null; then
    uv venv -q "$folder/venv" >&2 && uv pip install -q -p "$folder/venv/bin/python" -r "$here/requirements.txt" >&2 || problem packages
  else
    python3 -m venv "$folder/venv" >&2 && "$folder/venv/bin/pip" install -q -r "$here/requirements.txt" >&2 || problem packages
  fi
  cp "$here/requirements.txt" "$folder/venv/requirements.txt"
fi

systemctl --user stop diablo-browser.service diablo-browser.socket 2>/dev/null || true
rm -rf "$folder/browser.new"
mkdir "$folder/browser.new"
cp "$here"/*.py "$here"/*.sh "$here"/*.txt "$here"/*.socket "$here"/*.service "$folder/browser.new/"
chmod 755 "$folder/browser.new/outfit.sh"
rm -rf "$folder/browser"
mv "$folder/browser.new" "$folder/browser"
if [ ! -s "$state/key" ]; then
  (umask 077; head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n' > "$state/key")
fi
for unit in diablo-browser.socket diablo-browser.service; do
  sed -e "s#@FOLDER@#$folder#g" -e "s#@ADDRESS@#$address:$port#g" "$here/$unit" > "$units/$unit"
done
systemctl --user daemon-reload
systemctl --user enable -q --now diablo-browser.socket || problem no_port
printf '{"address": "http://%s:%s", "key": "%s"}\n' "$address" "$port" "$(cat "$state/key")"
