#!/bin/sh
# Installs user units from deploy/ for this box, rendered from their templates: @REPO@ becomes the
# checkout the units run from (DIABLO_REPO_DIR in local.env, else the checkout this script is in),
# @HOME@ the home folder and @USER@ the login. docs/install.md.
set -eu
here="$(cd "$(dirname "$0")/.." && pwd)"
. "$here/deploy/env.sh"
units_dir="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"

usage() {
  cat <<EOF
usage: deploy/install-units.sh [--print] [--enable] [--restart] UNIT...
       deploy/install-units.sh --list

Renders user units from deploy/ into $units_dir and reloads systemd.

  --print     write the rendered units to stdout, install nothing
  --enable    enable each unit after installing it
  --restart   restart each unit after installing it
  --list      the user units this script can install
EOF
}

system_unit() {
  grep -q '^WantedBy=multi-user.target' "$here/deploy/$1"
}

units() {
  for path in "$here"/deploy/*.service "$here"/deploy/*.timer; do
    name="$(basename "$path")"
    system_unit "$name" || printf '%s\n' "$name"
  done
}

unit_name() {
  case "$1" in *.service|*.timer) printf '%s' "$1" ;; *) printf '%s.service' "$1" ;; esac
}

print=0
enable=0
restart=0
names=""
for arg in "$@"; do
  case "$arg" in
    --print) print=1 ;;
    --enable) enable=1 ;;
    --restart) restart=1 ;;
    --list) units; exit 0 ;;
    -h|--help) usage; exit 0 ;;
    -*) usage >&2; exit 2 ;;
    *) names="$names $(unit_name "$arg")" ;;
  esac
done
[ -n "$names" ] || { usage >&2; exit 2; }

repo="$(diablo_repo "$here")"
case "$repo" in /*) ;; *) echo "install-units: DIABLO_REPO_DIR must be an absolute path" >&2; exit 1 ;; esac
login="$(id -un)"
for value in "$repo" "$HOME" "$login"; do
  case "$value" in *[\#\&\\[:space:]]*) echo "install-units: $value holds a space, #, & or \\, which a unit cannot take" >&2; exit 1 ;; esac
done

for name in $names; do
  if [ ! -f "$here/deploy/$name" ]; then
    echo "install-units: no deploy/$name" >&2
    exit 1
  fi
  if system_unit "$name"; then
    echo "install-units: $name is a system unit; deploy/hub-install.sh installs it" >&2
    exit 1
  fi
done

for name in $names; do
  rendered="$(sed -e "s#@REPO@#$repo#g" -e "s#@HOME@#$HOME#g" -e "s#@USER@#$login#g" "$here/deploy/$name")"
  if [ "$print" = 1 ]; then
    printf '%s\n' "$rendered"
    continue
  fi
  mkdir -p "$units_dir"
  printf '%s\n' "$rendered" > "$units_dir/$name.new"
  mv "$units_dir/$name.new" "$units_dir/$name"
  echo "install-units: $name for $repo"
done
[ "$print" = 0 ] || exit 0

systemctl --user daemon-reload
for name in $names; do
  if [ "$enable" = 1 ]; then systemctl --user enable -q "$name"; fi
  if [ "$restart" = 1 ]; then systemctl --user restart "$name"; fi
done
