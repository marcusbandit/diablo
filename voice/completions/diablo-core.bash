_diablo_core() {
  local cur=${COMP_WORDS[COMP_CWORD]} prev=${COMP_WORDS[COMP_CWORD-1]}
  if (( COMP_CWORD == 1 )); then
    COMPREPLY=($(compgen -W "serve run sessions" -- "$cur")); return
  fi
  case "$prev" in
    --cwd) COMPREPLY=($(compgen -d -- "$cur")); return ;;
    --brain) COMPREPLY=($(compgen -W "imp fiend baron viscount marquis duke lord" -- "$cur")); return ;;
  esac
  case "${COMP_WORDS[1]}" in
    serve) COMPREPLY=($(compgen -W "--port --cwd" -- "$cur")) ;;
    run) COMPREPLY=($(compgen -W "--cwd --brain -" -- "$cur")) ;;
    sessions) COMPREPLY=($(compgen -W "list" -- "$cur")) ;;
  esac
}
complete -F _diablo_core diablo-core
