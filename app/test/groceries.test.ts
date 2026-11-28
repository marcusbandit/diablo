import { describe, expect, test } from "bun:test";

import { addAct, apply, applyAdd, changeAct, cleanName, type Groceries, readGroceries } from "../src/groceries";

const list = (): Groceries => ({
  need: [{ id: 1, name: "Oat milk" }, { id: 2, name: "Rye bread" }],
  got: [{ id: 3, name: "Apples" }],
  home: [{ id: 4, name: "Lentils" }],
  often: [{ name: "Carrots", times: 4 }],
});

describe("reading the panel", () => {
  test("the groceries block is found among the others and bad rows are skipped", () => {
    const g = readGroceries([
      { kind: "list", title: "Groceries" },
      { kind: "groceries", need: [{ id: 1, name: "Pears" }, { id: "x", name: "bad" }, { id: 2 }], got: null, home: [], often: [{ name: "Tea", times: 3 }, { times: 2 }] },
    ]);
    expect(g).toEqual({ need: [{ id: 1, name: "Pears" }], got: [], home: [], often: [{ name: "Tea", times: 3 }] });
  });

  test("no block means nothing to show", () => {
    expect(readGroceries([{ kind: "list" }])).toBeNull();
    expect(readGroceries(null)).toBeNull();
  });
});

describe("taps show at once", () => {
  test("ticking moves a row to the ticked ones and unticking moves it back", () => {
    const ticked = apply(list(), "bought", 2);
    expect(ticked.need.map((x) => x.id)).toEqual([1]);
    expect(ticked.got.map((x) => x.id)).toEqual([2, 3]);
    expect(apply(ticked, "unbought", 2).need.map((x) => x.id)).toEqual([1, 2]);
  });

  test("clearing moves every ticked row home, and used or thrown away closes it", () => {
    const cleared = apply(list(), "clear");
    expect(cleared.got).toEqual([]);
    expect(cleared.home.map((x) => x.id)).toEqual([3, 4]);
    expect(apply(cleared, "tossed", 4).home.map((x) => x.id)).toEqual([3]);
    expect(apply(cleared, "used", 3).home.map((x) => x.id)).toEqual([4]);
  });

  test("remove takes a row off the list", () => {
    expect(apply(list(), "remove", 1).need.map((x) => x.id)).toEqual([2]);
  });

  test("adding shows the item, skips one already there and brings a ticked one back", () => {
    const added = applyAdd(list(), "  carrots ", -1);
    expect(added.need.at(-1)).toEqual({ id: -1, name: "Carrots" });
    expect(added.often).toEqual([]);
    expect(applyAdd(list(), "OAT MILK", -2).need.length).toBe(2);
    expect(applyAdd(list(), "Oat milk!", -4).need.length).toBe(2);
    const back = applyAdd(list(), "apples", -3);
    expect(back.got).toEqual([]);
    expect(back.need.at(-1)).toEqual({ id: 3, name: "Apples" });
  });
});

describe("what goes to the hub", () => {
  test("acts name the module, the action and the row", () => {
    expect(addAct("  rye   bread. ")).toEqual({ module: "groceries", action: "add", args: { name: "rye bread" } });
    expect(changeAct("bought", 7)).toEqual({ module: "groceries", action: "bought", args: { id: 7 } });
    expect(changeAct("clear")).toEqual({ module: "groceries", action: "clear", args: {} });
  });

  test("names are trimmed and kept short", () => {
    expect(cleanName("x".repeat(80)).length).toBe(60);
    expect(cleanName(" ;; ")).toBe("");
  });
});
