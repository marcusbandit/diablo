# bash completion for remind
_remind() {
  local cur prev cmd
  cur="${COMP_WORDS[COMP_CWORD]}"
  prev="${COMP_WORDS[COMP_CWORD-1]}"
  cmd=""
  for word in "${COMP_WORDS[@]:1:COMP_CWORD-1}"; do
    case "$word" in add|list|edit|pause|resume|now|when|overview|cancel|home|only|did|why|move|run) cmd="$word"; break ;; esac
  done
  case "$prev" in
    --db) COMPREPLY=($(compgen -f -- "$cur")); return ;;
    -r|--repeat) COMPREPLY=($(compgen -W "none hourly daily weekdays weekly manual" -- "$cur")); return ;;
    --awake|--home|--done) COMPREPLY=($(compgen -W "on off" -- "$cur")); return ;;
    --late) COMPREPLY=($(compgen -W "auto never 30 60 240" -- "$cur")); return ;;
  esac
  case "$cmd" in
    "") COMPREPLY=($(compgen -W "add list edit pause resume now when overview cancel home only did why move run --db --json --help" -- "$cur")) ;;
    add) COMPREPLY=($(compgen -W "--repeat --task --message --home-only --awake --done --late --why +10m +20m +30m +1h +2h +1d now" -- "$cur")) ;;
    list) COMPREPLY=($(compgen -W "--all --paused" -- "$cur")) ;;
    when) COMPREPLY=($(compgen -W "--repeat --count --id +10m +1h +1d now" -- "$cur")) ;;
    overview) COMPREPLY=($(compgen -W "--days --limit" -- "$cur")) ;;
    edit)
      if [ "$prev" = edit ]; then
        COMPREPLY=($(compgen -W "$(remind list --paused 2>/dev/null | sed -n 's/^#\([0-9]*\) .*/\1/p')" -- "$cur"))
      else
        COMPREPLY=($(compgen -W "--text --due --repeat" -- "$cur"))
      fi ;;
    cancel|pause|resume|now|did) COMPREPLY=($(compgen -W "$(remind list --paused 2>/dev/null | sed -n 's/^#\([0-9]*\) .*/\1/p')" -- "$cur")) ;;
    only)
      if [ "$prev" = only ]; then
        COMPREPLY=($(compgen -W "$(remind list --paused 2>/dev/null | sed -n 's/^#\([0-9]*\) .*/\1/p')" -- "$cur"))
      else
        COMPREPLY=($(compgen -W "--awake --home --done --late" -- "$cur"))
      fi ;;
    why|move)
      if [ "$prev" = "$cmd" ]; then
        COMPREPLY=($(compgen -W "$(remind list --paused 2>/dev/null | sed -n 's/^#\([0-9]*\) .*/\1/p')" -- "$cur"))
      elif [ "$cmd" = why ]; then
        COMPREPLY=($(compgen -W "--goal" -- "$cur"))
      else
        COMPREPLY=($(compgen -W "--because +10m +1h" -- "$cur"))
      fi ;;
    home)
      if [ "$prev" = home ]; then
        COMPREPLY=($(compgen -W "$(remind list --paused 2>/dev/null | sed -n 's/^#\([0-9]*\) .*/\1/p')" -- "$cur"))
      else
        COMPREPLY=($(compgen -W "on off" -- "$cur"))
      fi ;;
  esac
}
complete -F _remind remind
