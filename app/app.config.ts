import type { ConfigContext, ExpoConfig } from "expo/config";

// Built side by side with the old app (phone/) under its own id until the cutover in #91,
// which moves this app onto com.marcusrosado.diablo and deletes phone/ and web/.
const BG = "#202326";

export default ({ config }: ConfigContext): ExpoConfig => ({
  ...config,
  name: "Diablo next",
  slug: "diablo-next",
  version: "0.42.0",
  scheme: "diablo-next",
  orientation: "default",
  userInterfaceStyle: "dark",
  backgroundColor: BG,
  icon: "./assets/images/icon.png",
  android: {
    package: "com.marcusrosado.diablo.next",
    versionCode: 61,
    // The photo picker needs no permission, and nothing here opens the camera.
    blockedPermissions: ["android.permission.CAMERA"],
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
  web: { bundler: "metro", output: "single" },
  plugins: [
    "expo-router",
    "expo-secure-store",
    "expo-sqlite",
    ["expo-splash-screen", { image: "./assets/images/splash.png", imageWidth: 160, backgroundColor: BG }],
    // Health Connect's client needs Android 8.
    ["expo-build-properties", { android: { usesCleartextTraffic: true, minSdkVersion: 26 } }],
    "./plugins/with-activity",
  ],
  experiments: { typedRoutes: false },
});
