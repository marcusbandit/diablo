import { describe, expect, test } from "bun:test";
import { doorFor, isPage, mayUse } from "../src/guard.ts";

const HUB = "http://hubbox:8755";
const CONNECT = "diablo-app://connect/index.html";

test("only the hub's own pages open in the app", () => {
  expect(doorFor(`${HUB}/app/#/tasks`, HUB)).toBe("inside");
  expect(doorFor(`blob:${HUB}/1-2-3`, HUB)).toBe("inside");
  for (const url of ["https://example.com/", "http://hubbox/app/", "https://hubbox:8755/app/", "http://hubbox.example.com:8755/app/", "mailto:you@example.com"]) expect(doorFor(url, HUB)).toBe("browser");
  for (const url of ["file:///etc/passwd", "javascript:alert(1)", "smb://box/share", "ms-settings:", "blob:https://example.com/1", "data:text/html,hi", "nonsense"]) expect(doorFor(url, HUB)).toBe("refuse");
  expect(doorFor(`${HUB}/app/`, null)).toBe("browser");
});

test("the hub's page gets notifications, copying and the microphone, and nothing else", () => {
  for (const p of ["notifications", "clipboard-sanitized-write", "fullscreen"]) expect(mayUse(p, `${HUB}/app/`, HUB)).toBe(true);
  expect(mayUse("media", `${HUB}/app/`, HUB, ["audio"])).toBe(true);
  expect(mayUse("media", `${HUB}/app/`, HUB, ["audio", "video"])).toBe(false);
  expect(mayUse("media", `${HUB}/app/`, HUB)).toBe(false);
  for (const p of ["geolocation", "clipboard-read", "openExternal", "hid", "usb", "display-capture", "midi"]) expect(mayUse(p, `${HUB}/app/`, HUB)).toBe(false);
  expect(mayUse("notifications", "https://example.com/", HUB)).toBe(false);
  expect(mayUse("notifications", null, HUB)).toBe(false);
  expect(mayUse("notifications", `${HUB}/app/`, null)).toBe(false);
});

describe("who may call", () => {
  const at = { hub: HUB, connect: CONNECT };
  test("the hub's page in the window itself", () => {
    expect(isPage({ url: `${HUB}/app/#/settings/app`, top: true }, true, "hub", at)).toBe(true);
  });
  test("no frame in it, no other window, no other address and no other page of the hub", () => {
    expect(isPage({ url: `${HUB}/app/`, top: false }, true, "hub", at)).toBe(false);
    expect(isPage({ url: `${HUB}/app/`, top: true }, false, "hub", at)).toBe(false);
    expect(isPage({ url: "https://example.com/app/", top: true }, true, "hub", at)).toBe(false);
    expect(isPage({ url: `${HUB}/v1/files/1.html`, top: true }, true, "hub", at)).toBe(false);
    expect(isPage(null, true, "hub", at)).toBe(false);
    expect(isPage({ url: `${HUB}/app/`, top: true }, true, "hub", { ...at, hub: null })).toBe(false);
  });
  test("the two pages never share calls", () => {
    expect(isPage({ url: `${HUB}/app/`, top: true }, true, "connect", at)).toBe(false);
    expect(isPage({ url: CONNECT, top: true }, true, "hub", at)).toBe(false);
    expect(isPage({ url: CONNECT, top: true }, true, "connect", at)).toBe(true);
    expect(isPage({ url: "diablo-app://connect/other.html", top: true }, true, "connect", at)).toBe(false);
  });
});
