#!/bin/sh
# Installs the ears on the desktop box: the wake word library into .venv-voice, the diablo-ears,
# diablo-act, diablo-hands, diablo-reflex and diablo-live commands with their completions, and diablo-ears.service started
# with the desktop session. Run it again after a pull. It also switches off the retired diablo-voice
# and diablo-remind services.
set -eu
here="$(cd "$(dirname "$0")/.." && pwd)"
. "$here/deploy/env.sh"
repo="$(diablo_repo "$here")"
py="$repo/.venv-voice/bin/python"

# openwakeword pulls tflite-runtime by default, which has no wheel for 3.12; the onnx path
# needs only what the venv already has plus tqdm and requests.
uv pip install --python "$py" -q --no-deps "openwakeword==0.6.0"
uv pip install --python "$py" -q tqdm requests onnx pyrnnoise

# Kokoro-82M, the local voice after Cartesia (voice/kokoro.py), on the torch already in the venv.
# It runs as diablo-kokoro.service, apart from the ears and under its own memory cap.
# kokoro and misaki go in without their dependencies because misaki asks for phonemizer-fork,
# which would overwrite the phonemizer package the lip sync aligner uses; the upstream one does
# the same job. misaki's Japanese reader (cutlet) wants a dictionary: unidic-lite ships one.
uv pip install --python "$py" -q --no-deps "kokoro==0.9.4" "misaki==0.9.4"
uv pip install --python "$py" -q addict espeakng-loader loguru num2words "spacy==3.8.21" \
  spacy-curated-transformers fugashi jaconv mojimoji pyopenjtalk unidic-lite
uv pip install --python "$py" -q --no-deps \
  "en_core_web_sm @ https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl"

# The mouth reads Japanese with the same pyopenjtalk (voice/morae.py). It fetches its dictionary, 23 MB,
# on first use: here, so no reply waits for it.
"$py" -c 'import pyopenjtalk; pyopenjtalk.g2p("あ")' || echo "no Japanese dictionary yet: the mouth reads only kana"

"$here/deploy/talkover-install.sh" || echo "talking over him needs his name until deploy/talkover-install.sh has run"

mkdir -p "$HOME/.local/bin" "$HOME/.local/share/zsh/site-functions" \
  "$HOME/.local/share/bash-completion/completions" "$HOME/.config/systemd/user"
ln -sf "$repo/deploy/diablo-ears" "$HOME/.local/bin/diablo-ears"
ln -sf "$repo/voice/completions/_diablo-ears" "$HOME/.local/share/zsh/site-functions/_diablo-ears"
ln -sf "$repo/voice/completions/diablo-ears.bash" "$HOME/.local/share/bash-completion/completions/diablo-ears"
ln -sf "$repo/deploy/diablo-act" "$HOME/.local/bin/diablo-act"
ln -sf "$repo/voice/completions/_diablo-act" "$HOME/.local/share/zsh/site-functions/_diablo-act"
ln -sf "$repo/voice/completions/diablo-act.bash" "$HOME/.local/share/bash-completion/completions/diablo-act"
ln -sf "$repo/deploy/diablo-hands" "$HOME/.local/bin/diablo-hands"
ln -sf "$repo/voice/completions/_diablo-hands" "$HOME/.local/share/zsh/site-functions/_diablo-hands"
ln -sf "$repo/voice/completions/diablo-hands.bash" "$HOME/.local/share/bash-completion/completions/diablo-hands"
# Agents' own screenshots come without Diablo's cards in them (voice/clean.py); anyone else's grim is grim.
ln -sf "$repo/deploy/grim" "$HOME/.local/bin/grim"
ln -sf "$repo/deploy/diablo-reflex" "$HOME/.local/bin/diablo-reflex"
ln -sf "$repo/voice/completions/_diablo-reflex" "$HOME/.local/share/zsh/site-functions/_diablo-reflex"
ln -sf "$repo/voice/completions/diablo-reflex.bash" "$HOME/.local/share/bash-completion/completions/diablo-reflex"
ln -sf "$repo/deploy/diablo-live" "$HOME/.local/bin/diablo-live"
ln -sf "$repo/voice/completions/_diablo-live" "$HOME/.local/share/zsh/site-functions/_diablo-live"
ln -sf "$repo/voice/completions/diablo-live.bash" "$HOME/.local/share/bash-completion/completions/diablo-live"
ln -sf "$repo/voice/completions/_diablo-core" "$HOME/.local/share/zsh/site-functions/_diablo-core"
ln -sf "$repo/voice/completions/diablo-core.bash" "$HOME/.local/share/bash-completion/completions/diablo-core"
ln -sf "$repo/voice/completions/_diablo-install-units" "$HOME/.local/share/zsh/site-functions/_diablo-install-units"
ln -sf "$repo/voice/completions/install-units.bash" "$HOME/.local/share/bash-completion/completions/install-units.sh"
"$here/deploy/install-units.sh" diablo-ears.service diablo-kokoro.service
# The voice server keeps its model loaded across ears restarts: it restarts only when its own
# code is newer than the running process.
systemctl --user enable --now diablo-kokoro.service
started="$(systemctl --user show diablo-kokoro.service -p ExecMainStartTimestamp --value)"
if [ -n "$started" ] && [ "$(stat -c %Y "$repo/voice/kokoro.py" "$repo/voice/kokoro_server.py" | sort -n | tail -1)" -gt "$(date -d "$started" +%s)" ]; then
  systemctl --user restart diablo-kokoro.service
fi
# reenable, not enable: an older install hangs off default.target and would still start at boot,
# before the compositor, with no Wayland to paste into.
systemctl --user disable --now diablo-voice.service 2>/dev/null || true
systemctl --user disable --now diablo-remind.service 2>/dev/null || true
systemctl --user reenable diablo-ears.service
"$repo/deploy/diablo-ears" restart
echo "ears installed. First time: diablo-ears train"
