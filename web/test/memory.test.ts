import { describe, expect, test } from "bun:test";
import type { MemoryFact, MemoryPage } from "@diablo/hub";
import { parseRoute, routeHash } from "../src/lib/route";
import { countOf, factsOf, tagsIn, tagsOf } from "../src/views/memory/facts";

const fact = (id: number, stage: MemoryFact["stage"], tags: string[] = []): MemoryFact => ({ id, ts: id, text: `fact ${id}`, tags, stage, stage_label: stage, about: "" });
const page: MemoryPage = {
  q: "",
  total: 3,
  reasons: [],
  groups: [
    { stage: "mentioned", label: "", count: 1, facts: [fact(2, "mentioned", ["food"])] },
    { stage: "confirmed", label: "", count: 2, facts: [fact(3, "confirmed", ["home", "food"]), fact(1, "confirmed")] },
    { stage: "let_go", label: "", count: 1, facts: [fact(4, "let_go", ["home"])] },
  ],
};

describe("the memory page", () => {
  test("All holds everything but the forgotten, newest first", () => {
    expect(factsOf(page, "all").map((f) => f.id)).toEqual([3, 2, 1]);
    expect(countOf(page, "all")).toBe(3);
  });
  test("a forgotten fact has a tab of its own", () => {
    expect(factsOf(page, "let_go").map((f) => f.id)).toEqual([4]);
    expect(countOf(page, "let_go")).toBe(1);
    expect(countOf(page, "learned")).toBe(0);
  });
  test("a tag narrows the tab", () => {
    expect(factsOf(page, "all", "food").map((f) => f.id)).toEqual([3, 2]);
    expect(tagsOf(page)).toEqual(["food", "home"]);
  });
  test("tags are read from a line once each", () => {
    expect(tagsIn(" home, food ,, home")).toEqual(["home", "food"]);
  });
});

test("standing approvals have an address of their own", () => {
  for (const r of [{ view: "approvals" }, { view: "approvals", always: true }, { view: "approvals", tools: true }] as const) expect(parseRoute(routeHash(r))).toEqual(r);
});
