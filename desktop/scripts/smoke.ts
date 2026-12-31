/**
 * Starts the packaged app against a fake hub and uses it: choosing the hub, pairing, what the page may
 * and may not do, notifications, links, start at login and the window coming back. Pictures go to
 * captures/. The app is driven from outside, so what is tested is what is handed out.
 *
 *     bun scripts/smoke.ts <the app's program>
 */
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { networkInterfaces, tmpdir } from "node:os";
import { join } from "node:path";
import { chromium, type Browser, type Page } from "playwright-core";

const [program, ...before] = process.argv.slice(2);
if (!program) throw new Error("usage: bun scripts/smoke.ts <the app's program>");
const REPO = join(import.meta.dir, "../..");
const SHOTS = join(import.meta.dir, "../captures");
const TOKEN = "fake-hub-master-token-0123456789abcdef";
const PORT = 8791;
const DEBUG = 9333;
const lan = Object.values(networkInterfaces()).flat().find((a) => a && a.family === "IPv4" && !a.internal)?.address ?? "127.0.0.1";
const HUB = `http://${lan}:${PORT}`;
const data = mkdtempSync(join(tmpdir(), "diablo-smoke-"));
const args = [...before, `--user-data-dir=${join(data, "app")}`, `--remote-debugging-port=${DEBUG}`, "--use-fake-device-for-media-stream"];
mkdirSync(SHOTS, { recursive: true });

const steps: string[] = [];
function check(name: string, ok: unknown): void {
  steps.push(`${ok ? "ok  " : "FAIL"} ${name}`);
  console.log(steps.at(-1));
  if (!ok) process.exitCode = 1;
}
async function until<T>(what: string, look: () => Promise<T | null | undefined | false> | T | null | undefined | false, ms = 20_000): Promise<T> {
  const end = Date.now() + ms;
  for (;;) {
    const got = await Promise.resolve().then(look).catch(() => null);
    if (got) return got;
    if (Date.now() > end) throw new Error(`waited ${ms / 1000} s for ${what}`);
    await Bun.sleep(200);
  }
}
const hubCall = (path: string, body?: unknown) =>
  fetch(`${HUB}${path}`, { method: "POST", headers: { "X-Diablo-Token": TOKEN, "Content-Type": "application/json" }, body: JSON.stringify(body ?? {}) }).then((r) => r.json() as Promise<Record<string, unknown>>);

const start = () => Bun.spawn([program, ...args], { stdout: "ignore", stderr: "inherit" });
let browser: Browser | null = null;
async function page(where: (url: string) => boolean): Promise<Page> {
  return until("the app's window", async () => {
    if (!browser?.isConnected()) browser = await chromium.connectOverCDP(`http://127.0.0.1:${DEBUG}`, { timeout: 3000 });
    const found = browser.contexts().flatMap((c) => c.pages()).find((p) => where(p.url()));
    if (!found) await browser.close();
    return found;
  }, 40_000).catch(async (e) => {
    console.log("open:", await fetch(`http://127.0.0.1:${DEBUG}/json`).then((r) => r.text(), String));
    throw e;
  });
}
const shot = (p: Page, name: string) => p.screenshot({ path: join(SHOTS, `${name}.png`), timeout: 10_000 }).catch((e) => console.log(`no picture of ${name}: ${e}`));
async function narrow(p: Page, name: string): Promise<void> {
  const cdp = await p.context().newCDPSession(p);
  await cdp.send("Emulation.setDeviceMetricsOverride", { width: 400, height: 780, deviceScaleFactor: 1, mobile: false });
  await Bun.sleep(300);
  await shot(p, name);
  await cdp.send("Emulation.clearDeviceMetricsOverride");
  await cdp.detach();
}
const out = async (cmd: string[]) => {
  const p = Bun.spawn(cmd, { stdout: "pipe", stderr: "pipe" });
  return (await new Response(p.stdout).text()) + (await new Response(p.stderr).text());
};

/** The page without Playwright, which tells every page it drives that it is in front. */
async function plain() {
  const pages = (await (await fetch(`http://127.0.0.1:${DEBUG}/json`)).json()) as { type: string; url: string; webSocketDebuggerUrl: string }[];
  const ws = new WebSocket(pages.find((t) => t.type === "page" && t.url.startsWith(HUB))!.webSocketDebuggerUrl);
  await new Promise((open, fail) => ((ws.onopen = open), (ws.onerror = fail)));
  const waiting = new Map<number, (answer: { result?: Record<string, never>; error?: { message: string } }) => void>();
  ws.onmessage = (m) => {
    const answer = JSON.parse(String(m.data));
    waiting.get(answer.id)?.(answer);
    waiting.delete(answer.id);
  };
  let id = 0;
  const send = (method: string, params: object) =>
    new Promise<Record<string, never>>((done, fail) => {
      waiting.set(++id, ({ result, error }) => (error ? fail(new Error(error.message)) : done(result ?? {})));
      ws.send(JSON.stringify({ id, method, params }));
    });
  return {
    evaluate: async <T>(run: () => T): Promise<Awaited<T>> => {
      const got = (await send("Runtime.evaluate", { expression: `(${run})()`, awaitPromise: true, returnByValue: true })) as unknown as { result: { value: Awaited<T> }; exceptionDetails?: { text: string } };
      if (got.exceptionDetails) throw new Error(got.exceptionDetails.text);
      return got.result.value;
    },
    shot: async (name: string) => void (await Bun.write(join(SHOTS, `${name}.png`), Buffer.from((await send("Page.captureScreenshot", {}) as unknown as { data: string }).data, "base64"))),
  };
}

/** What a click on the window's own close button does. */
async function closeWindow(): Promise<void> {
  if (process.platform === "win32") await out(["taskkill", "/IM", "Diablo.exe"]);
  else if (process.platform === "darwin") console.log(await out(["osascript", "-e", 'tell application "System Events" to tell process "Diablo" to click (first button of window 1 whose subrole is "AXCloseButton")']));
  else console.log(await out(["uv", "run", "-q", "--no-project", "--with", "python-xlib", join(import.meta.dir, "x11-close.py")]));
}

/** The hub is written for Linux. On Windows its file locks do nothing, a folder it flushes to disk is a file beside it, it goes without uvloop and brings the time zones along. */
let needs = join(REPO, "requirements.txt");
const env = { ...process.env };
if (process.platform === "win32") {
  const lines = readFileSync(needs, "utf8").split(/\r?\n/);
  needs = join(data, "requirements.txt");
  writeFileSync(needs, [...lines.filter((l) => l !== "uvloop"), "tzdata"].join("\n"));
  writeFileSync(join(data, "fcntl.py"), "LOCK_SH, LOCK_EX, LOCK_NB, LOCK_UN = 1, 2, 4, 8\ndef flock(*_): pass\ndef lockf(*_): pass\n");
  writeFileSync(join(data, "sitecustomize.py"), `import os
from pathlib import Path

opened = os.open

def open_folders_too(path, flags, *rest, **more):
    if isinstance(path, (str, os.PathLike)) and os.path.isdir(path):
        path, flags = Path(__file__).with_name("folder"), os.O_RDWR | os.O_CREAT
    return opened(path, flags, *rest, **more)

os.open = open_folders_too
`);
  Object.assign(env, { PYTHONPATH: data, PYTHONUTF8: "1" });
}
const startHub = () => Bun.spawn(["uv", "run", "-q", "--python", "3.12", "--no-project", "--with-requirements", needs, "web/dev/fakehub.py", "--host", "0.0.0.0", "--port", String(PORT), "--pace", "0.3", "--data", join(data, "hub")], { cwd: REPO, env, stdout: "ignore", stderr: Bun.file(join(SHOTS, "hub.log")) });
let hub = startHub();
/** uv runs the hub as a child of its own on Windows, which has to go along. */
async function stopHub(): Promise<void> {
  if (process.platform === "win32") await out(["taskkill", "/F", "/T", "/PID", String(hub.pid)]);
  else hub.kill();
  await hub.exited;
}
/** Linux without a desktop has nothing that shows notifications, so a stand-in does, and clicks them. */
const shown: string[] = [];
const desk = process.platform === "linux" ? Bun.spawn(["uv", "run", "-q", "--no-project", "--with", "dbus-fast", join(import.meta.dir, "notify-server.py")], { stdout: "pipe", stderr: "inherit" }) : null;
if (desk) void (async () => { for await (const part of desk.stdout as unknown as AsyncIterable<Uint8Array>) shown.push(new TextDecoder().decode(part)); })();
if (desk) await until("the stand-in for the desktop", () => shown.length > 0, 60_000);
start();
try {
  await until("the fake hub", () => fetch(`${HUB}/v1/health`).then((r) => r.ok), 90_000);

  let p = await page((u) => u.startsWith("diablo-app:"));
  await p.waitForSelector("#address");
  check("the first start asks for the hub", (await p.textContent("h1"))?.length);
  check("the page that asks has no calls of the hub's page", await p.evaluate(() => !("diabloDesktop" in window) && !("require" in window)));
  await p.fill("#address", "two words");
  await p.click("#go");
  check("what is no address is refused", await p.waitForSelector(".status.bad"));
  await shot(p, "1-find");
  await narrow(p, "1-find-narrow");

  const { code } = await hubCall("/v1/pair/code");
  await p.fill("#address", `${HUB}/app/pair.html?code=${code}`);
  await p.click("#go");
  await Bun.sleep(1500);
  p = await page((u) => u.startsWith(HUB));
  await p.waitForSelector(".codeinput");
  check("a pairing link fills the code in", (await p.inputValue(".codeinput")) === code);
  await shot(p, "2-pair");
  await p.click(".pairform .button.primary");
  await p.waitForSelector(".sidebar", { timeout: 20_000 });
  await p.waitForSelector(".linkdot.live", { state: "attached" });
  check("paired and live", true);
  await Bun.sleep(800);
  await shot(p, "3-home");

  check("plain http counts as safe for the paired hub", await p.evaluate(() => window.isSecureContext));
  check("notifications are allowed", (await p.evaluate(() => Notification.permission)) === "granted");
  check("the microphone is there", await p.evaluate(() => !!navigator.mediaDevices?.getUserMedia));
  if (process.platform !== "darwin") check("the microphone records", (await p.evaluate(() => navigator.mediaDevices.getUserMedia({ audio: true }).then((s) => (s.getTracks().forEach((t) => t.stop()), "ok"), String))) === "ok");
  check("the camera is refused", (await p.evaluate(() => navigator.mediaDevices.getUserMedia({ video: true }).then(() => "given", (e) => e.name))) !== "given");
  check("where he is is refused", (await p.evaluate(() => new Promise((d) => navigator.geolocation.getCurrentPosition(() => d("given"), (e) => d(e.code))))) === 1);

  type Bridge = { read(): Promise<Record<string, unknown>>; change(c: unknown): Promise<Record<string, unknown>> };
  const bridge = <T>(run: (d: Bridge) => Promise<T>) => p.evaluate(`(${run})(window.diabloDesktop)`) as Promise<T>;
  check("the page has six calls", (await p.evaluate(() => Object.keys((window as never as { diabloDesktop: object }).diabloDesktop).sort().join())) === "change,leave,read,show,update,watch");
  check("and nothing of Node", await p.evaluate(() => !("require" in window) && !("process" in window) && !("ipcRenderer" in window)));
  check("a shortcut that would take a plain letter is refused", (await bridge((d) => d.change({ shortcut: "D" }))).shortcut === "Control+Shift+D");
  check("nor one that belongs to every program", (await bridge((d) => d.change({ shortcut: "Control+V" }))).shortcut === "Control+Shift+D");
  check("another shortcut is taken", (await bridge((d) => d.change({ shortcut: "Control+Alt+F9" }))).shortcut === "Control+Alt+F9");

  await p.evaluate(() => (location.hash = "#/settings/app"));
  await p.waitForSelector("text=This computer");
  await Bun.sleep(400);
  await shot(p, "4-settings");
  await narrow(p, "4-settings-narrow");

  const login = await bridge((d) => d.change({ login: true }));
  if (process.platform === "win32") check("start at login is in the registry", /diablo/i.test(await out(["reg", "query", "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run"])));
  check("start at login turns on", login.login === true);
  check("and off", (await bridge((d) => d.change({ login: false }))).login === false);

  const was = p.url();
  await p.evaluate(() => {
    const a = document.createElement("a");
    a.href = "ms-diablo-nothing:hello";
    document.body.append(a);
    a.click();
  });
  await Bun.sleep(500);
  check("a link elsewhere does not take the window along", p.url() === was);

  await p.evaluate(() => {
    localStorage.setItem("diablo.notifications", "on");
    location.hash = "#/usage";
    location.reload();
  });
  await p.waitForSelector(".linkdot.live", { state: "attached" });
  await p.evaluate(() => {
    const Real = window.Notification;
    const seen: { title: string; shown: string }[] = [];
    Object.assign(window, { seen, last: null });
    window.Notification = class extends Real {
      constructor(title: string, options?: NotificationOptions) {
        super(title, options);
        const row = { title, shown: "waiting" };
        seen.push(row);
        this.addEventListener("show", () => (row.shown = "shown"));
        this.addEventListener("error", () => (row.shown = "failed"));
        Object.assign(window, { last: this });
      }
    };
  });
  await browser!.close();
  browser = null;
  const q = await plain();
  await closeWindow();
  await until("the window to hide", () => q.evaluate(() => document.visibilityState === "hidden"));
  check("closing the window keeps the page running", await q.evaluate(() => !!document.querySelector(".linkdot.live")));
  await hubCall("/v1/chat", { text: "hello", source: "web", section: "diablo", client_id: crypto.randomUUID() });
  type Told = { seen: { title: string; shown: string }[] };
  const told = await until("a notification", () => q.evaluate(() => (window as never as Told).seen[0]), 60_000);
  await Bun.sleep(2500);
  check(`a reply is a notification: ${told.title}`, /replied/.test(told.title));
  if (desk) check("the system took it", await until("it to be shown", () => shown.join("").includes(told.title)));
  else {
    const state = await q.evaluate(() => (window as never as Told).seen[0].shown);
    check(`the system took it: ${state}`, state === "shown");
    await q.evaluate(() => (window as never as { last: Notification }).last.dispatchEvent(new Event("click")));
  }
  await until("the window to come back", () => q.evaluate(() => document.visibilityState === "visible"));
  check("a click on it opens the right place", /#\/s\//.test(await until("the place", () => q.evaluate(() => /#\/s\//.test(location.hash) && location.hash))));
  await Bun.sleep(700);
  await q.shot("5-notified");

  await closeWindow();
  await until("the window to hide again", () => q.evaluate(() => document.visibilityState === "hidden"));
  const second = start();
  await until("the window to come back", () => q.evaluate(() => document.visibilityState === "visible"));
  check("starting it again brings the window up", (await second.exited) === 0);

  await stopHub();
  await q.evaluate(() => void setTimeout(() => location.reload(), 100));
  const at = (url: string) => fetch(`http://127.0.0.1:${DEBUG}/json`).then(async (r) => ((await r.json()) as { url: string }[]).some((t) => t.url.startsWith(url)));
  check("a hub that is away is said to be", await until("the page that says so", () => at("diablo-app:"), 40_000));
  hub = startHub();
  check("and the page comes back with it", await until("the hub's page", () => at(HUB), 60_000));
} catch (e) {
  check(String(e), false);
  for (const p of (browser as Browser | null)?.contexts().flatMap((c) => c.pages()) ?? []) await shot(p, "failed");
} finally {
  await (browser as Browser | null)?.close().catch(() => undefined);
  if (process.platform === "win32") await out(["taskkill", "/F", "/T", "/IM", "Diablo.exe"]);
  else await out(["pkill", "-f", data]);
  desk?.kill();
  await stopHub();
  try {
    rmSync(data, { recursive: true, force: true, maxRetries: 5, retryDelay: 500 });
  } catch (e) {
    console.log(String(e));
  }
}
console.log(`\n${steps.filter((s) => s.startsWith("ok")).length} of ${steps.length} hold`);
process.exit(process.exitCode ?? 0);
