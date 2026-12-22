p=$(cat)
if [ "$1" = bash ]; then
    case "$p" in
        *sudo* | *doas* | *pkexec* | *run0* | *machinectl* | *systemd-run* | *root* | *"su "* | *'su"'* | *'su\'* | *merge* | *worktree* | *.t3* | *"t3 "* | *t3_* | *.delete* | *.remove* | *commit* | *push* | *"git am"* | *"git tag"* | *"gh "* | *github.com* | *v1/questions* | *v1/chat* | *deviceask* | *"sleep "*) ;;
        *) exit 0 ;;
    esac
fi
printf '%s' "$p" | timeout 25 env PYTHONPATH="$3" DIABLO_HUB_DB="$4" "$2" -P -S -m hub.rules hook "$5"
r=$?
case $r in
    0 | 2) exit $r ;;
esac
echo "refused: the hub's check for root, merges, deletes and private details did not answer, so this did not run. Tell him in a line that it is broken; do not try another way around it." >&2
exit 2
