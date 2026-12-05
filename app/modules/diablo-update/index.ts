import { Platform } from "react-native";
import { requireOptionalNativeModule } from "expo";

/** A build of the app: the version a person reads and the code Android compares. */
export type Build = { package: string; name: string; code: number };

/** What Android reads from an APK on disk. */
export type Archive = Build & { sameSigner: boolean };

type Native = {
  installed(): Build;
  archive(path: string): Archive | null;
  canInstall(): boolean;
  openInstallSettings(): boolean;
  install(contentUri: string): boolean;
};

const native = Platform.OS === "android" ? requireOptionalNativeModule<Native>("DiabloUpdate") : null;

/** The app updating itself (modules/diablo-update). Off Android there is nothing to install. */
export const updater = {
  available: native != null,
  installed: (): Build | null => native?.installed() ?? null,
  archive: (path: string): Archive | null => native?.archive(path) ?? null,
  canInstall: (): boolean => native?.canInstall() ?? false,
  openInstallSettings: (): boolean => native?.openInstallSettings() ?? false,
  install: (contentUri: string): boolean => native?.install(contentUri) ?? false,
};
