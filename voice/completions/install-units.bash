# bash completion for deploy/install-units.sh
_diablo_install_units() {
  local cur="${COMP_WORDS[COMP_CWORD]}"
  if [[ "$cur" == -* ]]; then
    COMPREPLY=($(compgen -W "--print --enable --restart --list -h --help" -- "$cur"))
  else
    COMPREPLY=($(compgen -W "$("${COMP_WORDS[0]}" --list 2>/dev/null)" -- "$cur"))
  fi
}
complete -F _diablo_install_units install-units.sh
