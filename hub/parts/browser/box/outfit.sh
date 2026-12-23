#!/bin/sh
# Starts the browser with nothing of the box in reach: no network but the proxy's socket, and of the disk the
# system's programs, read only, and its own profile. Playwright runs this in the browser's place (window.py).
# What Chrome writes down to open its pages again holds what was typed into them, and its cache the pages that repeat it, so both stay in
# memory, and it keeps no history.
set -eu
here="$(cd "$(dirname "$0")" && pwd)"
exec 8<<END 9<<END
{"SavingBrowserHistoryDisabled": true}
END
{"SavingBrowserHistoryDisabled": true}
END
exec bwrap --unshare-all --die-with-parent --new-session --cap-drop ALL \
  --ro-bind /usr /usr --ro-bind-try /opt /opt \
  --symlink usr/lib /lib --symlink usr/lib64 /lib64 --symlink usr/bin /bin \
  --ro-bind-try /etc/fonts /etc/fonts --ro-bind-try /etc/ssl /etc/ssl --ro-bind-try /etc/pki /etc/pki \
  --ro-bind-try /etc/ca-certificates /etc/ca-certificates --ro-bind-try /etc/ld.so.cache /etc/ld.so.cache \
  --ro-bind-try /etc/alternatives /etc/alternatives --ro-bind-try /etc/localtime /etc/localtime \
  --proc /proc --dev /dev --tmpfs /dev/shm --tmpfs /tmp --tmpfs /home --dir /home/browser \
  --ro-bind-data 8 /etc/opt/chrome/policies/managed/diablo.json --ro-bind-data 9 /etc/chromium/policies/managed/diablo.json \
  --bind "$DIABLO_BROWSER_PROFILE" "$DIABLO_BROWSER_PROFILE" \
  --tmpfs "$DIABLO_BROWSER_PROFILE/Default/Sessions" --tmpfs "$DIABLO_BROWSER_PROFILE/Default/Sessions_Encrypted" --tmpfs "$DIABLO_BROWSER_PROFILE/Default/Cache" \
  --bind "$DIABLO_BROWSER_RUN" /run/way-out \
  --ro-bind "$here/inside.py" /run/inside.py \
  --clearenv --setenv HOME /home/browser --setenv PATH /usr/bin:/bin --setenv LANG "${LANG:-C.UTF-8}" \
  /usr/bin/python3 -I /run/inside.py /run/way-out/proxy.sock "$DIABLO_BROWSER_PORT" "$DIABLO_BROWSER_PROGRAM" "$@"
