#!/usr/bin/env bash
# Build Diablo.app for the iOS simulator into app/ios-build/. Needs a Mac with Xcode.
# When ios-build/Diablo.app is there already, from a build with the same native side, only the
# JavaScript in it is replaced, which takes a minute instead of fifteen.
# Usage: scripts/ios-build.sh
set -euo pipefail
cd "$(dirname "$0")/.."
export NODE_ENV=production CI=1 EXPO_NO_TELEMETRY=1
unset EXPO_PUBLIC_DIABLO_HUBS
out=ios-build/Diablo.app

if [ ! -d "$out" ]; then
  bunx expo prebuild --platform ios --clean
  workspace=$(ls -d ios/*.xcworkspace)
  scheme=$(basename "$workspace" .xcworkspace)
  xcodebuild -workspace "$workspace" -scheme "$scheme" -configuration Release -sdk iphonesimulator \
    -destination "generic/platform=iOS Simulator" -derivedDataPath ios/build \
    ONLY_ACTIVE_ARCH=YES ARCHS=arm64 COMPILER_INDEX_STORE_ENABLE=NO build > ios-build.log 2>&1 \
    || { grep -E "error:|\*\* BUILD" ios-build.log | head -40; tail -60 ios-build.log; exit 1; }
  mkdir -p ios-build
  cp -R "$(ls -d ios/build/Build/Products/Release-iphonesimulator/*.app)" "$out"
  exit 0
fi

rm -rf "$out/assets" "$out/main.jsbundle"
bunx expo export:embed --platform ios --dev false --entry-file index.ts --bundle-output "$out/main.jsbundle" --assets-dest "$out"
codesign --force --sign - --preserve-metadata=identifier,entitlements,flags "$out"
