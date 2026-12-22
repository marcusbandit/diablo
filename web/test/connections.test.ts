import type { Connection, ConnectionTool, Gate } from "@diablo/hub";
import { describe, expect, test } from "bun:test";
import { typedFirst } from "../src/lib/asks";
import { parseRoute, routeHash } from "../src/lib/route";
import { landed, named, parted, shared, signedInSince } from "../src/views/connections/lists";

describe("connections", () => {
  test("a command line is split as a shell does", () => {
    expect(parted("notes-server --folder notes")).toEqual(["notes-server", "--folder", "notes"]);
    expect(parted(`  run  'my notes' "a \\"b\\"" x\\ y '' `)).toEqual(["run", "my notes", 'a "b"', "x y", ""]);
    expect(parted("run 'open")).toBeNull();
    expect(parted("   ")).toEqual([]);
  });

  test("the gate of all tools is only named when they agree", () => {
    const tools = (...gates: Gate[]): ConnectionTool[] => gates.map((gate, i) => ({ tool: `t${i}`, title: "", description: "", gate, changed: false, print: `p${i}` }));
    expect(shared(tools("ask", "ask"))).toBe("ask");
    expect(shared(tools("ask", "allow"))).toBe("");
    expect(shared([])).toBe("");
  });

  test("a name goes in as it is", () => expect(named("Use {name}", "$& notes")).toBe("Use $& notes"));

  test("a sign in is done when its connection is there", () => {
    const one = (id: string, over: Partial<Connection> = {}): Connection => ({ id, name: id, kind: "http", url: "u", auth: "oauth", header: "", enabled: true, state: "on", question: "", problem: "", signed_out: false, checked: 1, has_key: true, tools: [], ...over });
    expect(signedInSince([], [one("a", { auth: "none" })])).toBeUndefined();
    expect(signedInSince([one("a")], [one("a"), one("b")])?.id).toBe("b");
    expect(signedInSince([one("a", { signed_out: true, state: "problem" })], [one("a", { signed_out: true, state: "problem" })], "a")).toBeUndefined();
    expect(signedInSince([one("a", { signed_out: true, state: "problem" })], [one("a"), one("b")], "a")?.id).toBe("a");
    expect(signedInSince([one("a")], [one("a"), one("b")], "a")).toBeUndefined();
  });

  test("the page has its own address", () => {
    expect(parseRoute("#/connections")).toEqual({ view: "part", id: "connections" });
    expect(routeHash({ view: "part", id: "connections" })).toBe("#/connections");
  });

  test("the card a typed yes may answer is shown before one that takes a tap", () => {
    const ask = (id: string, allow_text: boolean) => ({ kind: "question", id, allow_text });
    expect(typedFirst([ask("proposal", false), ask("call", true)]).map((q) => q.id)).toEqual(["call", "proposal"]);
  });

  test("the address a sign in ends on", () => {
    expect(landed(" http://127.0.0.1:8755/v1/connections/signed-in?code=a&state=b ")).toBe(true);
    for (const other of ["", "https://example.com/?code=1", "http://127.0.0.1:8755/v1/connections/signed-in", "see http://127.0.0.1:8755/v1/connections/signed-in?code=a"]) expect(landed(other)).toBe(false);
  });
});
