#!/usr/bin/env bash
# Build Diablo for a real iPhone and send it to TestFlight. Needs a Mac with Xcode, and from an Apple
# developer account APPLE_TEAM_ID, APPLE_KEY_ID, APPLE_ISSUER_ID and APPLE_KEY_P8 (docs/iphone.md).
# Without them it builds the same app unsigned, which shows that it compiles for a phone, and stops.
# Usage: scripts/ios-device.sh
set -euo pipefail
cd "$(dirname "$0")/.."
export NODE_ENV=production CI=1 EXPO_NO_TELEMETRY=1
unset EXPO_PUBLIC_DIABLO_HUBS
# Kept from everything the build runs.
p8="${APPLE_KEY_P8:-}"
unset APPLE_KEY_P8

bunx expo prebuild --platform ios --clean
workspace=$(ls -d ios/*.xcworkspace)
scheme=$(basename "$workspace" .xcworkspace)
archive=ios/build/Diablo.xcarchive

# Built unsigned either way. A signed archive wants a development profile, and Apple makes one only
# for an account that has a device registered. Signing for the store happens at the export.
xcodebuild archive -workspace "$workspace" -scheme "$scheme" -configuration Release -destination "generic/platform=iOS" \
  -archivePath "$archive" -derivedDataPath ios/build COMPILER_INDEX_STORE_ENABLE=NO CODE_SIGNING_ALLOWED=NO > ios/build.log 2>&1 \
  || { grep -E "error:|\*\* ARCHIVE" ios/build.log | head -40; tail -60 ios/build.log; exit 1; }

if [ -z "$p8" ]; then
  echo "::notice::It builds for a real iPhone. Nothing was sent: Apple's keys are not in the secrets yet (docs/iphone.md)."
  exit 0
fi

key=$(mktemp -d)/key.p8
trap 'rm -f "$key"' EXIT
(umask 077 && printf '%s\n' "$p8" > "$key")
cat > ios/export.plist <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>method</key><string>app-store-connect</string>
<key>destination</key><string>upload</string>
<key>signingStyle</key><string>automatic</string>
<key>teamID</key><string>$APPLE_TEAM_ID</string>
<key>manageAppVersionAndBuildNumber</key><true/>
<key>testFlightInternalTestingOnly</key><true/>
</dict></plist>
PLIST
xcodebuild -exportArchive -archivePath "$archive" -exportPath ios/build/export -exportOptionsPlist ios/export.plist \
  -allowProvisioningUpdates -authenticationKeyPath "$key" -authenticationKeyID "$APPLE_KEY_ID" -authenticationKeyIssuerID "$APPLE_ISSUER_ID"
