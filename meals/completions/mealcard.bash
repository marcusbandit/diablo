_mealcard() {
    local cur=${COMP_WORDS[COMP_CWORD]}
    if (( COMP_CWORD == 1 )); then
        COMPREPLY=($(compgen -W "show status daemon --help" -- "$cur"))
        return
    fi
    COMPREPLY=($(compgen -W "--help" -- "$cur"))
}
complete -F _mealcard mealcard
