import { expect, test } from "bun:test";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { findHubs, namesIn } from "../src/find.ts";
import { readShortcut, SHORTCUT } from "../src/shortcut.ts";
import { readKept, Store } from "../src/store.ts";
import { shortcutFrom } from "../../web/src/lib/desktop.ts";
import { newer, newestAfter } from "../src/versions.ts";

test("a shortcut needs a key and something held besides shift", () => {
  expect(readShortcut("Shift+Control+D")).toBe("Control+Shift+D");
  expect(readShortcut("Super+F9")).toBe("Super+F9");
  for (const bad of ["D", "Shift+D", "Control+V", "Command+Q", "Command+Space", "Alt+Tab", "Alt+F4", "Shift+F5", "Control+", "Control", "Control+Control+D", "Hyper+D", "Control+Nope", 7, null, ""]) expect(readShortcut(bad)).toBeNull();
});

test("the keys the page reads off the keyboard are ones the app takes", () => {
  const keys = ["KeyD", "Digit7", "F9", "ArrowUp", "Space", "Enter", "Tab", "Minus", "Comma", "Slash", "Backquote", "PageDown", "Home", "Delete", "Insert"];
  for (const mac of [true, false])
    for (const code of keys) {
      const pressed = shortcutFrom({ code, key: code, metaKey: true, ctrlKey: true, altKey: true, shiftKey: true }, mac);
      if (pressed) expect(readShortcut(pressed)).toBe(pressed);
    }
  expect(shortcutFrom({ code: "KeyD", key: "D", metaKey: false, ctrlKey: true, altKey: false, shiftKey: true }, false)).toBe(SHORTCUT);
});

test("a broken or foreign settings file starts over", () => {
  const fresh = { hub: null, shortcut: SHORTCUT, bounds: null };
  for (const text of ["", "null", "{", "[]", '{"hub":"file:///x","shortcut":"D","bounds":{"width":"wide"}}', '{"hub":"http://hubbox:8755/app/"}']) expect(readKept(text)).toEqual(fresh);
  expect(readKept('{"hub":"http://hubbox:8755","shortcut":"","bounds":{"width":900,"height":700,"x":1}}')).toEqual({ hub: "http://hubbox:8755", shortcut: "", bounds: { width: 900, height: 700 } });
});

test("what is saved is there next time", () => {
  const file = join(mkdtempSync(join(tmpdir(), "diablo-desktop-")), "deep", "diablo.json");
  new Store(file).save({ hub: "https://hub.example.com" });
  expect(new Store(file).kept.hub).toBe("https://hub.example.com");
});

const STATUS = JSON.stringify({
  Self: { DNSName: "laptop.tailnet.example." },
  Peer: { a: { DNSName: "hubbox.tailnet.example.", Online: true }, b: { DNSName: "spare.tailnet.example.", Online: true }, c: { DNSName: "phone.tailnet.example.", Online: false }, d: { DNSName: "bad name/", Online: true } },
});

test("the machines that are on", () => {
  expect(namesIn(STATUS)).toEqual(["laptop.tailnet.example", "hubbox.tailnet.example", "spare.tailnet.example"]);
  for (const bad of ["", "null", "{}", "Tailscale is stopped."]) expect(namesIn(bad)).toEqual([]);
});

test("finds the hub, and its standby only when it is alone", async () => {
  const hubs: Record<string, string> = { "http://hubbox.tailnet.example:8755": "hub", "http://spare.tailnet.example:8755": "standby" };
  const get = (async (url: string) => {
    const role = hubs[new URL(url).origin];
    if (!role) throw new TypeError("no answer");
    return new Response(JSON.stringify({ ok: true, role }));
  }) as unknown as typeof fetch;
  const status = async () => STATUS;
  expect(await findHubs(get, "linux", status)).toEqual([{ name: "hubbox", url: "http://hubbox.tailnet.example:8755" }]);
  delete hubs["http://hubbox.tailnet.example:8755"];
  expect(await findHubs(get, "linux", status)).toEqual([{ name: "spare", url: "http://spare.tailnet.example:8755" }]);
  expect(await findHubs(get, "linux", async () => "")).toEqual([]);
});

test("newer is by number, and only for whole versions", () => {
  expect(newer("0.10.0", "0.9.9")).toBe(true);
  expect(newer("0.1.0", "0.1.0")).toBe(false);
  expect(newer("1.0.0-beta", "0.1.0")).toBe(false);
});

test("the newest version that is out with its files, never a bare tag or a draft", async () => {
  const seen: string[] = [];
  const get = (async (url: string) => {
    seen.push(url);
    const path = url.split("/repos/you/diablo/")[1]!;
    if (path.startsWith("git/")) return new Response(JSON.stringify(["0.1.0", "0.2.0", "0.10.0", "0.3.0", "0.11.0"].map((v) => ({ ref: `refs/tags/desktop-app-v${v}` }))));
    if (path.endsWith("v0.11.0")) return new Response("{}", { status: 404 });
    if (path.endsWith("v0.10.0")) return new Response(JSON.stringify({ draft: false, assets: [] }));
    return new Response(JSON.stringify({ draft: false, assets: [{}] }));
  }) as unknown as typeof fetch;
  expect(await newestAfter("0.2.0", "you/diablo", get)).toBe("0.3.0");
  expect(await newestAfter("0.11.0", "you/diablo", get)).toBeNull();
  expect(await newestAfter("0.1.0", "you/diablo", (async () => new Response("no", { status: 403 })) as unknown as typeof fetch)).toBeNull();
});
