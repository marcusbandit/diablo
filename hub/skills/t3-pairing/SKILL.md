---
name: t3-pairing
description: Load this when the owner wants to pair, connect or log in a device, like his phone or laptop, with T3 Code.
---

# Pairing a device with T3 Code

1. Mint one link per T3 server. On another box: `ssh <host> '$HOME/.local/bin/t3 pair --tailscale --ttl 30m --label <device>'`. On the Pi you run on, use the same command without ssh.
2. Send him the Pairing URL lines, nothing else.

Tailscale pairing has no connection cap. T3 Connect does, so never use T3 Connect for this.

To pair a phone or browser with the Diablo hub itself, use the `pair_device` tool instead.
