import Constants from "expo-constants";
import { Platform } from "react-native";

import { S } from "./strings";
import type { Build } from "./update";

/** The app's version for Settings. Only Android reads the installed build; an iPhone app carries its own number. */
export function versionName(installed: Build | null): string {
  if (installed) return installed.name;
  return Platform.OS === "web" ? S.settings.web : (Constants.expoConfig?.version ?? "");
}
