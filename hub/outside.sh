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
        "a web page" | "a web search") printf '%s\n' "$kind" >>"$marks" && exit 0 ;;
    esac
elif [ "$kind" = "a web search" ]; then
    grep -qxF "$kind" "$marks" || printf '%s\n' "$kind" >>"$marks"
    touch "$marks"
    exit 0
fi
printf '%s' "$p" | timeout 25 env PYTHONPATH="$4" "$3" -P -S -m hub.outside hook "$5" "$marks"
r=$?
case $r in
    0 | 2) exit $r ;;
esac
echo "refused: the hub's check for turns that read text from outside did not answer, so this did not run. Tell him in a line that it is broken; do not try another way around it." >&2
exit 2
