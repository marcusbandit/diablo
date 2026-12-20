# bash completion for diablo-people
_diablo_people_list() {
  diablo-people people 2>/dev/null | python3 -c 'import json,sys
d=json.loads(sys.stdin.read().strip().splitlines()[-1])
if sys.argv[1] == "groups":
    print("\n".join(str(g) for g in d.get("groups", [])))
else:
    for p in d.get("people", []):
        print(p["name"])
        for a in p.get("aliases", []): print(a)' "$1" 2>/dev/null
}

_diablo_people() {
  local cur prev cmd IFS=$'\n'
  cur="${COMP_WORDS[COMP_CWORD]}"
  prev="${COMP_WORDS[COMP_CWORD-1]}"
  cmd="${COMP_WORDS[1]}"
  if [[ $COMP_CWORD -eq 1 ]]; then
    COMPREPLY=($(compgen -W $'status\nscan\npeople\nshow\nunnamed\ngroup\nname\nrename\nalias\nunalias\nphoto-is\nforget-person\nforget-photo\n-h\n--help' -- "$cur"))
    return
  fi
  case "$prev" in
    --source) COMPREPLY=($(compgen -W $'all\npictures\nchat' -- "$cur")); return ;;
    --file) COMPREPLY=($(compgen -f -- "$cur")); return ;;
    --limit|--budget|--count|--side|--least|--face|--ref|--alias|--taken) return ;;
  esac
  case "$cmd" in
    scan) COMPREPLY=($(compgen -W $'--source\n--limit\n--budget' -- "$cur")) ;;
    show|rename|alias|unalias|forget-person)
      if [[ "$cur" == -* ]]; then
        COMPREPLY=($(compgen -W $'--count\n--side' -- "$cur"))
      elif [[ $COMP_CWORD -eq 2 ]]; then
        COMPREPLY=($(compgen -W "$(_diablo_people_list names)" -- "$cur"))
      fi ;;
    photo-is)
      if [[ $COMP_CWORD -eq 2 ]]; then
        COMPREPLY=($(compgen -W "$(_diablo_people_list names)" -- "$cur"))
      else
        COMPREPLY=($(compgen -W $'--file\n--base64\n--taken\n--ref\n--face\n--alias' -- "$cur"))
      fi ;;
    group|name)
      if [[ $COMP_CWORD -eq 2 ]]; then
        COMPREPLY=($(compgen -W "$(_diablo_people_list groups)" -- "$cur"))
      elif [[ "$cmd" == name ]]; then
        COMPREPLY=($(compgen -W $'--alias' -- "$cur"))
      else
        COMPREPLY=($(compgen -W $'--count' -- "$cur"))
      fi ;;
    unnamed) COMPREPLY=($(compgen -W $'--count\n--least' -- "$cur")) ;;
    forget-photo) COMPREPLY=($(compgen -f -- "$cur")) ;;
  esac
}
complete -F _diablo_people diablo-people
