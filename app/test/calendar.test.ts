import { describe, expect, test } from "bun:test";

import { asOf, bar, coming, dayText, planOf, readCalendar, within } from "../src/calendar";
import { S } from "../src/strings";
import { calendarBlock } from "./fakehub";

const read = () => readCalendar([{ kind: "list" }, calendarBlock()])!;

describe("reading the panel", () => {
  test("plans, terms, courses and dated items are read", () => {
    const c = read();
    expect(c.entries.map((e) => e.title)).toEqual(["Choose electives", "Kite Design", "Study trip"]);
    expect(c.plans.map((p) => [p.name, p.real, p.terms.length])).toEqual([["Real plan", true, 2], ["Extra year", false, 4]]);
    const autumn = c.plans[0].terms[0];
    expect(autumn).toMatchObject({ name: "Autumn 2030", now: true, ects: 20 });
    expect(autumn.courses.map((x) => [x.key, x.state, x.period, x.tries])).toEqual([["x200", "enrolled", "", 0], ["x210", "enrolled", "january", 0], ["x110", "planned", "", 1]]);
    expect(c.plans[1].terms[2].courses[0].warning).toContain("runs in spring");
  });

  test("broken rows are skipped, an unknown kind is kept and an empty calendar is not a failure", () => {
    const c = readCalendar([{ kind: "calendar", today: "2030-10-01", entries: [{ id: 1 }, { id: 2, title: "x", day: "soon" }, { id: 3, kind: "concert", title: "Brass", day: "2030-10-02" }], study: { plans: [{ id: 0, real: true, name: "Real plan", terms: [{}, { key: "a", name: "A", courses: [{ name: "no key" }] }] }] } }])!;
    expect(c.entries.map((e) => [e.id, e.kind])).toEqual([[3, "concert"]]);
    expect(c.plans[0].terms.map((t) => t.courses)).toEqual([[]]);
    expect(c.plans[0].totals.total).toBe(0);
    expect(readCalendar([{ kind: "calendar" }])).toEqual({ today: "", entries: [], plans: [] });
    expect(readCalendar([{ kind: "list" }])).toBeNull();
    expect(readCalendar(null)).toBeNull();
  });
});

describe("what is shown", () => {
  test("a what-if that is gone falls back to the real plan", () => {
    const c = read();
    expect(planOf(c, 2)?.name).toBe("Extra year");
    expect(planOf(c, 99)?.real).toBe(true);
    expect(planOf({ ...c, plans: [] }, 0)).toBeNull();
  });

  test("dated items sit in their term, and one that runs over several days is coming until it ends", () => {
    const c = read();
    expect(within(c, c.plans[0].terms[0]).map((e) => e.id)).toEqual([1, 2]);
    expect(coming({ ...c, today: "2030-12-10" }).map((e) => e.id)).toEqual([2, 3]);
    expect(coming({ ...c, today: "2031-04-03" }).map((e) => e.id)).toEqual([3]);
    expect(coming({ ...c, today: "2031-04-04" })).toEqual([]);
  });

  test("a calendar kept from an earlier day counts from the day it is", () => {
    const c = { ...read(), today: "2030-12-10" };
    expect(coming(asOf(c, "2031-04-03")).map((e) => e.id)).toEqual([3]);
    expect(asOf(c, "2030-12-10")).toBe(c);
    expect(asOf(c, "2030-12-09")).toBe(c);
  });

  test("the bar fills by share and never past the end", () => {
    const t = read().plans[0].totals;
    expect(bar(t).map((x) => [x.state, x.share])).toEqual([["passed", 0.2], ["enrolled", 0.2], ["planned", 0.3]]);
    const over = bar({ ...t, total: 30 }).reduce((n, x) => n + x.share, 0);
    expect(over).toBeCloseTo(1);
    expect(bar({ ...t, total: 0, expected: 0 })).toEqual([]);
  });

  test("days read plainly, with the year only when it is another one", () => {
    const [electives, exam, trip] = read().entries;
    expect(dayText(electives, "2030-10-01", S.days.month)).toBe("15 November");
    expect(dayText(exam, "2030-10-01", S.days.month)).toBe("10 December, 09:00");
    expect(dayText(trip, "2031-01-01", S.days.month)).toBe("28 March to 3 April");
    expect(dayText(trip, "2030-10-01", S.days.month)).toBe("28 March to 3 April 2031");
    expect(dayText({ day: "2030-12-30", until: "2031-01-02", at: "" }, "2030-10-01", S.days.month)).toBe("30 December to 2 January 2031");
  });
});
