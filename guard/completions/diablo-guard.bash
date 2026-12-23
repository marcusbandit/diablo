# bash completion for diablo-guard
_diablo_guard() {
  [[ $COMP_CWORD -eq 1 ]] && COMPREPLY=($(compgen -W "status on off -h --help" -- "${COMP_WORDS[COMP_CWORD]}"))
}
complete -F _diablo_guard diablo-guard
