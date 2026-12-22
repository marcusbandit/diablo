#!/bin/sh
# What talking over him without his name needs (voice/modules/talkover, docs/ears.md): the voice model, 30 MB, fetched
# once and checked, and the owner's own print of it, made on this box from his dictations and never sent anywhere.
# The model is CAM++ of 3D-Speaker (Apache 2.0) as ONNX. Run it again to make the print anew; the ears take both on
# their next start.
set -eu
here="$(cd "$(dirname "$0")/.." && pwd)"
. "$here/deploy/env.sh"
repo="$(diablo_repo "$here")"
py="$repo/.venv-voice/bin/python"
dest="${XDG_DATA_HOME:-$HOME/.local/share}/diablo/talkover"
url="https://huggingface.co/csukuangfj/speaker-embedding-models/resolve/7829dca2f727a909e19d85983779c16db91a8f98/3dspeaker_speech_campplus_sv_en_voxceleb_16k.onnx"
sum="98daf9bcf1c8abf3db374fec4c27a5eda7c58705bb3f180d057b085a72a88bb5"

mkdir -p "$dest"
chmod 700 "$dest"
if ! echo "$sum  $dest/voice.onnx" | sha256sum -c --status 2>/dev/null; then
  curl -fsSL --retry 3 -o "$dest/voice.onnx.new" "$url"
  echo "$sum  $dest/voice.onnx.new" | sha256sum -c --status || { rm -f "$dest/voice.onnx.new"; echo "talkover-install: the model that came is not the one expected" >&2; exit 1; }
  mv "$dest/voice.onnx.new" "$dest/voice.onnx"
fi
made="$(cd "$repo" && nice -n 19 "$py" -c 'from voice.modules.talkover import voice; print(voice.enrol())')"
[ "$made" -gt 0 ] || { echo "talkover-install: too few dictations to know his voice by yet; the ears try again at every start" >&2; exit 0; }
echo "his voice learned from $made dictations"
