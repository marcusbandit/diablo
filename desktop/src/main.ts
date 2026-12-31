import { app, BrowserWindow, globalShortcut, ipcMain, Menu, nativeImage, nativeTheme, net, protocol, screen, session, shell, systemPreferences, Tray, type IpcMainInvokeEvent, type MenuItemConstructorOptions, type WebContents } from "electron";
import { readFile } from "node:fs/promises";
import { extname, join } from "node:path";
import { APP_PATH, firstHub, loopback, readAddress, serves } from "./address.ts";
import { CALLS, CHANGED, type ConnectNow, type DesktopState } from "./calls.ts";
import { findHubs } from "./find.ts";
import { doorFor, isPage, mayUse } from "./guard.ts";
import { keepLoginEntry, startAtLogin, startedQuietly, startsAtLogin } from "./login.ts";
import { readShortcut } from "./shortcut.ts";
import { Store } from "./store.ts";
import { Updates } from "./updates.ts";
import { W } from "./words.ts";

const OPEN = "--open=";
const RETRY_MS = 5000;
const MAC = process.platform === "darwin";
const get = ((input: string, init?: RequestInit) => net.fetch(input, init)) as typeof fetch;
const OUT = join(app.getAppPath(), "out");
const asset = (name: string) => join(OUT, "assets", name);
const OWN = "diablo-app";
const connectUrl = `${OWN}://connect/index.html`;

/** The app's own page has an address of its own, so the browser part never needs to read files. */
protocol.registerSchemesAsPrivileged([{ scheme: OWN, privileges: { standard: true, secure: true } }]);

app.setAppUserModelId("com.marcusrosado.diablo.desktop");
const store = new Store(join(app.getPath("userData"), "diablo.json"));

/** The hub on plain http counts as safe here, or the browser part refuses it the microphone and notifications. */
const trusted = store.kept.hub?.startsWith("http:") ? store.kept.hub : null;
if (trusted) app.commandLine.appendSwitch("unsafely-treat-insecure-origin-as-secure", trusted);
/** A minute between timers in a hidden window would hold every notification back that long. */
app.commandLine.appendSwitch("disable-features", "IntensiveWakeUpThrottling");
app.userAgentFallback = app.userAgentFallback.replace(/ (?:diablo-desktop|Diablo|Electron)\/\S+/g, "") + ` DiabloApp/${app.getVersion()}`;

let win: BrowserWindow | null = null;
let tray: Tray | null = null;
let quitting = false;
let taken = false;
let away: NodeJS.Timeout | null = null;

const state = (): DesktopState => ({
  version: app.getVersion(),
  platform: process.platform,
  hub: store.kept.hub ?? "",
  login: startsAtLogin(),
  shortcut: store.kept.shortcut,
  taken,
  update: updates.found,
  checking: updates.checking,
});

const updates = new Updates(() => {
  drawTray();
  if (win && !win.isDestroyed()) win.webContents.send(CHANGED, state());
});

function show(): void {
  if (!win) return void makeWindow(true);
  if (win.isMinimized()) win.restore();
  win.show();
  win.focus();
}

function toggle(): void {
  if (win?.isVisible() && win.isFocused()) win.hide();
  else show();
}

function holdShortcut(): void {
  globalShortcut.unregisterAll();
  taken = false;
  if (!store.kept.shortcut) return;
  try {
    taken = !globalShortcut.register(store.kept.shortcut, toggle);
  } catch {
    taken = true;
  }
}

function drawTray(): void {
  if (!tray) return;
  const found = updates.found;
  tray.setContextMenu(
    Menu.buildFromTemplate([
      { label: W.open, click: show },
      { type: "separator" },
      { label: W.login, type: "checkbox", checked: startsAtLogin(), click: (item) => (startAtLogin(item.checked), drawTray()) },
      found ? { label: found.ready ? W.restart : W.download(found.version), click: takeUpdate } : { label: W.check, enabled: !updates.checking, click: () => void updates.check() },
      { type: "separator" },
      { label: W.quit, click: () => app.quit() },
    ]),
  );
}

const takeUpdate = () => updates.take(() => (quitting = true));

function drawMenu(): void {
  const edit: MenuItemConstructorOptions[] = [{ role: "undo" }, { role: "redo" }, { type: "separator" }, { role: "cut" }, { role: "copy" }, { role: "paste" }, { role: "selectAll" }];
  const view: MenuItemConstructorOptions[] = [{ role: "reload" }, { type: "separator" }, { role: "resetZoom" }, { role: "zoomIn" }, { role: "zoomOut" }, { type: "separator" }, { role: "togglefullscreen" }];
  Menu.setApplicationMenu(
    Menu.buildFromTemplate([
      ...(MAC ? [{ role: "appMenu" } as MenuItemConstructorOptions] : [{ label: W.name, submenu: [{ role: "quit", label: W.quit }] } as MenuItemConstructorOptions]),
      { label: W.edit, submenu: edit },
      { label: W.view, submenu: view },
      { role: "windowMenu", label: W.window },
    ]),
  );
}

function openConnect(): void {
  void win?.loadURL(connectUrl).catch(() => undefined);
}

function openHub(path = APP_PATH): void {
  const { hub } = store.kept;
  if (!hub) return openConnect();
  void win?.loadURL(hub + path).catch(() => undefined);
}

function hubIsAway(): void {
  openConnect();
  waitForHub();
}

/** The first page of a window. A hub on a machine that is off takes minutes to fail, so it is asked first. */
async function begin(path: string): Promise<void> {
  const { hub } = store.kept;
  if (!hub || (await serves(hub, get))) openHub(path);
  else hubIsAway();
}

function waitForHub(): void {
  if (away || !store.kept.hub) return;
  away = setInterval(async () => {
    const { hub } = store.kept;
    if (!hub || !win) return stopWaiting();
    if ((await serves(hub, get)) && away) {
      stopWaiting();
      openHub();
    }
  }, RETRY_MS);
}

function stopWaiting(): void {
  if (away) clearInterval(away);
  away = null;
}

/** Takes along everything the browser part kept of a hub: the pairing, what the page stored and its files. */
async function forget(hub: string): Promise<void> {
  await session.defaultSession.clearStorageData({ origin: hub });
  await session.defaultSession.clearCache();
}

/** Goes to a hub for good. One on plain http is trusted from the start of the app, so then it starts again. */
async function goTo(hub: string, path: string): Promise<void> {
  stopWaiting();
  const was = store.kept.hub;
  if (was && was !== hub) await forget(was);
  store.save({ hub });
  if (hub.startsWith("http:") && !loopback(hub) && hub !== trusted) {
    const args = process.argv.slice(1).filter((a) => !a.startsWith(OPEN) && a !== "--hidden");
    app.relaunch({ ...(process.env.APPIMAGE ? { execPath: process.env.APPIMAGE } : {}), args: [...args, OPEN + path] });
    quitting = true;
    updates.leaveForLater();
    app.quit();
  } else openHub(path);
}

function sized(): Partial<Electron.Rectangle> {
  const b = store.kept.bounds;
  if (!b) return { width: 1180, height: 780 };
  const size = { width: Math.max(380, b.width), height: Math.max(480, b.height) };
  if (b.x == null || b.y == null) return size;
  const at = { x: b.x, y: b.y, ...size };
  const area = screen.getDisplayMatching(at).workArea;
  const seen = at.x < area.x + area.width - 80 && at.x + at.width > area.x + 80 && at.y >= area.y - 10 && at.y < area.y + area.height - 80;
  return seen ? at : size;
}

const ground = () => (nativeTheme.shouldUseDarkColors ? "#131416" : "#fafafa");

const SAFE = { contextIsolation: true, sandbox: true, nodeIntegration: false, webviewTag: false } as const;

function makeWindow(visible: boolean): void {
  win = new BrowserWindow({
    ...sized(),
    minWidth: 380,
    minHeight: 480,
    show: false,
    title: W.name,
    backgroundColor: ground(),
    autoHideMenuBar: true,
    ...(process.platform === "linux" ? { icon: asset("icon.png") } : {}),
    webPreferences: { ...SAFE, preload: join(OUT, "preload.cjs") },
  });
  if (store.kept.bounds?.maximized && visible) win.maximize();
  if (visible) {
    const made = win;
    const reveal = () => made === win && !made.isVisible() && show();
    const late = setTimeout(reveal, 1200);
    made.once("ready-to-show", () => {
      clearTimeout(late);
      reveal();
    });
  }

  const keep = () => win && !win.isMinimized() && store.save({ bounds: { ...win.getNormalBounds(), maximized: win.isMaximized() } });
  win.on("close", (e) => {
    keep();
    if (quitting) return;
    e.preventDefault();
    if (win?.isFullScreen()) {
      win.once("leave-full-screen", () => win?.hide());
      win.setFullScreen(false);
    } else win?.hide();
  });
  win.on("closed", () => (win = null));

  win.on("page-title-updated", (_e, title) => {
    const missed = Number(/^\((\d+)\)/.exec(title)?.[1] ?? 0);
    app.setBadgeCount(missed);
    if (process.platform === "win32") win?.setOverlayIcon(missed ? nativeImage.createFromPath(asset("dot.png")) : null, missed ? String(missed) : "");
  });
  win.webContents.on("did-fail-load", (_e, code, _text, url, top) => {
    if (!top || code === -3 || !store.kept.hub || !url.startsWith(store.kept.hub)) return;
    hubIsAway();
  });
  win.webContents.on("did-navigate", (_e, url, status) => {
    if (status >= 400 && store.kept.hub && url.startsWith(`${store.kept.hub}/`)) hubIsAway();
  });
  win.webContents.on("render-process-gone", (_e, gone) => {
    if (gone.reason !== "clean-exit") setTimeout(() => openHub(), 1000);
  });

  const asked = process.argv.find((a) => a.startsWith(OPEN))?.slice(OPEN.length);
  void begin(asked?.startsWith(APP_PATH) ? asked : APP_PATH);
}

const noScripts = (contents: WebContents) => (contents as WebContents & { getLastWebPreferences?(): { javascript?: boolean } | null }).getLastWebPreferences?.()?.javascript === false;

/** Keeps every page inside the hub's own address, and sends the rest to the browser. */
function guard(contents: WebContents): void {
  const leave = (e: Electron.Event, url: string) => {
    if (url.split(/[?#]/)[0] === connectUrl && contents === win?.webContents && !contents.getURL().startsWith("http")) return;
    const door = doorFor(url, store.kept.hub);
    if (door === "inside" || (door === "still" && noScripts(contents))) return;
    e.preventDefault();
    if (door === "browser") void shell.openExternal(url);
  };
  contents.on("will-navigate", (e) => leave(e, e.url));
  contents.on("will-redirect", (e) => e.isMainFrame && leave(e, e.url));
  contents.on("will-attach-webview", (e) => e.preventDefault());
  contents.on("will-prevent-unload", (e) => e.preventDefault());
  contents.setWindowOpenHandler(({ url }) => {
    const door = doorFor(url, store.kept.hub);
    if (door === "browser") void shell.openExternal(url);
    if (door !== "inside" && door !== "still") return { action: "deny" };
    return { action: "allow", overrideBrowserWindowOptions: { width: 980, height: 760, backgroundColor: ground(), autoHideMenuBar: true, title: W.name, webPreferences: { ...SAFE, preload: undefined, javascript: door === "inside" } } };
  });
}

function guardSession(): void {
  const s = session.defaultSession;
  s.setPermissionRequestHandler((contents, permission, answer, details) => {
    const media = "mediaTypes" in details ? (details.mediaTypes ?? []) : [];
    const may = details.isMainFrame && contents === win?.webContents && mayUse(permission, details.requestingUrl, store.kept.hub, media);
    if (may && MAC && permission === "media") void systemPreferences.askForMediaAccess("microphone").then(answer, () => answer(false));
    else answer(may);
  });
  s.setPermissionCheckHandler((_contents, permission, from, details) => mayUse(permission, from, store.kept.hub, details.mediaType ? [details.mediaType] : ["audio"]) && details.isMainFrame);
  s.setDevicePermissionHandler(() => false);
}

const TYPES: Record<string, string> = { ".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".svg": "image/svg+xml", ".woff2": "font/woff2" };

function serveOwnPage(): void {
  protocol.handle(OWN, async (request) => {
    const { host, pathname } = new URL(request.url);
    const name = pathname.slice(1);
    const type = TYPES[extname(name)];
    if (host !== "connect" || !type || !/^[\w-]+(?:\.[\w-]+)+$/.test(name)) return new Response(null, { status: 404 });
    return readFile(join(OUT, "connect", name)).then(
      (body) => new Response(new Uint8Array(body), { headers: { "Content-Type": type } }),
      () => new Response(null, { status: 404 }),
    );
  });
}

function answer<T>(name: string, page: "hub" | "connect", work: (value: unknown) => T | Promise<T>): void {
  ipcMain.handle(name, (e: IpcMainInvokeEvent, value: unknown) => {
    const frame = e.senderFrame && { url: e.senderFrame.url, top: e.senderFrame === e.sender.mainFrame };
    if (!isPage(frame, e.sender === win?.webContents, page, { hub: store.kept.hub, connect: connectUrl })) throw new Error("refused");
    return work(value);
  });
}

function answerPages(): void {
  answer(CALLS.read, "hub", state);
  answer(CALLS.show, "hub", show);
  answer(CALLS.change, "hub", (value) => {
    const { login, shortcut } = (value ?? {}) as { login?: unknown; shortcut?: unknown };
    if (typeof login === "boolean") startAtLogin(login);
    const keys = shortcut === "" ? "" : readShortcut(shortcut);
    if (keys !== null) {
      store.save({ shortcut: keys });
      holdShortcut();
    }
    drawTray();
    return state();
  });
  answer(CALLS.update, "hub", async () => {
    if (updates.found) takeUpdate();
    else await updates.check();
    return state();
  });
  answer(CALLS.leave, "hub", async () => {
    const { hub } = store.kept;
    store.save({ hub: null });
    openConnect();
    if (hub) await forget(hub);
  });
  answer(CALLS.now, "connect", (): ConnectNow => {
    waitForHub();
    return { hub: store.kept.hub, words: Object.fromEntries(Object.entries(W).filter((w): w is [string, string] => typeof w[1] === "string")) };
  });
  answer(CALLS.find, "connect", () => {
    stopWaiting();
    return findHubs(get);
  });
  answer(CALLS.open, "connect", async (value) => {
    const asked = typeof value === "string" ? readAddress(value) : null;
    if (!asked) return { error: "unread" as const };
    const hub = await firstHub(asked.tries, get);
    if (!hub) return { error: "silent" as const };
    await goTo(hub, asked.path);
    return { error: null };
  });
}

if (!app.requestSingleInstanceLock()) app.quit();
else {
  app.on("second-instance", show);
  app.on("activate", show);
  app.on("before-quit", () => (quitting = true));
  app.on("window-all-closed", () => undefined);
  app.on("will-quit", () => globalShortcut.unregisterAll());
  app.on("web-contents-created", (_e, contents) => guard(contents));
  app.on("select-client-certificate", (e, _contents, _url, _list, pick) => {
    e.preventDefault();
    pick();
  });
  void app.whenReady().then(() => {
    guardSession();
    serveOwnPage();
    answerPages();
    drawMenu();
    const icon = nativeImage.createFromPath(asset(MAC ? "trayTemplate.png" : "tray.png"));
    tray = new Tray(icon);
    tray.setToolTip(W.name);
    if (!MAC) tray.on("click", show);
    drawTray();
    holdShortcut();
    keepLoginEntry();
    makeWindow(!startedQuietly());
    updates.start();
  });
}
