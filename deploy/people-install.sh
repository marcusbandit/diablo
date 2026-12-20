#!/bin/sh
# Installs the people index on the box that holds his photos: its own venv, InsightFace's buffalo_l
# face models (detector and ArcFace, run on the CPU, never in the repo), the diablo-people command with
# its completions, and the hourly scan timer. Everything it keeps is under ~/.local/share/diablo/people
# and never leaves this box. Run it again after a pull that changes people/.
set -eu
repo="$(cd "$(dirname "$0")/.." && pwd)"
dest="${DIABLO_PEOPLE_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/diablo/people}"
models="$dest/models"
pack="https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_l.zip"

command -v uv >/dev/null || { echo "people-install: needs uv" >&2; exit 1; }
mkdir -p "$models" "$HOME/.local/bin" "$HOME/.local/share/zsh/site-functions" \
  "$HOME/.local/share/bash-completion/completions" "$HOME/.config/systemd/user" "$HOME/.cache"
chmod 700 "$dest"

[ -x "$dest/venv/bin/python" ] || uv venv -q -p 3.12 "$dest/venv"
uv pip install -q -p "$dest/venv/bin/python" -r "$repo/people/requirements.txt"

if [ ! -s "$models/det_10g.onnx" ] || [ ! -s "$models/w600k_r50.onnx" ]; then
  work="$(mktemp -d "$HOME/.cache/diablo-people-models.XXXXXX")"
  trap 'rm -rf "$work"' EXIT
  echo "fetching the face models once, about 280 MB"
  curl -fsSL -o "$work/buffalo_l.zip" "$pack"
  "$dest/venv/bin/python" -c "
import sys, zipfile
with zipfile.ZipFile(sys.argv[1]) as pack:
    for name in pack.namelist():
        base = name.rsplit('/', 1)[-1]
        if base in ('det_10g.onnx', 'w600k_r50.onnx'):
            open(sys.argv[2] + '/' + base, 'wb').write(pack.read(name))
" "$work/buffalo_l.zip" "$models"
fi

ln -sf "$repo/deploy/diablo-people" "$HOME/.local/bin/diablo-people"
ln -sf "$repo/people/completions/_diablo-people" "$HOME/.local/share/zsh/site-functions/_diablo-people"
ln -sf "$repo/people/completions/diablo-people.bash" "$HOME/.local/share/bash-completion/completions/diablo-people"
cp "$repo/deploy/diablo-people-scan.service" "$repo/deploy/diablo-people-scan.timer" "$HOME/.config/systemd/user/"
systemctl --user daemon-reload
systemctl --user enable --now diablo-people-scan.timer
"$repo/deploy/diablo-people" status
