import { app, net, shell } from "electron";
import { AppImageUpdater, NsisUpdater } from "electron-updater";
import { keepLoginEntry } from "./login.ts";
import type { Update } from "./calls.ts";
import { newestAfter, releaseFiles, releasePage } from "./versions.ts";

declare const DIABLO_REPO: string;

const EVERY_MS = 6 * 3600_000;

/**
 * Finds a newer version on GitHub. On Windows, and in an AppImage, it is fetched, checked against its
 * checksum and put in when the app closes. macOS lets only a signed app replace itself, so there the
 * page of the release opens instead.
 */
export class Updates {
  found: Update | null = null;
  checking = false;
  #updater: NsisUpdater | AppImageUpdater | null = null;

  constructor(readonly tell: () => void) {}

  start(): void {
    if (!DIABLO_REPO || !app.isPackaged) return;
    setTimeout(() => void this.check(), 15_000);
    setInterval(() => void this.check(), EVERY_MS);
  }

  async check(): Promise<void> {
    if (!DIABLO_REPO || this.checking || this.found?.ready) return;
    this.#set(true);
    try {
      const version = await newestAfter(app.getVersion(), DIABLO_REPO, net.fetch as typeof fetch);
      if (version) {
        this.found = { version, ready: false };
        await this.#fetch(version).catch((e: unknown) => console.error("update", e));
      }
    } catch (e) {
      console.error("update", e);
    } finally {
      this.#set(false);
    }
  }

  async #fetch(version: string): Promise<void> {
    const own = process.platform === "win32" ? NsisUpdater : process.env.APPIMAGE ? AppImageUpdater : null;
    if (!own || !app.isPackaged) return;
    const updater = (this.#updater ??= this.#make(own, version));
    updater.setFeedURL({ provider: "generic", url: releaseFiles(DIABLO_REPO, version) });
    updater.logger = null;
    updater.autoInstallOnAppQuit = true;
    updater.autoDownload = false;
    const result = await updater.checkForUpdates();
    if (result?.updateInfo.version !== version) return;
    await updater.downloadUpdate();
    this.found = { version, ready: true };
  }

  #make(own: typeof NsisUpdater | typeof AppImageUpdater, version: string): NsisUpdater | AppImageUpdater {
    const updater = new own({ provider: "generic", url: releaseFiles(DIABLO_REPO, version) });
    updater.on("appimage-filename-updated", (file) => keepLoginEntry(file));
    return updater;
  }

  /** The app starts again by itself for another reason, and must find its own file where it was. */
  leaveForLater(): void {
    if (this.#updater) this.#updater.autoInstallOnAppQuit = false;
  }

  /** Puts the version in that was found, or opens its page where the app cannot. */
  take(quitting: () => void): void {
    if (!this.found) return;
    if (this.found.ready && this.#updater) {
      quitting();
      this.#updater.quitAndInstall(true, true);
    } else void shell.openExternal(releasePage(DIABLO_REPO, this.found.version));
  }

  #set(checking: boolean): void {
    this.checking = checking;
    this.tell();
  }
}
