import type { ConnectionTool, Gate } from "@diablo/hub";
import { describe, expect, test } from "bun:test";
import { parseRoute, routeHash } from "../src/lib/route";
import { joined, named, parted, shared } from "../src/views/connections/lists";

describe("connections", () => {
  test("a command line is split as a shell does", () => {
    expect(parted("notes-server --folder notes")).toEqual(["notes-server", "--folder", "notes"]);
    expect(parted(`  run  'my notes' "a \\"b\\"" x\\ y '' `)).toEqual(["run", "my notes", 'a "b"', "x y", ""]);
    expect(parted("run 'open")).toBeNull();
    expect(parted("   ")).toEqual([]);
  });

  test("a command reads back as the line that makes it", () => {
    for (const parts of [["run", "my notes", ""], ["a'b", 'c"d', "e\\f"], ["plain"]]) expect(parted(joined(parts))).toEqual(parts);
  });

  test("the gate of all tools is only named when they agree", () => {
    const tools = (...gates: Gate[]): ConnectionTool[] => gates.map((gate, i) => ({ tool: `t${i}`, title: "", description: "", gate, changed: false, print: `p${i}` }));
    expect(shared(tools("ask", "ask"))).toBe("ask");
    expect(shared(tools("ask", "allow"))).toBe("");
    expect(shared([])).toBe("");
  });

  test("a name goes in as it is", () => expect(named("Use {name}", "$& notes")).toBe("Use $& notes"));

  test("the page has its own address", () => {
    expect(parseRoute("#/connections")).toEqual({ view: "part", id: "connections" });
    expect(routeHash({ view: "part", id: "connections" })).toBe("#/connections");
  });
});
