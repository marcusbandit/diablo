#!/bin/sh
# Installs diablo-livewords on the desktop box: sherpa-onnx into .venv-voice, the streaming speech
# model (about 700 MB) into ~/.local/share/diablo/livewords-model, and diablo-livewords.service.
# Run it again after a pull that changes it. Without it the ears work as before, with no live words.
set -eu
repo="$(cd "$(dirname "$0")/.." && pwd)"
py="$repo/.venv-voice/bin/python"
name="sherpa-onnx-nemotron-3.5-asr-streaming-0.6b-320ms-int8-2026-06-11"
model="${DIABLO_LIVEWORDS_MODEL:-${XDG_DATA_HOME:-$HOME/.local/share}/diablo/livewords-model}"

uv pip install --python "$py" -q "sherpa-onnx==2.0.2"

if [ "$(cat "$model/version" 2>/dev/null)" != "$name" ]; then
  mkdir -p "$(dirname "$model")"
  new="$(mktemp -d "$model.XXXXXX")"
  trap 'rm -rf "$new"' EXIT
  curl -fL --retry 3 "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/$name.tar.bz2" -o "$new/model.tar.bz2"
  tar -xjf "$new/model.tar.bz2" -C "$new" --strip-components=1
  rm "$new/model.tar.bz2"
  for file in tokens.txt encoder.int8.onnx decoder.int8.onnx joiner.int8.onnx; do
    [ -s "$new/$file" ] || { echo "livewords-install: the download has no $file" >&2; exit 1; }
  done
  echo "$name" > "$new/version"
  chmod 755 "$new"
  rm -rf "$model"
  mv "$new" "$model"
  trap - EXIT
fi

mkdir -p "$HOME/.config/systemd/user"
cp "$repo/deploy/diablo-livewords.service" "$HOME/.config/systemd/user/diablo-livewords.service"
systemctl --user daemon-reload
systemctl --user enable diablo-livewords.service
systemctl --user restart diablo-livewords.service
echo "live words installed"
