#!/usr/bin/env bash
# Download the Z-Anatomy system models build_body.py reads into DIR (default: ./za).
# They come from the z-anatomy-atlas export of the Z-Anatomy Blender scene, CC BY-SA 4.0.
set -eu
dir=${1:-za}
mkdir -p "$dir"
base=https://raw.githubusercontent.com/jaydenpcastro-ship-it/z-anatomy-atlas/568e6b218c403079ac99e0ef425000227c2d7ddd/web/models
for f in muscular-1 muscular-2 muscular-3 muscular-4 insertions regions skeletal; do
    curl -sSfL -o "$dir/$f.glb" "$base/$f.glb"
done
echo "now: blender -b --python $(dirname "$0")/build_body.py -- $dir $(dirname "$0")/web/body.glb"
