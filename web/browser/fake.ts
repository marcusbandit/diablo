import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const REPO = join(import.meta.dir, "../..");
const PORT = Number(process.env.FAKE_HUB_PORT ?? 8797);

export const TOKEN = "fake-hub-master-token-0123456789abcdef";
export const HUB = `http://127.0.0.1:${PORT}`;
export const ONLY = process.env.BROWSER_ONLY;
export const BROWSERS = [
  { name: "firefox", path: process.env.FIREFOX_BIN ?? Bun.which("firefox") },
  { name: "chrome", path: process.env.CHROME_BIN ?? Bun.which("google-chrome-stable") ?? Bun.which("google-chrome") ?? Bun.which("chromium") },
] as const;

/** Starts a fake hub with data of its own, and gives what stops it. */
export async function startHub(): Promise<() => Promise<void>> {
  const data = mkdtempSync(join(tmpdir(), "diablo-browser-"));
  const hub = Bun.spawn(
    ["uv", "run", "-q", "--no-project", "--with-requirements", "hub/requirements.txt", "web/dev/fakehub.py", "--port", String(PORT), "--data", data],
    { cwd: REPO, stdout: "ignore", stderr: "ignore" },
  );
  const stop = async () => {
    hub.kill();
    await hub.exited;
    rmSync(data, { recursive: true, force: true });
  };
  for (let i = 0; i < 600; i++) {
    if (await fetch(`${HUB}/v1/health`).then((r) => r.ok, () => false)) return stop;
    await Bun.sleep(200);
  }
  await stop();
  throw new Error("the fake hub did not start");
}
