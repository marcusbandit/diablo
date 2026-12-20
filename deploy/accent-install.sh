#!/bin/sh
# Installs diablo-accent on the box that is always on (the standby hub's): a copy of accent/, its own venv,
# the phoneme model, the accent list, the native recordings (110 MB), the user unit, and a restart. Run it again after a pull that changes accent/.
# --files fetches only the models, for the evaluation and the tests. The settings live in ~/.config/diablo/local.env
# (DIABLO_ACCENT_*, see deploy/local.env.example).
set -eu
repo="$(cd "$(dirname "$0")/.." && pwd)"
dest="$HOME/.local/share/diablo-accent"
LOCAL_ENV="${DIABLO_LOCAL_ENV:-$HOME/.config/diablo/local.env}"
[ -f "$LOCAL_ENV" ] && . "$LOCAL_ENV"
models="${DIABLO_ACCENT_MODELS:-$dest/models}"
natives="${DIABLO_ACCENT_NATIVES:-$dest/natives/lib/ogg}"
pydomino="https://raw.githubusercontent.com/DwangoMediaVillage/pydomino/4930396642fdd85618884c7a209218a628fd3c34"
kanjium="https://raw.githubusercontent.com/mifunetoshiro/kanjium/685d4d723d6d20bf9beb169103aeac188eb067ad"

fetch() {
  if [ -s "$models/$1" ] && echo "$3  $models/$1" | sha256sum -c --status; then return; fi
  curl -fsSL --retry 3 -o "$models/$1.part" "$2"
  echo "$3  $models/$1.part" | sha256sum -c --status || { echo "accent-install: $1 is not the file it was" >&2; exit 1; }
  mv "$models/$1.part" "$models/$1"
}

mkdir -p "$models"
fetch phonemes.onnx "$pydomino/onnx_model/phoneme_transition_model.onnx" ce3f5d7cb39e4fec08ed0380338f10193d5e00b9d032277485fa862075191710
fetch phonemes.txt "$pydomino/src/phoneme_transitions.txt" 23291854ea345c0ecbbd9a9da1231348966b4e405e5735e69bac27dab082146f
fetch accents.txt "$kanjium/data/source_files/raw/accents.txt" 8bd0dd127dab32ceec94cb03ab1ba6b68858ea73421dfa1731af2f373deb4f20
[ "${1:-}" = --files ] && exit 0

command -v uv >/dev/null || { echo "accent-install: needs uv" >&2; exit 1; }
words="https://github.com/tofugu/japanese-vocabulary-pronunciation-audio"
if [ ! -d "$natives" ]; then
  rm -rf "$dest/natives.part"
  git clone -q --filter=blob:none --no-checkout "$words" "$dest/natives.part"
  git -C "$dest/natives.part" sparse-checkout set lib/ogg
  git -C "$dest/natives.part" checkout -q 9725e0e7d628ab616e8b14e126d3daa33eba8d36
  mkdir -p "$(dirname "$natives")"
  mv "$dest/natives.part/lib/ogg" "$natives"
  rm -rf "$dest/natives.part"
fi
mkdir -p "$dest/accent" "$HOME/.config/systemd/user"
cp "$repo"/accent/*.py "$repo"/accent/*.json "$dest/accent/"
[ -x "$dest/venv/bin/python" ] || uv venv -q -p 3.12 "$dest/venv"
uv pip install -q -p "$dest/venv/bin/python" -r "$repo/accent/requirements.txt"
cp "$repo/deploy/diablo-accent.service" "$HOME/.config/systemd/user/diablo-accent.service"
systemctl --user daemon-reload
systemctl --user enable -q diablo-accent.service
systemctl --user restart diablo-accent.service
echo "diablo-accent installed on port 8761, tailnet only."
