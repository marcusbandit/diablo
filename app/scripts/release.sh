#!/usr/bin/env bash
# Publish the app as a GitHub release the in-app updater finds: tag app-vX.Y.Z on a commit that
# is on origin/main, the release APK attached as diablo-next-X.Y.Z.apk. Refuses a version or a
# versionCode that is not higher than the last release's, and an APK not signed with the key the
# phone's install has (DIABLO_RELEASE_CERT in ~/.config/diablo/local.env, else the last release's APK).
# Usage: scripts/release.sh [--dry-run] [--no-build] [--notes TEXT]
set -euo pipefail
cd "$(dirname "$0")/.."
export ANDROID_HOME="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-$HOME/Android/Sdk}}"

dry=0
build=1
notes=""
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) dry=1 ;;
    --no-build) build=0 ;;
    --notes) notes="${2:?--notes needs a text}"; shift ;;
    -h|--help) sed -n '2,6p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "release.sh: unknown argument $1" >&2; exit 1 ;;
  esac
  shift
done

die() { echo "release.sh: $*" >&2; exit 1; }
field() { sed -n "s/^ *$1: \"\{0,1\}\([^\",]*\)\"\{0,1\},.*/\1/p" "$2" | sed -n 1p; }

version=$(field version app.config.ts)
code=$(field versionCode app.config.ts)
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "version '$version' in app.config.ts is not X.Y.Z"
[[ "$code" =~ ^[0-9]+$ ]] || die "versionCode '$code' in app.config.ts is not a number"
tag="app-v$version"

git fetch -q --tags origin main
git merge-base --is-ancestor HEAD origin/main || die "HEAD is not on origin/main; release after the merge, from main"
[ -z "$(git status --porcelain -- .)" ] || die "app/ has uncommitted changes"
git rev-parse -q --verify "refs/tags/$tag" >/dev/null && die "$tag exists already; bump the version"

last=$(git tag -l 'app-v*' | sed 's/^app-v//' | { grep -E '^[0-9]+\.[0-9]+\.[0-9]+$' || true; } | sort -V | tail -1)
if [ -n "$last" ]; then
  [ "$(printf '%s\n%s\n' "$last" "$version" | sort -V | tail -1)" = "$version" ] && [ "$last" != "$version" ] \
    || die "version $version is not higher than the last release, $last"
  last_code=$({ git show "app-v$last:app/app.config.ts" 2>/dev/null || true; } | sed -n 's/^ *versionCode: \([0-9]*\),.*/\1/p' | sed -n 1p)
  [ -n "$last_code" ] && [ "$code" -gt "$last_code" ] || die "versionCode $code is not higher than $last's, ${last_code:-unknown}"
fi
echo "release.sh: $tag, versionCode $code (last: ${last:-none})"

if [ "$build" = 1 ]; then
  if command -v buildq >/dev/null; then buildq --local -- scripts/build.sh release; else scripts/build.sh release; fi
fi
apk=android/app/build/outputs/apk/release/app-release.apk
[ -f "$apk" ] || die "no $apk; build it with scripts/build.sh release"

tools=$(ls -d "$ANDROID_HOME"/build-tools/* | sort -V | tail -1)
badging=$("$tools/aapt2" dump badging "$apk" | sed -n 1p) || die "aapt2 cannot read $apk"
[[ "$badging" == *"versionCode='$code'"* && "$badging" == *"versionName='$version'"* ]] \
  || die "the APK is not $version ($code): $badging; rebuild it"
certof() { "$tools/apksigner" verify --print-certs "$1" | sed -n 's/.*certificate SHA-256 digest: //p' | sed -n 1p; }
cert=$(certof "$apk") || die "apksigner cannot verify $apk"
want=$({ sed -n 's/^DIABLO_RELEASE_CERT=//p' "${XDG_CONFIG_HOME:-$HOME/.config}/diablo/local.env" 2>/dev/null || true; } | tr -d '"'"'"' :' | tr 'A-F' 'a-f')
if [ -z "$want" ] && [ -n "$last" ]; then
  apks='.[] | select(.tag_name | test("^app-v[0-9]+\\.[0-9]+\\.[0-9]+$")) | .tag_name[5:] as $v | first(.assets[] | select((.name | endswith(".apk")) and ((.state // "uploaded") == "uploaded"))) | "\($v) \(.id)"'
  found=$(gh api --paginate 'repos/{owner}/{repo}/releases?per_page=100' --jq "$apks") || die "cannot list the releases on GitHub"
  newest=$(printf '%s\n' "$found" | sort -V | tail -1)
  if [ -n "$newest" ]; then
    previous=$(mktemp --suffix=.apk)
    trap 'rm -f "$previous"' EXIT
    gh api -H "Accept: application/octet-stream" "repos/{owner}/{repo}/releases/assets/${newest#* }" > "$previous" || die "cannot download app-v${newest%% *}'s APK"
    want=$(certof "$previous") || die "apksigner cannot verify app-v${newest%% *}'s APK"
  fi
fi
[ -n "$want" ] || die "set DIABLO_RELEASE_CERT in ~/.config/diablo/local.env to the SHA-256 of the key the phone's install is signed with; there is no earlier release APK to compare against"
[ "$cert" = "$want" ] || die "the APK is signed with ${cert:0:8}, the phone's install with ${want:0:8}; Android would refuse the update"

out="android/app/build/outputs/apk/release/diablo-next-$version.apk"
cp "$apk" "$out"
[ -n "$notes" ] || notes=$(git log -1 --format=%s)
if [ "$dry" = 1 ]; then
  echo "release.sh: would publish $tag at $(git rev-parse --short HEAD) with $out"
  exit 0
fi
gh release create "$tag" "$out" --target "$(git rev-parse HEAD)" --title "Diablo next $version" --notes "$notes"
echo "release.sh: published $tag; the app offers it on its next check"
