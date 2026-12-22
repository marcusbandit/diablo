PATH=/usr/local/bin:/usr/bin:/bin
p=$(cat)
kind=$1 marks=$2
if [ ! -s "$marks" ]; then
    case $kind in
        change) exit 0 ;;
        bash)
            case "$p" in
                *curl* | *wget* | *"gh "* | *lynx* | *w3m* | *urllib* | *requests.* | *"fetch("* | *links* | *"xh "* | *http*) ;;
                *"clone"* | *"fetch "* | *"pull "* | *"npm "* | *"yarn "* | *"pip"*" "* | *"cargo "* | *"yay "* | *"paru "*) ;;
                *submodule* | *"remote "* | *"dig "* | *"host "* | *nslookup* | *whois* | *yt-dlp*) ;;
                *) exit 0 ;;
            esac
            ;;
        "a web page" | "a web search") { [ -d "${marks%/*}" ] || mkdir -p "${marks%/*}"; printf '%s\n' "$kind" >>"$marks"; } 2>/dev/null && exit 0 ;;
    esac
elif [ "$kind" = "a web search" ] && [ -w "$marks" ]; then
    { grep -qxF "$kind" "$marks" || printf '%s\n' "$kind" >>"$marks"; } 2>/dev/null && touch "$marks" && exit 0
fi
if [ -n "$DIABLO_SESSION_KEY" ] && command -v curl >/dev/null; then
    said=$(printf '%s' "$p" | curl -q -sf --noproxy '*' -m 25 -H "X-Diablo-Session: $DIABLO_SESSION_KEY" -H "Content-Type: application/json" --data-binary @- "$DIABLO_HUB_URL/v1/session/hook/outside")
    r=$?
    if [ $r = 0 ]; then
        case ${said%%"
"*} in
            0) r=0 ;;
            2) r=2 ;;
            *) r=1 ;;
        esac
        said=${said#*"
"}
        [ "$said" = "$r" ] && said=
        [ $r = 0 ] && printf '%s' "$said"
        [ $r = 2 ] && printf '%s\n' "$said" >&2
    else
        r=1
    fi
else
    printf '%s' "$p" | timeout 25 env PYTHONPATH="$4" "$3" -P -S -m hub.outside hook "$5" "$marks"
    r=$?
fi
case $r in
    0 | 2) exit $r ;;
esac
echo "refused: the hub's check for turns that read text from outside did not answer, so this did not run. Tell him in a line that it is broken; do not try another way around it." >&2
exit 2
