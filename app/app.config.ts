import { readFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";
import type { ConfigContext, ExpoConfig } from "expo/config";

// Built side by side with the old app (phone/) under its own id until the cutover in #91,
// which moves this app onto com.marcusrosado.diablo and deletes phone/ and web/.
const BG = "#202326";
const CAMERA = "Diablo attaches photos you take to your messages and scans the food you log.";

function local(key: string): string {
  if (process.env[key]) return process.env[key] as string;
  const base = process.env.XDG_CONFIG_HOME || join(homedir(), ".config");
  const file = process.env.DIABLO_LOCAL_ENV || join(base, "diablo", "local.env");
  let lines: string[] = [];
  try {
    lines = readFileSync(file, "utf8").split("\n");
  } catch {
    return "";
  }
  let found = "";
  for (const raw of lines) {
    const match = raw.trim().match(/^(?:export\s+)?([A-Z0-9_]+)\s*=\s*(.*)$/);
    if (match && match[1] === key) found = match[2].replace(/^(["'])(.*)\1$/, "$2");
  }
  return found;
}

const APP_ID = local("DIABLO_APP_ID") || "com.marcusrosado.diablo.next";

export default ({ config }: ConfigContext): ExpoConfig => ({
  ...config,
  name: "Diablo next",
  slug: "diablo-next",
  version: "0.86.0",
  scheme: "diablo-next",
  orientation: "default",
  userInterfaceStyle: "dark",
  backgroundColor: BG,
  icon: "./assets/images/icon.png",
  android: {
    package: APP_ID,
    versionCode: 105,
    allowBackup: false,
    predictiveBackGestureEnabled: true,
    softwareKeyboardLayoutMode: "resize",
    backgroundColor: BG,
    adaptiveIcon: {
      foregroundImage: "./assets/images/adaptive-foreground.png",
      monochromeImage: "./assets/images/adaptive-monochrome.png",
      backgroundColor: "#F2F1EE",
    },
  },
  ios: {
    bundleIdentifier: APP_ID,
    // The hub's own pairing links. On Android the old app has this scheme.
    scheme: "diablo",
    buildNumber: "103",
    supportsTablet: true,
    config: { usesNonExemptEncryption: false },
    infoPlist: {
      CFBundleDisplayName: "Diablo",
      NSAppTransportSecurity: { NSAllowsArbitraryLoads: true },
      NSLocalNetworkUsageDescription: "Diablo connects to your hub on this network.",
      NSCameraUsageDescription: CAMERA,
      NSPhotoLibraryUsageDescription: "Diablo attaches photos you pick to your messages.",
    },
  },
  web: { bundler: "metro", output: "single" },
  plugins: [
    "expo-router",
    "expo-secure-store",
    "expo-sqlite",
    ["expo-font", { android: { fonts: ["./assets/fonts/BricolageGrotesque-Medium.ttf", "./assets/fonts/BricolageGrotesque-ExtraBold.ttf"] } }],
    ["expo-splash-screen", { image: "./assets/images/splash.png", imageWidth: 160, backgroundColor: BG }],
    // The barcode scanner in Meals. It takes no video, so it asks for no microphone.
    ["expo-camera", { cameraPermission: CAMERA, microphonePermission: false, recordAudioAndroid: false }],
    // Health Connect's client needs Android 8.
    ["expo-build-properties", { android: { usesCleartextTraffic: true, minSdkVersion: 26 } }],
    "./plugins/with-activity",
  ],
  experiments: { typedRoutes: false },
});
