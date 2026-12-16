# bash completion for diablo-live
_diablo_live() {
  local cur="${COMP_WORDS[COMP_CWORD]}" prev="${COMP_WORDS[COMP_CWORD-1]}"
  if [[ $COMP_CWORD -eq 1 ]]; then
    COMPREPLY=($(compgen -W "run report intro -h --help" -- "$cur"))
  elif [[ "$prev" == --days ]]; then
    COMPREPLY=($(compgen -W "1 7 30" -- "$cur"))
  elif [[ "${COMP_WORDS[1]}" == report ]]; then
    COMPREPLY=($(compgen -W "--days" -- "$cur"))
  fi
}
complete -F _diablo_live diablo-live
