#!/usr/bin/env bash
# Link mealcard into ~/.local/bin, install completions, and start the user service.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
mkdir -p ~/.local/bin ~/.local/share/zsh/site-functions ~/.local/share/bash-completion/completions ~/.config/systemd/user
ln -sf "$here/mealcard" ~/.local/bin/mealcard
ln -sf "$here/completions/_mealcard" ~/.local/share/zsh/site-functions/_mealcard
ln -sf "$here/completions/mealcard.bash" ~/.local/share/bash-completion/completions/mealcard
ln -sf "$here/systemd/mealcard.service" ~/.config/systemd/user/mealcard.service
systemctl --user daemon-reload
systemctl --user enable --now mealcard.service
echo "mealcard installed. 'mealcard status' shows when the next card comes."
