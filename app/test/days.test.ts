import { afterAll, describe, expect, test } from "bun:test";

import { clock, dayLabel, dayStarts } from "../src/days";

const zone = process.env.TZ;
process.env.TZ = "Europe/Copenhagen";
afterAll(() => {
  if (zone === undefined) delete process.env.TZ;
  else process.env.TZ = zone;
});

/** Unix seconds for a local time. */
const at = (y: number, m: number, d: number, h = 12, min = 0) => new Date(y, m - 1, d, h, min).getTime() / 1000;

describe("the day divider", () => {
  const now = at(2026, 12, 9, 14, 30);

  test("today and yesterday by the calendar, not by 24 hours", () => {
    expect(dayLabel(at(2026, 12, 9, 0, 1), now)).toBe("Today");
    expect(dayLabel(at(2026, 12, 8, 23, 59), now)).toBe("Yesterday");
    expect(dayLabel(at(2026, 12, 8, 0, 0), now)).toBe("Yesterday");
  });

  test("the past week by weekday, then the date", () => {
    expect(dayLabel(at(2026, 12, 7), now)).toBe("Monday");
    expect(dayLabel(at(2026, 12, 3), now)).toBe("Thursday");
    expect(dayLabel(at(2026, 12, 2), now)).toBe("2 December");
    expect(dayLabel(at(2026, 1, 15), now)).toBe("15 January");
  });

  test("a line stamped a moment ahead of this clock is still today", () => {
    expect(dayLabel(at(2026, 12, 10, 0, 0), at(2026, 12, 9, 23, 59))).toBe("Today");
  });

  test("the year only when it is not this year", () => {
    expect(dayLabel(at(2025, 12, 3), now)).toBe("3 December 2025");
  });

  test("a week that crosses the clock change still counts its days", () => {
    expect(dayLabel(at(2026, 10, 24), at(2026, 10, 26, 9))).toBe("Saturday");
    expect(dayLabel(at(2026, 10, 25, 1), at(2026, 10, 26, 0, 30))).toBe("Yesterday");
  });
});

describe("where the dividers go", () => {
  test("before the first line and before each new day, never between lines of one day", () => {
    const lines = [at(2026, 12, 7, 9), at(2026, 12, 7, 22), at(2026, 12, 8, 0, 5), at(2026, 12, 9, 8), at(2026, 12, 9, 8, 1)].map((ts) => ({ ts }));
    expect(dayStarts(lines)).toEqual([true, false, true, true, false]);
  });

  test("a line with no time joins the day before it", () => {
    expect(dayStarts([{ ts: at(2026, 12, 9) }, { ts: 0 }, { ts: at(2026, 12, 9, 13) }])).toEqual([true, false, false]);
  });
});

describe("the time beside a line", () => {
  test("24 hour with leading zeros", () => {
    expect(clock(at(2026, 12, 9, 9, 5))).toBe("09:05");
    expect(clock(at(2026, 12, 9, 23, 59))).toBe("23:59");
  });
});
