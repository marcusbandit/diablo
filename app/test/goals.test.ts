import { describe, expect, test } from "bun:test";

import { bodyAct, fine, FULL, lineOfGoal, readAverage, readFocus, readGoals, readMarks, readPace, targetAct, typed } from "../src/goals";
import { readMealHistory } from "../src/mealdays";
import { addDays } from "../src/periods";
import { fakeMeals, mealDays } from "./fakehistory";

const floor = { key: "protein_g", kind: "floor", unit: "g", main: true, low: 120, high: null, by: "guide", suggested: { low: 120, high: null }, why: "Why.", source: { name: "A study", url: "https://example.com/study" } };

describe("the daily targets from the hub", () => {
  test("are read by name, and one with a bound missing or an unknown name is left out", () => {
    const read = readGoals([floor, { ...floor, key: "salt_g", kind: "ceiling", low: null, high: 5 }, { ...floor, key: "kcal", kind: "range" }, { ...floor, key: "magic" }, null]);
    expect(read.map((g) => [g.key, g.low, g.high])).toEqual([["protein_g", 120, null], ["salt_g", null, 5]]);
  });

  test("link only to a secure page", () => {
    expect(readGoals([{ ...floor, source: { name: "X", url: "javascript:alert(1)" } }])[0].source).toBeNull();
  });

  test("an unknown state never reads as hit or missed", () => {
    expect(readMarks({ protein_g: { state: "great", by: 4 }, salt_g: { state: "over", by: 1.2 } })).toEqual({ protein_g: { state: "unknown", by: 4 }, salt_g: { state: "over", by: 1.2 } });
  });

  test("the one that matters most needs a name, unless all are met", () => {
    expect(readFocus({ key: "fibre_g", state: "short", by: 9 })).toEqual({ key: "fibre_g", state: "short", by: 9 });
    expect(readFocus({ key: null, state: "hit", by: null })).toEqual({ key: null, state: "hit", by: null });
    expect(readFocus({ key: "magic", state: "short", by: 9 })).toBeNull();
    expect(readFocus(null)).toBeNull();
  });
});

describe("a target on a line", () => {
  test("stands at the same place whatever its size, and a value far over stays on the line", () => {
    expect(lineOfGoal({ low: 120, high: null }, 60)).toEqual({ value: FULL / 2, low: FULL, high: null });
    expect(lineOfGoal({ low: null, high: 5 }, 50)).toEqual({ value: 1, low: null, high: FULL });
    expect(lineOfGoal({ low: 1500, high: 2000 }, 0)).toEqual({ value: 0, low: 0.75 * FULL, high: FULL });
  });
});

describe("what he types", () => {
  test("takes a decimal comma and a thousands one", () => {
    expect(["92,5", "92.5", "1,900", "1900", " 5 "].map(typed)).toEqual([92.5, 92.5, 1900, 1900, 5]);
    expect(["", "0", "1.2.3", "-4"].map(typed)).toEqual([null, null, null, null]);
    expect([fine(""), fine("80"), fine("8..")]).toEqual([true, true, false]);
  });

  test("only what changed is sent, and an emptied field takes it away", () => {
    expect(bodyAct({ waist: "94", weight: "80", goal: "" }, { waist: "93", weight: "", goal: "" }).args).toEqual({ waist: "93", weight: "" });
    expect(targetAct("protein_g", null, null)).toEqual({ module: "meals", action: "target", args: { key: "protein_g", low: null, high: null } });
  });
});

describe("the pace and the averages", () => {
  test("need no weight and no goal", () => {
    const p = readPace({ window: 28, days: 4, incomplete: 2, rough: true, balance: -330, kg_week: -0.3, goal: null, weight: null, waist: null })!;
    expect(p).toMatchObject({ days: 4, incomplete: 2, rough: true, balance: -330, kgWeek: -0.3, goal: null, weight: null, waist: null });
  });

  test("no full day means no pace, not a pace of zero", () => {
    expect(readPace({ days: 0, incomplete: 3, balance: null, kg_week: null })).toMatchObject({ balance: null, kgWeek: null });
    expect(readAverage({ days: 0, values: {}, marks: {}, hits: {}, energy: null, focus: null })).toMatchObject({ days: 0, energy: null, focus: null });
  });

  test("a week from the hub says which days are judged", () => {
    const today = "2026-03-30";
    const h = readMealHistory(mealDays(fakeMeals(today), today, { since: addDays(today, -6), until: today, detail: null, average: addDays(today, -6) }, {}, { waist: [], weight: [], goal: null }))!;
    const judged = h.days.filter((d) => Object.keys(d.marks).length).map((d) => d.state);
    expect(new Set(judged)).toEqual(new Set(["whole", "running"]));
    expect(h.days.at(-1)!.marks.protein_g?.state).not.toBe("short");
    expect(h.average!.days).toBe(h.days.filter((d) => d.state === "whole").length);
    expect(h.goals).toHaveLength(12);
  });
});
