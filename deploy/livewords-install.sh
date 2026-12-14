#!/bin/sh
# Installs diablo-livewords on the desktop box: sherpa-onnx into .venv-voice, the streaming speech
# model (about 700 MB) into ~/.local/share/diablo/livewords-model, the coach mode model (SenseVoice
# small, about 230 MB) into ~/.local/share/diablo/livewords-coach-model, the second Japanese reader of practice
# (ReazonSpeech, about 700 MB to fetch) into livewords-japanese-model beside it, and diablo-livewords.service.
# Run it again after a pull that changes it. Without it the ears work as before, with no live words.
set -eu
repo="$(cd "$(dirname "$0")/.." && pwd)"
py="$repo/.venv-voice/bin/python"
data="${XDG_DATA_HOME:-$HOME/.local/share}/diablo"

uv pip install --python "$py" -q "sherpa-onnx==2.0.2"

fetch() {
  name="$1"
  model="$2"
  shift 2
  [ "$(cat "$model/version" 2>/dev/null)" = "$name" ] && return 0
  mkdir -p "$(dirname "$model")"
  new="$(mktemp -d "$model.XXXXXX")"
  trap 'rm -rf "$new"' EXIT
  curl -fL --retry 3 "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/$name.tar.bz2" -o "$new/model.tar.bz2" || exit 1
  tar -xjf "$new/model.tar.bz2" -C "$new" --strip-components=1 || exit 1
  rm "$new/model.tar.bz2"
  for file in "$@"; do
    [ -s "$new/$file" ] || { echo "livewords-install: the download has no $file" >&2; exit 1; }
  done
  echo "$name" > "$new/version"
  chmod 755 "$new"
  rm -rf "$model"
  mv "$new" "$model"
  trap - EXIT
}

fetch "sherpa-onnx-nemotron-3.5-asr-streaming-0.6b-320ms-int8-2026-06-11" \
  "${DIABLO_LIVEWORDS_MODEL:-$data/livewords-model}" tokens.txt encoder.int8.onnx decoder.int8.onnx joiner.int8.onnx
(fetch "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17" \
  "${DIABLO_LIVEWORDS_COACH_MODEL:-$data/livewords-coach-model}" tokens.txt model.int8.onnx) ||
  echo "livewords-install: no coach mode model, coach mode is read like any other line. Run this again." >&2
(fetch "sherpa-onnx-zipformer-ja-reazonspeech-2024-08-01" \
  "${DIABLO_LIVEWORDS_JAPANESE_MODEL:-$data/livewords-japanese-model}" tokens.txt encoder-epoch-99-avg-1.int8.onnx \
  decoder-epoch-99-avg-1.onnx joiner-epoch-99-avg-1.int8.onnx) ||
  echo "livewords-install: no second Japanese reader, practice hears short words with one. Run this again." >&2

mkdir -p "$HOME/.config/systemd/user"
cp "$repo/deploy/diablo-livewords.service" "$HOME/.config/systemd/user/diablo-livewords.service"
systemctl --user daemon-reload
systemctl --user enable diablo-livewords.service
systemctl --user restart diablo-livewords.service
echo "live words installed"
