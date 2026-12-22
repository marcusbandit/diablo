import { describe, expect, test } from "bun:test";
import { parseRoute, routeHash } from "../src/lib/route";
import { filled, learnedOf, shippedOf, titled } from "../src/views/skills/titles";

describe("skills", () => {
  test("a folder name reads as words", () => {
    expect(["make-tea", "explain-3d", "t3-pairing", "x"].map(titled)).toEqual(["Make tea", "Explain 3D", "T3 pairing", "X"]);
    expect(filled("Use {name}", "make-tea")).toBe("Use Make tea");
    expect(filled("Use {name}", "$&-tea")).toBe("Use $& tea");
  });

  test("what he learned stands apart from what he came with", () => {
    const row = (name: string, learned: boolean) => ({ name, description: "", learned, on: true });
    const list = { skills: [row("make-tea", true), row("showcase", false)], forgotten: [] };
    expect(learnedOf(list).map((s) => s.name)).toEqual(["make-tea"]);
    expect(shippedOf(list).map((s) => s.name)).toEqual(["showcase"]);
  });

  test("the page has its own address", () => {
    expect(parseRoute("#/skills")).toEqual({ view: "part", id: "skills" });
    expect(routeHash({ view: "part", id: "skills" })).toBe("#/skills");
  });
});
