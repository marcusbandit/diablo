import { describe, expect, test } from "bun:test";
import { askHub, firstHub, loopback, readAddress, serves } from "../src/address.ts";

const answers = (by: Record<string, unknown>) => (async (url: string) => {
  const body = by[new URL(url).origin];
  if (body === undefined) throw new TypeError("no answer");
  return new Response(JSON.stringify(body), { status: 200 });
}) as unknown as typeof fetch;

describe("what he types", () => {
  test("a bare name is tried with https, then the hub's port, then plain", () => {
    expect(readAddress(" hubbox ")).toEqual({ tries: ["https://hubbox", "http://hubbox:8755", "http://hubbox"], path: "/app/" });
  });
  test("a name with a port is a hub without https first", () => {
    expect(readAddress("198.51.100.7:8755")).toEqual({ tries: ["http://198.51.100.7:8755", "https://198.51.100.7:8755"], path: "/app/" });
  });
  test("a full address means itself, whatever page it names", () => {
    expect(readAddress("https://hub.example.com/app/#/tasks")).toEqual({ tries: ["https://hub.example.com"], path: "/app/" });
  });
  test("a pairing link carries its code along", () => {
    expect(readAddress("http://hubbox:8755/app/pair.html?code=abcd-efgh")).toEqual({ tries: ["http://hubbox:8755"], path: "/app/?code=ABCD-EFGH" });
    expect(readAddress("diablo://pair?host=http%3A%2F%2Fhubbox%3A8755&code=ABCDEFGH")).toEqual({ tries: ["http://hubbox:8755"], path: "/app/?code=ABCD-EFGH" });
  });
  test("anything else is refused", () => {
    for (const bad of ["", "two words", "file:///etc/hosts", "javascript:alert(1)", "http://name:pass@hubbox", "diablo://pair?code=ABCDEFGH", "ftp://hubbox"]) expect(readAddress(bad)).toBeNull();
  });
});

describe("whether a hub answers", () => {
  test("only something that says it is one", async () => {
    const get = answers({ "http://a": { ok: true, role: "hub" }, "http://b": { ok: true }, "http://c": "hello", "http://d": { ok: true, role: "standby" } });
    expect(await askHub("http://a", get)).toEqual({ ok: true, standby: false });
    expect(await askHub("http://b", get)).toEqual({ ok: false, standby: false });
    expect(await askHub("http://c", get)).toEqual({ ok: false, standby: false });
    expect(await askHub("http://d", get)).toEqual({ ok: true, standby: true });
    expect(await askHub("http://gone", get)).toEqual({ ok: false, standby: false });
  });
  test("a hub without the web app has nothing to show", async () => {
    const health = JSON.stringify({ ok: true, role: "hub" });
    const hub = (page: number) => ((url: string) => Promise.resolve(url.endsWith("/v1/health") ? new Response(health) : new Response(null, { status: page }))) as unknown as typeof fetch;
    expect(await serves("http://a", hub(200))).toBe(true);
    expect(await serves("http://a", hub(404))).toBe(false);
    expect(await serves("http://a", answers({}))).toBe(false);
  });
  test("the best of those that answer", async () => {
    const get = answers({ "http://hubbox:8755": { ok: true, role: "hub" }, "http://hubbox": { ok: true, role: "hub" } });
    expect(await firstHub(readAddress("hubbox")!.tries, get)).toBe("http://hubbox:8755");
    expect(await firstHub(["http://gone"], get)).toBeNull();
  });
});

test("this computer itself is safe on plain http", () => {
  for (const at of ["http://127.0.0.1:8755", "http://localhost", "http://[::1]:8755"]) expect(loopback(at)).toBe(true);
  for (const at of ["http://198.51.100.7:8755", "http://127.example.com"]) expect(loopback(at)).toBe(false);
});
