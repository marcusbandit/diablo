# Sourced by the deploy scripts: values from this box's local.env (deploy/local.env.example).
# A value set in the environment wins over the file, as in hub/localenv.py.
DIABLO_LOCAL_ENV="${DIABLO_LOCAL_ENV:-${XDG_CONFIG_HOME:-$HOME/.config}/diablo/local.env}"

diablo_setting() {
  _value="$(printenv "$1" 2>/dev/null || true)"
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
