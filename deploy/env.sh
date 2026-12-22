# Sourced by the deploy scripts: values from this box's local.env (deploy/local.env.example).
# A value in the environment, or one the calling script already sourced, wins over the file.
DIABLO_LOCAL_ENV="${DIABLO_LOCAL_ENV:-${XDG_CONFIG_HOME:-$HOME/.config}/diablo/local.env}"

diablo_setting() {
  case "$1" in "" | [0-9]* | *[!A-Za-z0-9_]*) return 1 ;; esac
  eval "_value=\"\${$1:-}\""
  if [ -z "$_value" ] && [ -f "$DIABLO_LOCAL_ENV" ]; then
    _value="$(sed -n "s/^[[:space:]]*\(export[[:space:]]\{1,\}\)\{0,1\}$1=//p" "$DIABLO_LOCAL_ENV" | tail -n 1)"
    _value="$(printf '%s' "$_value" | sed -e "s/^\"\(.*\)\"$/\1/" -e "s/^'\(.*\)'$/\1/")"
  fi
  case "$_value" in
    "~") _value="$HOME" ;;
    "~/"*) _value="$HOME/${_value#"~/"}" ;;
    "\$HOME/"*) _value="$HOME/${_value#"\$HOME/"}" ;;
  esac
  printf '%s' "${_value:-${2:-}}"
}

diablo_repo() {
  _repo="$(diablo_setting DIABLO_REPO_DIR "$1")"
  printf '%s' "${_repo%/}"
}

diablo_fleet_host() {
  diablo_setting DIABLO_FLEET | tr ';' '\n' | awk -v role="$1" '{ for (i = 2; i <= NF; i++) if (tolower($i) == role) { print $1; exit } }'
}

diablo_host() {
  _host="$(diablo_setting "$1")"
  [ -n "$_host" ] || _host="$(diablo_fleet_host "$2")"
  if [ -z "$_host" ]; then
    echo "$(basename "$0"): no $2 box; set $1, or a $2 entry in DIABLO_FLEET, in $DIABLO_LOCAL_ENV" >&2
    return 1
  fi
  printf '%s' "$_host"
}
