import { app } from "electron";
import { mkdirSync, existsSync, rmSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join } from "node:path";

export const HIDDEN = "--hidden";

const entry = () => join(process.env.XDG_CONFIG_HOME || join(homedir(), ".config"), "autostart", "diablo.desktop");
const args = process.platform === "win32" ? [HIDDEN] : [];

export function startsAtLogin(): boolean {
  if (process.platform === "linux") return existsSync(entry());
  return app.getLoginItemSettings({ args }).openAtLogin;
}

export function startAtLogin(on: boolean): void {
  if (process.platform !== "linux") return app.setLoginItemSettings({ openAtLogin: on, args });
  if (!on) return rmSync(entry(), { force: true });
  const program = (process.env.APPIMAGE || process.execPath).replace(/(["`$\\])/g, "\\$1");
  mkdirSync(dirname(entry()), { recursive: true });
  writeFileSync(entry(), `[Desktop Entry]\nType=Application\nName=Diablo\nExec="${program}" ${HIDDEN}\nX-GNOME-Autostart-enabled=true\n`);
}

/** The computer started the app, not him: it waits in the tray. */
export function startedQuietly(): boolean {
  return process.argv.includes(HIDDEN) || (process.platform === "darwin" && app.getLoginItemSettings().wasOpenedAtLogin);
}
