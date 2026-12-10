import { describe, expect, test } from "bun:test";

import { applyRemove, blank, count, draftOf, readTaste, removeAct, saveAct } from "../src/taste";

const block = {
  kind: "taste",
  owner: "Marcus",
  people: [
    {
      person: "Marcus",
      key: "marcus",
      own: true,
      groups: [
        {
          category: "food",
          entries: [
            { id: 1, item: "Mushrooms", context: "", stance: "dislike", note: "", certainty: "high", aspiration: "", source: "said" },
            { id: 2, item: "Potato", context: "on pizza", stance: "dislike", note: "", certainty: "high", aspiration: "", source: "said" },
            { id: "x", item: "bad" },
          ],
        },
        { category: "music", entries: [] },
      ],
    },
    { person: "Alex", key: "alex", own: false, groups: [{ category: "food", entries: [{ id: 3, item: "Sushi", stance: "love", certainty: "low" }] }] },
    { person: "", groups: [] },
  ],
};

describe("reading the panel", () => {
  test("people, groups and entries are read and bad ones skipped", () => {
    const t = readTaste([{ kind: "list" }, block])!;
    expect(t.people.map((p) => p.person)).toEqual(["Marcus", "Alex"]);
    expect(t.people[0].groups.map((g) => g.category)).toEqual(["food"]);
    expect(t.people[0].groups[0].entries.map((e) => e.id)).toEqual([1, 2]);
    expect(t.people[1].groups[0].entries[0]).toMatchObject({ item: "Sushi", stance: "love", certainty: "low", aspiration: "", context: "" });
    expect(count(t)).toBe(3);
  });

  test("no taste block is null", () => {
    expect(readTaste([{ kind: "list" }])).toBeNull();
    expect(readTaste(null)).toBeNull();
  });
});

describe("acts", () => {
  test("a new entry adds for the owner when no person is given", () => {
    const act = saveAct({ ...blank(" olives "), stance: "dislike", context: " on  pizza " }, "Marcus");
    expect(act).toEqual({
      module: "taste",
      action: "add",
      args: { item: "olives", context: "on pizza", person: "Marcus", category: "food", stance: "dislike", note: "", aspiration: undefined },
    });
  });

  test("an edit updates by id and clears a goal with none", () => {
    const t = readTaste([block])!;
    const alex = t.people[1];
    const d = draftOf(alex, alex.groups[0], alex.groups[0].entries[0]);
    expect(d.person).toBe("Alex");
    const act = saveAct({ ...d, category: "Restaurants" }, "Marcus");
    expect(act).toMatchObject({ action: "update", args: { id: 3, person: "Alex", category: "restaurants", aspiration: "none" } });
    const own = t.people[0];
    expect(draftOf(own, own.groups[0], own.groups[0].entries[1]).person).toBe("");
  });

  test("a removal shows at once and empty groups and people go", () => {
    const t = readTaste([block])!;
    expect(removeAct(3)).toEqual({ module: "taste", action: "remove", args: { id: 3 } });
    const after = applyRemove(t, 3);
    expect(after.people.map((p) => p.person)).toEqual(["Marcus"]);
    expect(count(applyRemove(applyRemove(after, 1), 2))).toBe(0);
  });
});
