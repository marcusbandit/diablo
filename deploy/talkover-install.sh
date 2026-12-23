#!/bin/sh
# What talking over him without his name needs (voice/modules/talkover, docs/ears.md): the two voice models, 100 MB
# together, fetched once and checked, and the owner's own print of each, made on this box from his dictations and never
# sent anywhere. They are CAM++ and, for a word alone, ERes2NetV2, both of 3D-Speaker (Apache 2.0) as ONNX. Run it again
# to make the prints anew; the ears take them on their next start.
set -eu
here="$(cd "$(dirname "$0")/.." && pwd)"
. "$here/deploy/env.sh"
repo="$(diablo_repo "$here")"
py="$repo/.venv-voice/bin/python"
dest="${XDG_DATA_HOME:-$HOME/.local/share}/diablo/talkover"
from="https://huggingface.co/csukuangfj/speaker-embedding-models/resolve/7829dca2f727a909e19d85983779c16db91a8f98"

fetch() {
  name="$1" file="$2" sum="$3"
  echo "$sum  $dest/$name" | sha256sum -c --status 2>/dev/null && return
  curl -fsSL --retry 3 -o "$dest/$name.new" "$from/$file"
  echo "$sum  $dest/$name.new" | sha256sum -c --status || { rm -f "${dest:?}/${name:?}.new"; echo "talkover-install: the model that came is not the one expected" >&2; exit 1; }
  mv "$dest/$name.new" "$dest/$name"
}

mkdir -p "$dest"
chmod 700 "$dest"
fetch voice.onnx 3dspeaker_speech_campplus_sv_en_voxceleb_16k.onnx 98daf9bcf1c8abf3db374fec4c27a5eda7c58705bb3f180d057b085a72a88bb5
fetch words.onnx 3dspeaker_speech_eres2netv2_sv_zh-cn_16k-common.onnx eda0bf86422a9725a3523d5a1d3d75dedf340664e0ba65cfc1c7b2a78b6cf0b5
made="$(cd "$repo" && nice -n 19 "$py" -c 'from voice.modules.talkover import voice; print(voice.enrol())')"
[ "$made" -gt 0 ] || { echo "talkover-install: too few dictations to know his voice by yet; the ears try again at every start" >&2; exit 0; }
echo "his voice learned from $made dictations"
