#!/usr/bin/env bash
# Draws the app's icons from design/brand. Needs rsvg-convert and ImageMagick.
# Usage: scripts/icons.sh
set -euo pipefail
cd "$(dirname "$0")/.."
brand=../design/brand
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
rsvg-convert -w 1024 -h 1024 "$brand/icon.svg" -o build/icon.png
rsvg-convert -w 824 -h 824 "$brand/icon.svg" -o "$tmp/mac.png"
magick "$tmp/mac.png" -background none -gravity center -extent 1024x1024 PNG32:build/icon-mac.png
rsvg-convert -w 256 -h 256 "$brand/icon.svg" -o assets/icon.png
rsvg-convert -w 32 -h 32 "$brand/icon.svg" -o assets/tray.png
rsvg-convert -w 64 -h 64 "$brand/icon.svg" -o assets/tray@2x.png
sed 's/fill="#2d81ff"/fill="#000000"/' "$brand/mark.svg" > "$tmp/mark.svg"
for scale in 1 2; do
  side=$((18 * scale)); name=trayTemplate; [ "$scale" = 1 ] || name=trayTemplate@2x
  rsvg-convert -w "$side" -h "$side" "$tmp/mark.svg" -o "assets/$name.png"
done
magick -size 64x64 xc:none -fill '#ff6b35' -draw 'circle 32,32 32,4' -resize 16x16 PNG32:assets/dot.png
