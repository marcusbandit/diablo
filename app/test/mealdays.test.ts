import { describe, expect, test } from "bun:test";

import { Engine } from "../src/engine/engine";
import { memoryDisk, memorySecrets } from "../src/engine/disk";
import { counts, gapIn, lacking, type MealDay, readMealHistory, valueOn } from "../src/mealdays";
import { addDays } from "../src/periods";
import { FakeHub, until } from "./fakehub";

const day = (d: number, more: Partial<MealDay> = {}): MealDay => ({ day: `2026-03-${String(d).padStart(2, "0")}`, state: "whole", kcal: 2000, entries: 2, meals: 2, without_kcal: 0, marks: {}, nutrients: {}, have: {}, burned: null, balance: null, ...more });

describe("what keeps a day out of the averages", () => {
  test("is said in one word, and a full day has nothing to say", () => {
    const burned = { kcal: 2300, until: 5, state: "whole" as const };
    expect(gapIn(day(1, { burned }))).toBeNull();
    expect(gapIn(day(1, { state: "none", kcal: null, entries: 0 }))).toBe("none");
    expect(gapIn(day(1, { state: "part", without_kcal: 1 }))).toBe("kcal");
    expect(gapIn(day(1, { state: "part", kcal: 240, meals: 0 }))).toBe("snacks");
    expect(gapIn(day(1, { state: "part", kcal: 500, meals: 1 }))).toBe("little");
    expect(gapIn(day(1, { burned: { ...burned, state: "part" } }))).toBe("burned");
    expect(gapIn(day(1, { state: "running", kcal: 200, burned }))).toBeNull();
  });

  test("only a finished, full day counts", () => {
    expect([day(1), day(2, { state: "running" }), day(3, { state: "part" }), day(4, { state: "none", kcal: null })].map(counts)).toEqual([true, false, false, false]);
  });
});

describe("one nutrient on one day", () => {
  test("is unknown when no entry gave it, and short when some did not", () => {
    const d = day(1, { nutrients: { iron_mg: 4, salt_g: 2 }, have: { iron_mg: 2, salt_g: 1 } });
    expect(valueOn(d, "iron_mg")).toEqual({ value: 4, short: false });
    expect(valueOn(d, "salt_g")).toEqual({ value: 2, short: true });
    expect(valueOn(d, "calcium_mg")).toBeNull();
    expect(valueOn(day(1, { without_kcal: 1 }), "kcal")).toEqual({ value: 2000, short: true });
    expect([lacking(d, "iron_mg"), lacking(d, "salt_g")]).toEqual([0, 1]);
  });
});

describe("the hub's food history", () => {
  test("is read with unknowns kept unknown", () => {
    const h = readMealHistory({
      today: "2026-03-10", first: "2026-03-08", goals: [{ key: "protein_g", kind: "floor", unit: "g", main: true, low: 120, high: null, by: "guide", suggested: { low: 120, high: null }, why: "Because.", source: null }, { key: "junk", kind: "floor" }],
      days: [
        { day: "2026-03-09", state: "none", kcal: null, entries: 0, nutrients: {}, have: {}, burned: { kcal: 2300, until: 5, state: "whole" }, balance: null },
        { day: "2026-03-10", state: "running", kcal: 600, entries: 1, without_kcal: 0, nutrients: { protein_g: 30 }, have: { protein_g: 1 }, burned: null, balance: null },
        { day: "nope" },
      ],
      detail: { day: "2026-03-10", meals: [{ id: 1, ts: 100, what: "Soup", kcal: 600 }, { id: "x" }] },
    })!;
    expect(h.days).toHaveLength(2);
    expect(h.days[0]).toMatchObject({ kcal: null, state: "none", balance: null, burned: { kcal: 2300, state: "whole" } });
    expect(h.goals.map((g) => [g.key, g.low])).toEqual([["protein_g", 120]]);
    expect([h.pace, h.average]).toEqual([null, null]);
    expect(h.detail?.meals.map((m) => m.what)).toEqual(["Soup"]);
    expect(readMealHistory({ days: [] })).toBeNull();
    expect(readMealHistory(null)).toBeNull();
  });

  test("carries the day's creatine and keeps it out of the goals", () => {
    const h = readMealHistory({
      today: "2026-03-10", first: null, days: [],
      goals: [{ key: "creatine_g", kind: "floor", unit: "g", main: true, low: 1, high: null, by: "guide", suggested: { low: 1, high: null }, why: "No.", source: null }],
      detail: { day: "2026-03-10", meals: [{ id: 1, ts: 100, what: "Steak", kcal: 500, items: [{ name: "Steak", grams: 200, kcal: 500, n: { protein_g: 50, creatine_g: 0.7 } }], nutrients: { creatine_g: 0.7 } }], creatine: { day: "2026-03-10", ml: 13, doses: 2, supplement_g: 7.8, food_g: 0.7, total_g: 8.5 } },
    })!;
    expect(h.detail?.creatine).toEqual({ day: "2026-03-10", ml: 13, doses: 2, supplementG: 7.8, foodG: 0.7, totalG: 8.5 });
    expect(h.detail?.meals[0].items[0].n).toEqual({ protein_g: 50, creatine_g: 0.7 });
    expect(h.goals).toEqual([]);
    expect(readMealHistory({ today: "2026-03-10", days: [], detail: { day: "2026-03-10", meals: [], creatine: { day: "bad" } } })?.detail?.creatine).toBeNull();
  });

  test("comes from the hub by dates, with one day's entries when asked", async () => {
    const hub = new FakeHub();
    const e = new Engine({
      disk: memoryDisk(),
      secrets: memorySecrets("tok-known"),
      fetch: (input, init) => fetch(input, init),
      hubs: [hub.base],
      deviceName: "Test phone",
      source: "phone",
      pollMs: 60_000,
      retryMs: 40,
      streamRetryMs: 40,
      pingS: 5,
    });
    try {
      expect(await e.mealDays("2026-03-01", "2026-03-02")).toBeNull();
      await e.start();
      await until(() => e.state.link === "online");
      const today = readMealHistory(await e.mealDays("2026-03-01", "2026-03-01"))!.today;
      const h = readMealHistory(await e.mealDays(addDays(today, -6), addDays(today, 3), { detail: today }))!;
      expect(h.days.map((d) => d.day)).toEqual(Array.from({ length: 7 }, (_, i) => addDays(today, i - 6)));
      expect(h.days.at(-1)?.state).toBe("running");
      expect(h.detail?.meals.length).toBe(h.days.at(-1)!.entries);
    } finally {
      e.stop();
      hub.stop();
    }
  });
});
