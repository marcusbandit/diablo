#!/usr/bin/env bash
# Hands the hubs Marcus's Uber Eats login from the desktop browser, so food_delivery_options asks
# Uber Eats as him and its bot defense leaves the hub alone. Run it on the desktop box after logging
# in at ubereats.com in Zen (or Firefox). It reads the browser's cookie store (a copy, so the running
# browser is fine), keeps only ubereats.com, and copies them to ~/.config/diablo/ubereats-cookies.txt
# (or the hub's DIABLO_UBEREATS_COOKIES) on the primary and standby hubs, mode 600. Nothing restarts: the hub reads the file on every ask.
# Run it again whenever Uber Eats logs him out.
set -euo pipefail

env_file="${DIABLO_LOCAL_ENV:-$HOME/.config/diablo/local.env}"
[[ -r "$env_file" ]] && set -a && . "$env_file" && set +a

out=$(mktemp)
trap 'rm -f "$out"' EXIT
chmod 600 "$out"

status=0
python3 - "$out" <<'PY' || status=$?
import glob, os, shutil, sqlite3, sys, tempfile, time

roots = [os.path.expanduser(p) for p in ("~/.zen", "~/.mozilla/firefox")]
stores = [p for root in roots for p in glob.glob(os.path.join(root, "**", "cookies.sqlite"), recursive=True)]
if not stores:
    sys.exit("no Zen or Firefox cookie store on this box")
stores.sort(key=os.path.getmtime, reverse=True)
rows = []
for store in stores:
    copy = tempfile.mktemp(suffix=".sqlite")
    shutil.copy2(store, copy)
    for extra in ("-wal", "-shm"):
        if os.path.exists(store + extra):
            shutil.copy2(store + extra, copy + extra)
    try:
        con = sqlite3.connect(copy)
        found = con.execute("SELECT host, path, isSecure, expiry, name, value FROM moz_cookies "
                            "WHERE host = 'ubereats.com' OR host LIKE '%.ubereats.com'").fetchall()
        con.close()
    finally:
        for leftover in (copy, copy + "-wal", copy + "-shm"):
            if os.path.exists(leftover):
                os.remove(leftover)
    if any(name in ("sid", "jwt-session") for _h, _p, _s, _e, name, _v in found):
        rows = found
        break
if not rows:
    sys.exit(3)
now = int(time.time())
with open(sys.argv[1], "w") as f:
    f.write("# Netscape HTTP Cookie File\n")
    for host, path, secure, expiry, name, value in rows:
        expiry = int(expiry or 0)
        if expiry > 10 ** 11:
            expiry //= 1000
        f.write("\t".join([host, "TRUE" if host.startswith(".") else "FALSE", path or "/",
                           "TRUE" if secure else "FALSE", str(expiry or now + 86400), name, value]) + "\n")
print(f"found {len(rows)} Uber Eats cookies with a login")
PY
if [[ $status -eq 3 ]]; then
  echo "No Uber Eats login in Zen yet. Log in at https://www.ubereats.com/dk in Zen, then run this again."
  command -v xdg-open >/dev/null && xdg-open "https://www.ubereats.com/dk/login-redirect/" >/dev/null 2>&1 || true
  exit 1
fi
[[ $status -eq 0 ]] || exit "$status"

hosts=()
for url in "${DIABLO_HUB_URL:-}" "${DIABLO_STANDBY_URL:-}"; do
  host=${url#*://}; host=${host%%[:/]*}
  [[ -n "$host" ]] && hosts+=("$host")
done
[[ ${#hosts[@]} -gt 0 ]] || { echo "DIABLO_HUB_URL is not set in $env_file; run scripts/setup-local.sh first."; exit 1; }
for host in "${hosts[@]}"; do
  if ssh -o ConnectTimeout=5 "$host" 'f=$(sed -n "s/^DIABLO_UBEREATS_COOKIES=//p" ~/.config/diablo/local.env 2>/dev/null | tail -n1)
    f=${f:-$HOME/.config/diablo/ubereats-cookies.txt}; f=${f/#\~/$HOME}
    mkdir -p "$(dirname "$f")" && umask 077 && cat > "$f"' < "$out"; then
    echo "  $host: login copied"
  else
    echo "  $host: not reachable, skipped"
  fi
done
