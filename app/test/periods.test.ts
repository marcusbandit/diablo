import { describe, expect, test } from "bun:test";

import { addDays, dayNow, daysBetween, daysIn, isDay, mean, periodTitle, rangeOf, scaleOf, standsFor, startsLog, step, weekdayOf } from "../src/periods";

describe("periods", () => {
  test("a week runs Monday to Sunday, across months and years", () => {
    expect(rangeOf("week", "2026-03-10")).toEqual({ since: "2026-03-09", until: "2026-03-15" });
    expect(rangeOf("week", "2026-03-09").since).toBe("2026-03-09");
    expect(rangeOf("week", "2026-03-15").since).toBe("2026-03-09");
    expect(rangeOf("week", "2026-01-01")).toEqual({ since: "2025-12-29", until: "2026-01-04" });
    expect([weekdayOf("2026-03-09"), weekdayOf("2026-03-15")]).toEqual([0, 6]);
  });

  test("a month has its own length, leap years too", () => {
    expect(rangeOf("month", "2026-02-10")).toEqual({ since: "2026-02-01", until: "2026-02-28" });
    expect(rangeOf("month", "2028-02-29").until).toBe("2028-02-29");
    expect(rangeOf("month", "2026-12-31")).toEqual({ since: "2026-12-01", until: "2026-12-31" });
    expect(daysIn(rangeOf("month", "2026-04-30"))).toHaveLength(30);
  });

  test("a step lands on the neighbour, and a step back undoes a step on", () => {
    expect(step("day", "2026-03-01", -1)).toBe("2026-02-28");
    expect(step("week", "2026-03-10", -1)).toBe("2026-03-02");
    expect(step("week", "2026-03-10", 1)).toBe("2026-03-16");
    expect(step("month", "2026-03-31", -1)).toBe("2026-02-01");
    expect(step("month", "2026-01-31", 1)).toBe("2026-02-01");
    expect(step("month", "2026-01-15", -1)).toBe("2025-12-01");
  });

  test("a day is a day across both clock changes", () => {
    expect(addDays("2026-03-28", 2)).toBe("2026-03-30");
    expect(addDays("2026-10-24", 2)).toBe("2026-10-26");
    expect(daysBetween("2026-03-01", "2026-04-01")).toBe(31);
    expect([isDay("2026-02-29"), isDay("2028-02-29"), isDay("soon"), isDay(3)]).toEqual([false, true, false, false]);
  });

  test("the title says which period it is", () => {
    const today = "2026-03-10";
    expect(periodTitle("day", today, today)).toBe("Today");
    expect(periodTitle("day", "2026-03-09", today)).toBe("Yesterday");
    expect(periodTitle("day", "2026-03-05", today)).toBe("Thu 5 March");
    expect(periodTitle("week", today, today)).toBe("This week");
    expect(periodTitle("week", "2026-03-04", today)).toBe("Last week");
    expect(periodTitle("week", "2026-02-25", today)).toBe("23 Feb to 1 Mar");
    expect(periodTitle("week", "2026-02-18", today)).toBe("16 to 22 Feb");
    expect(periodTitle("month", "2026-02-18", today)).toBe("February");
    expect(periodTitle("month", "2025-12-18", today)).toBe("December 2025");
  });

  test("a mean leaves out what is not known, and is nothing when nothing is", () => {
    expect(mean([10, null, 20, undefined])).toEqual({ value: 15, over: 2 });
    expect(mean([0, 10])).toEqual({ value: 5, over: 2 });
    expect(mean([null, undefined])).toBeNull();
  });

  test("stepping back ends where the log begins, at once when it is empty, and not before it is known", () => {
    const week = rangeOf("week", "2026-03-11");
    expect([startsLog(week, "2026-03-10"), startsLog(week, "2026-03-09"), startsLog(week, "2026-03-08")]).toEqual([true, true, false]);
    expect([startsLog(week, null), startsLog(week, undefined)]).toEqual([true, false]);
  });

  test("a scale ends on a round number at or over the top", () => {
    expect(scaleOf(1850)).toEqual({ top: 2000, step: 1000 });
    expect(scaleOf(2000)).toEqual({ top: 2000, step: 1000 });
    expect(scaleOf(7, 3, true)).toEqual({ top: 10, step: 5 });
    expect(scaleOf(1, 3, true)).toEqual({ top: 1, step: 1 });
    expect(scaleOf(0)).toEqual({ top: 1, step: 1 });
    for (const max of [3, 17, 42, 260, 999, 2801]) expect(scaleOf(max).top).toBeGreaterThanOrEqual(max);
  });
});

describe("weeks that end today", () => {
  const today = "2026-03-09";
  test("are always seven days, never empty on a Monday", () => {
    expect(rangeOf("week", today, today)).toEqual({ since: "2026-03-03", until: today });
    expect(rangeOf("week", "2026-03-03", today)).toEqual({ since: "2026-03-03", until: today });
    expect(rangeOf("week", "2026-03-02", today)).toEqual({ since: "2026-02-24", until: "2026-03-02" });
    expect(rangeOf("month", today, today)).toEqual(rangeOf("month", today));
  });

  test("step back and on without a gap, and say what they are", () => {
    const back = step("week", today, -1, today);
    expect(back).toBe("2026-02-24");
    expect(rangeOf("week", step("week", back, 1, today), today).until).toBe(today);
    expect(periodTitle("week", today, today, today)).toBe("Last 7 days");
    expect(periodTitle("week", back, today, today)).toBe("24 Feb to 2 Mar");
  });
});

describe("what a page showed last, under the title it opens with", () => {
  const day = (d: string) => ({ span: "day", day: d }) as const;
  const week = (d: string) => ({ span: "week", day: d }) as const;

  test("yesterday's meals never open as today's", () => {
    expect(standsFor(day("2026-03-10"), "2026-03-10", day("2026-03-11"), "2026-03-11")).toBe(false);
    expect(standsFor(day("2026-03-11"), "2026-03-11", day("2026-03-11"), "2026-03-11")).toBe(true);
  });

  test("a day read while it still ran does not stand for the finished one, a finished one does", () => {
    expect(standsFor(day("2026-03-10"), "2026-03-10", day("2026-03-10"), "2026-03-11")).toBe(false);
    expect(standsFor(day("2026-03-09"), "2026-03-10", day("2026-03-09"), "2026-03-11")).toBe(true);
    expect(standsFor(week("2026-03-02"), "2026-03-10", week("2026-03-05"), "2026-03-11")).toBe(true);
    expect(standsFor(week("2026-03-09"), "2026-03-10", week("2026-03-11"), "2026-03-11")).toBe(false);
    expect(standsFor(week("2026-03-09"), "2026-03-11", week("2026-03-11"), "2026-03-11")).toBe(true);
  });

  test("another span or another week does not stand in, and seven days up to today move with it", () => {
    expect(standsFor(week("2026-03-11"), "2026-03-11", day("2026-03-11"), "2026-03-11")).toBe(false);
    expect(standsFor(week("2026-03-02"), "2026-03-10", week("2026-03-10"), "2026-03-10")).toBe(false);
    expect(standsFor(week("2026-03-11"), "2026-03-11", week("2026-03-11"), "2026-03-11", true)).toBe(true);
    expect(standsFor(week("2026-03-04"), "2026-03-10", week("2026-03-04"), "2026-03-11", true)).toBe(false);
  });

  test("the hub's day counts until the day here turns over", () => {
    expect(dayNow({ today: "2026-03-10", heard: "2026-03-11" }, "2026-03-11")).toBe("2026-03-10");
    expect(dayNow({ today: "2026-03-10", heard: "2026-03-10" }, "2026-03-11")).toBe("2026-03-11");
  });
});
