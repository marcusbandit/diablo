import { describe, expect, test } from "bun:test";

import { Engine } from "../src/engine/engine";
import { memoryDisk, memorySecrets } from "../src/engine/disk";
import { balanceMean, burnedMean, kcalMean, lacking, type MealDay, nutrientMean, readMealHistory } from "../src/mealdays";
import { addDays } from "../src/periods";
import { FakeHub, until } from "./fakehub";

const day = (d: number, more: Partial<MealDay> = {}): MealDay => ({ day: `2026-03-${String(d).padStart(2, "0")}`, state: "whole", kcal: 2000, entries: 2, without_kcal: 0, nutrients: {}, have: {}, burned: null, balance: null, ...more });

describe("averages over the food log", () => {
  test("a day with nothing logged is left out, not counted as zero", () => {
    const days = [day(1), day(2, { state: "none", kcal: null, entries: 0 }), day(3, { kcal: 1000 })];
    expect(kcalMean(days)).toEqual({ value: 1500, over: 2 });
    expect(kcalMean([days[1]])).toBeNull();
  });

  test("today and a day known to miss something stay out too", () => {
    expect(kcalMean([day(1), day(2, { state: "running", kcal: 300 }), day(3, { state: "part", kcal: 200 })])).toEqual({ value: 2000, over: 1 });
  });

  test("the balance is averaged only over days that have one", () => {
    const days = [day(1, { balance: -400 }), day(2, { balance: null }), day(3, { balance: 100 }), day(4, { state: "running", balance: -1500 })];
    expect(balanceMean(days)).toEqual({ value: -150, over: 2 });
  });

  test("what he burned counts on days without food, but only whole ones", () => {
    const burned = (kcal: number, state: "whole" | "running" | "part") => ({ kcal, until: 1, state });
    expect(burnedMean([day(1, { state: "none", kcal: null, burned: burned(2200, "whole") }), day(2, { burned: burned(900, "part") }), day(3, { burned: burned(700, "running") })])).toEqual({ value: 2200, over: 1 });
  });

  test("a nutrient's average skips days without it and says when entries lacked it", () => {
    const days = [day(1, { nutrients: { iron_mg: 4 }, have: { iron_mg: 2 } }), day(2), day(3, { nutrients: { iron_mg: 8 }, have: { iron_mg: 1 } })];
    expect(nutrientMean(days, "iron_mg")).toEqual({ value: 6, over: 2, short: true });
    expect(nutrientMean(days.slice(0, 1), "iron_mg")).toEqual({ value: 4, over: 1, short: false });
    expect(nutrientMean(days, "salt_g")).toBeNull();
    expect([lacking(days[0], "iron_mg"), lacking(days[2], "iron_mg")]).toEqual([0, 1]);
  });
});

describe("the hub's food history", () => {
  test("is read with unknowns kept unknown", () => {
    const h = readMealHistory({
      today: "2026-03-10", first: "2026-03-08", targets: { kcal: 2100, protein_g: 120, junk: 4 },
      days: [
        { day: "2026-03-09", state: "none", kcal: null, entries: 0, nutrients: {}, have: {}, burned: { kcal: 2300, until: 5, state: "whole" }, balance: null },
        { day: "2026-03-10", state: "running", kcal: 600, entries: 1, without_kcal: 0, nutrients: { protein_g: 30 }, have: { protein_g: 1 }, burned: null, balance: null },
        { day: "nope" },
      ],
      detail: { day: "2026-03-10", meals: [{ id: 1, ts: 100, what: "Soup", kcal: 600 }, { id: "x" }] },
    })!;
    expect(h.days).toHaveLength(2);
    expect(h.days[0]).toMatchObject({ kcal: null, state: "none", balance: null, burned: { kcal: 2300, state: "whole" } });
    expect(h.targets).toEqual({ kcal: 2100, protein_g: 120 });
    expect(h.detail?.meals.map((m) => m.what)).toEqual(["Soup"]);
    expect(readMealHistory({ days: [] })).toBeNull();
    expect(readMealHistory(null)).toBeNull();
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
      const h = readMealHistory(await e.mealDays(addDays(today, -6), addDays(today, 3), today))!;
      expect(h.days.map((d) => d.day)).toEqual(Array.from({ length: 7 }, (_, i) => addDays(today, i - 6)));
      expect(h.days.at(-1)?.state).toBe("running");
      expect(h.detail?.meals.length).toBe(h.days.at(-1)!.entries);
    } finally {
      e.stop();
      hub.stop();
    }
  });
});
