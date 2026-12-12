_diablo_ears() {
  local cur=${COMP_WORDS[COMP_CWORD]}
  if (( COMP_CWORD == 1 )); then
    COMPREPLY=($(compgen -W "train retrain status share chimes mouth timings said faces tour recordings recheck restart run" -- "$cur"))
  elif [[ ${COMP_WORDS[1]} == train || ${COMP_WORDS[1]} == retrain ]]; then
    if [[ ${COMP_WORDS[COMP_CWORD-1]} == --word ]]; then
      COMPREPLY=($(compgen -W "diablo milim" -- "$cur"))
    elif [[ ${COMP_WORDS[1]} == train ]]; then
      COMPREPLY=($(compgen -W "--fresh --word" -- "$cur"))
    else
      COMPREPLY=($(compgen -W "--word" -- "$cur"))
    fi
  elif [[ ${COMP_WORDS[1]} == restart ]]; then
    COMPREPLY=($(compgen -W "--now" -- "$cur"))
  elif [[ ${COMP_WORDS[1]} == recheck ]]; then
    COMPREPLY=($(compgen -W "last $(ls ~/.local/share/diablo/turns/ 2>/dev/null | sed -n 's/\.wav$//p' | tail -20)" -- "$cur"))
  elif [[ ${COMP_WORDS[1]} == mouth ]] && (( COMP_CWORD == 2 )); then
    COMPREPLY=($(compgen -W "open show set" -- "$cur"))
  elif [[ ${COMP_WORDS[1]} == timings ]]; then
    if [[ ${COMP_WORDS[COMP_CWORD-1]} == --html ]]; then
      COMPREPLY=($(compgen -f -- "$cur"))
    else
      COMPREPLY=($(compgen -W "--last --html --medians --hub" -- "$cur"))
    fi
  elif [[ ${COMP_WORDS[1]} == faces ]]; then
    COMPREPLY=($(compgen -W "--json" -- "$cur"))
  elif [[ ${COMP_WORDS[1]} == said ]]; then
    COMPREPLY=($(compgen -W "--last --json" -- "$cur"))
  fi
}
complete -F _diablo_ears diablo-ears
