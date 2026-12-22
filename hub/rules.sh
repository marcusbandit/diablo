PATH=/usr/local/bin:/usr/bin:/bin
p=$(cat)
if [ "$1" = bash ]; then
    case "$DIABLO_SESSION_KEY$p" in
        [!{]*ssh* | [!{]*scp* | [!{]*sftp* | [!{]*rsync*) ;;
        *sudo* | *doas* | *pkexec* | *run0* | *machinectl* | *systemd-run* | *root* | *"su "* | *'su"'* | *'su\'* | *merge* | *worktree* | *.t3* | *"t3 "* | *t3_* | *.delete* | *.remove* | *commit* | *push* | *"git am"* | *"git tag"* | *"gh "* | *github.com* | *v1/questions* | *v1/chat* | *deviceask* | *"sleep "*) ;;
        *) exit 0 ;;
    esac
fi
if [ -n "$DIABLO_SESSION_KEY" ] && command -v curl >/dev/null; then
    said=$(printf '%s' "$p" | curl -q -sf --noproxy '*' -m 25 -H "X-Diablo-Session: $DIABLO_SESSION_KEY" -H "Content-Type: application/json" --data-binary @- "$DIABLO_HUB_URL/v1/session/hook/rules")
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
    printf '%s' "$p" | timeout 25 env PYTHONPATH="$3" DIABLO_HUB_DB="$4" "$2" -P -S -m hub.rules hook "$5"
    r=$?
fi
case $r in
    0 | 2) exit $r ;;
esac
echo "refused: the hub's check for root, merges, deletes and private details did not answer, so this did not run. Tell him in a line that it is broken; do not try another way around it." >&2
exit 2
