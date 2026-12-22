import { app } from "electron";
import { mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join } from "node:path";

export const HIDDEN = "--hidden";

const entry = () => join(process.env.XDG_CONFIG_HOME || join(homedir(), ".config"), "autostart", "diablo.desktop");
const exec = (file: string) => `Exec="${file.replace(/(["`$\\])/g, "\\$1")}" ${HIDDEN}`;
const args = process.platform === "win32" ? [HIDDEN] : [];

export function startsAtLogin(): boolean {
  if (process.platform === "linux") {
    try {
      return !/^(?:Hidden=true|X-GNOME-Autostart-enabled=false)\s*$/im.test(readFileSync(entry(), "utf8"));
    } catch {
      return false;
    }
  }
  return app.getLoginItemSettings({ args }).openAtLogin;
}

export function startAtLogin(on: boolean): void {
  if (process.platform !== "linux") return app.setLoginItemSettings({ openAtLogin: on, args });
  if (!on) return rmSync(entry(), { force: true });
  mkdirSync(dirname(entry()), { recursive: true });
  writeFileSync(entry(), `[Desktop Entry]\nType=Application\nName=Diablo\n${exec(process.env.APPIMAGE || process.execPath)}\nX-GNOME-Autostart-enabled=true\n`);
}

/**
 * An AppImage has its version in its name, so after an update the entry has to name the new file. Only that
 * line changes: a desktop's own settings switch the entry off inside it.
 */
export function keepLoginEntry(file = process.env.APPIMAGE || process.execPath): void {
  if (process.platform !== "linux" || !app.isPackaged) return;
  try {
    const was = readFileSync(entry(), "utf8");
    const now = was.replace(/^Exec=.*$/m, () => exec(file));
    if (now !== was) writeFileSync(entry(), now);
  } catch {}
}

/** The computer started the app, not him: it waits in the tray. */
export function startedQuietly(): boolean {
  return process.argv.includes(HIDDEN) || (process.platform === "darwin" && app.getLoginItemSettings().wasOpenedAtLogin);
}
