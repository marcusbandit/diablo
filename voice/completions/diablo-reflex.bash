# bash completion for diablo-reflex
_diablo_reflex() {
  local cur prev
  cur="${COMP_WORDS[COMP_CWORD]}"
  prev="${COMP_WORDS[COMP_CWORD-1]}"
  if [[ $COMP_CWORD -eq 1 ]]; then
    COMPREPLY=($(compgen -W "setup look plan run -h --help" -- "$cur"))
    return
  fi
  case "$prev" in
    --window)
      local wins
      wins="front $(hyprctl -j clients 2>/dev/null | python3 -c 'import json,sys
for c in json.load(sys.stdin):
    if c.get("mapped") and c.get("class"): print(c["class"])' 2>/dev/null)"
      COMPREPLY=($(compgen -W "$wins" -- "$cur"))
      return ;;
    --goal|--plan) return ;;
  esac
  case "${COMP_WORDS[1]}" in
    look) COMPREPLY=($(compgen -W "--window --pixels --icons" -- "$cur")) ;;
    plan) [[ "$cur" == -* ]] && COMPREPLY=($(compgen -W "--window" -- "$cur")) ;;
    run) COMPREPLY=($(compgen -W "--window --goal --plan --live --pixels" -- "$cur")) ;;
  esac
}
complete -F _diablo_reflex diablo-reflex
