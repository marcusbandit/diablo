// The phone's side of updating: Android reads and installs the APK, expo-file-system downloads it
// into the app's cache, where the installer can read it through expo's file provider. The browser
// has nothing to install (installer.web.ts).
import { Directory, File, Paths } from "expo-file-system";

import { updater } from "../modules/diablo-update";
import type { Installer } from "./update";

const folder = () => new Directory(Paths.cache, "updates");

export const installer: Installer = {
  available: updater.available,
  installed: updater.installed,
  async download(uri, headers, name, onProgress) {
    const dir = folder();
    if (dir.exists) for (const old of dir.list()) old.delete();
    else dir.create({ intermediates: true });
    const target = new File(dir, name);
    const file = await File.downloadFileAsync(uri, target, {
      headers,
      idempotent: true,
      onProgress: ({ bytesWritten, totalBytes }) => onProgress(totalBytes > 0 ? Math.min(1, bytesWritten / totalBytes) : -1),
    });
    return file.uri;
  },
  archive: updater.archive,
  canInstall: updater.canInstall,
  openInstallSettings: updater.openInstallSettings,
  install: (path) => updater.install(new File(path).contentUri),
};
