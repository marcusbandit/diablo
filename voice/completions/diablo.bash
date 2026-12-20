_diablo() {
  local cur=${COMP_WORDS[COMP_CWORD]} prev=${COMP_WORDS[COMP_CWORD-1]}
  local steps="welcome network hub brain talk voice phone orb hue mail reminders camera t3 standby values status steps components"
  if (( COMP_CWORD == 1 )); then
    COMPREPLY=($(compgen -W "setup train reset rename test tasks talk agent messages -c -r" -- "$cur"))
    return
  fi
  case ${COMP_WORDS[1]} in
    setup)
      if [[ $prev == --answers || $prev == --home ]]; then
        COMPREPLY=($(compgen -f -- "$cur"))
      elif [[ $cur == -* ]]; then
        COMPREPLY=($(compgen -W "--answers --yes --dry-run --home --help" -- "$cur"))
      else
        COMPREPLY=($(compgen -W "$steps" -- "$cur"))
      fi
      ;;
    train)
      (( COMP_CWORD == 2 )) && COMPREPLY=($(compgen -W "voice agent" -- "$cur"))
      ;;
    reset|rename|test)
      (( COMP_CWORD == 2 )) && COMPREPLY=($(compgen -W "voice" -- "$cur"))
      ;;
    tasks)
      if (( COMP_CWORD == 2 )); then
        COMPREPLY=($(compgen -W "list show add tell cancel retry help" -- "$cur"))
      else
        COMPREPLY=($(compgen -W "--json --limit" -- "$cur"))
      fi
      ;;
    messages)
      if (( COMP_CWORD == 2 )); then
        COMPREPLY=($(compgen -W "login check read" -- "$cur"))
      elif (( COMP_CWORD == 3 )) && [[ ${COMP_WORDS[2]} == login || ${COMP_WORDS[2]} == check ]]; then
        COMPREPLY=($(compgen -W "telegram discord" -- "$cur"))
      fi
      ;;
  esac
}
complete -F _diablo diablo
