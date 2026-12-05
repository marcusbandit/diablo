// A browser always loads the newest build from the hub, so it has nothing to install.
import type { Installer } from "./update";

export const installer: Installer = {
  available: false,
  installed: () => null,
  download: () => Promise.reject(new Error("nothing to install in a browser")),
  archive: () => null,
  canInstall: () => false,
  openInstallSettings: () => false,
  install: () => false,
};
