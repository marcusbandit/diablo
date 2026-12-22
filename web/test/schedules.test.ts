import { goesOut, inAnHour, laterTimes, putBack } from "../src/views/composer/later";
import type { Schedule } from "@diablo/hub";
import { describe, expect, test } from "bun:test";
import { parseRoute, routeHash } from "../src/lib/route";
import { addDays, changeOf, draftOf, draftOfIdea, dueOf, emptyDraft, newOf, nextOn, recast, repeatOf, repeatsWords, timed, wallNow, weekday, whenWords, plainLine } from "../src/views/schedules/when";

const ZONE = "Europe/Copenhagen";
const NOW = { date: "2026-12-22", time: "10:00" };
const row = (more: Partial<Schedule> = {}): Schedule => ({
  id: 4, kind: "task", title: "Sort the notes", text: "Sort the notes", name: "", model: "", effort: "", lands: "room", notify: false, status: "active",
  recurrence: "daily", repeats: "every day at 08:00", next: null, time: "2026-12-01T08:00", home_only: false, source: "app", last: null, ...more,
});

describe("the wall clock of the hub", () => {
  test("is read in its zone, summer and winter", () => {
    expect(wallNow(ZONE, new Date("2026-12-22T23:30:00Z"))).toEqual({ date: "2026-12-23", time: "00:30" });
    expect(wallNow(ZONE, new Date("2026-07-01T22:30:00Z"))).toEqual({ date: "2026-07-02", time: "00:30" });
  });
  test("days are counted on the calendar, over a change of the clocks", () => {
    expect(addDays("2026-10-24", 2)).toBe("2026-10-26");
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
  });
  test("the next Tuesday is today only while its time is still to come", () => {
    expect(weekday(NOW.date)).toBe(1);
    expect(nextOn(1, "11:00", NOW)).toBe("2026-12-22");
    expect(nextOn(1, "10:00", NOW)).toBe("2026-12-29");
    expect(nextOn(0, "11:00", NOW)).toBe("2026-12-28");
  });
  test("a time is said by its day", () => {
    const now = new Date("2026-12-22T09:00:00Z");
    expect(whenWords(new Date("2026-12-22T12:00:00Z"), ZONE, now)).toBe("Today at 13:00");
    expect(whenWords(new Date("2026-12-22T23:30:00Z"), ZONE, now)).toBe("Tomorrow at 00:30");
    expect(whenWords(new Date("2026-12-24T08:00:00Z"), ZONE, now)).toBe("Thu 24 Dec at 09:00");
    expect(whenWords(new Date("2027-01-04T08:00:00Z"), ZONE, now)).toBe("Mon 4 Jan 2027 at 09:00");
  });
});

describe("the form", () => {
  test("sends a date only where it matters", () => {
    const d = { ...emptyDraft(NOW), text: " Sort the notes ", time: "08:30" };
    expect(newOf(d)).toMatchObject({ kind: "task", text: "Sort the notes", due: "08:30", repeat: "daily" });
    expect(dueOf({ ...d, cadence: "none" })).toBe("2026-12-23T08:30");
    expect(dueOf({ ...d, cadence: "weekly" })).toBe("2026-12-23T08:30");
    expect(dueOf({ ...d, cadence: "manual" })).toBe("");
    expect(repeatOf({ ...d, cadence: "every", every: "2", unit: "d" })).toBe("every 2d");
    expect(repeatOf({ ...d, cadence: "cron", cron: " 0 9 * * 1 " })).toBe("cron 0 9 * * 1");
  });
  test("asks for the next times only when it holds one", () => {
    const d = emptyDraft(NOW);
    expect(timed(d)).toBe(true);
    expect(timed({ ...d, time: "" })).toBe(false);
    expect(timed({ ...d, cadence: "every", every: "" })).toBe(false);
    expect(timed({ ...d, cadence: "cron", cron: " " })).toBe(false);
    expect(timed({ ...d, cadence: "manual", time: "" })).toBe(true);
  });
  test("an edit sends only what changed", () => {
    const start = draftOf(row(), NOW);
    expect(changeOf(start, start)).toEqual({});
    expect(changeOf(start, { ...start, text: "Sort them all" })).toEqual({ text: "Sort them all" });
    expect(changeOf(start, { ...start, time: "09:15", notify: true })).toEqual({ due: "09:15", notify: true });
    expect(changeOf(start, { ...start, cadence: "manual" })).toEqual({ repeat: "manual" });
    expect(changeOf(start, { ...start, cadence: "weekly", date: "2026-12-24" })).toEqual({ repeat: "weekly", due: "2026-12-24T08:00" });
    expect(changeOf(draftOf(row({ model: "claude-opus-5-6" }), NOW), start)).toEqual({ model: "" });
  });
  test("reads every cadence back as it was set", () => {
    for (const recurrence of ["none", "hourly", "daily", "weekdays", "weekly", "every 3h", "every 45m", "cron 0 9 * * 1-5", "manual"])
      expect(repeatOf(draftOf(row({ recurrence }), NOW))).toBe(recurrence);
  });
  test("an idea fills it", () => {
    const idea = { id: "week", kind: "task" as const, title: "Week ahead", text: "Look at next week.", due: "2026-12-27T17:00", repeat: "weekly" };
    expect(newOf(draftOfIdea(idea, NOW))).toMatchObject({ name: "Week ahead", due: "2026-12-27T17:00", repeat: "weekly" });
    expect(dueOf(draftOfIdea({ ...idea, due: "07:30", repeat: "weekdays" }, NOW))).toBe("07:30");
  });
});

test("the cadence starts with a capital, and one that comes once says so", () => {
  expect(repeatsWords(row())).toBe("Every day at 08:00");
  expect(repeatsWords(row({ recurrence: "none", repeats: "once" }))).toBe("Once");
});

test("the page has its own address", () => {
  expect(parseRoute(routeHash({ view: "part", id: "schedules" }))).toEqual({ view: "part", id: "schedules" });
});

test("the times to send later are the ones still to come", () => {
  const due = (date: string, time: string) => laterTimes({ date, time }).map((x) => x.due);
  expect(due("2026-12-23", "10:00")).toEqual(["+60m", "2026-12-23T18:00", "2026-12-24T09:00", "2026-12-28T09:00"]);
  expect(due("2026-12-27", "20:00")).toEqual(["+60m", "2026-12-28T09:00"]);
  expect(due("2026-12-28", "08:00")).toEqual(["+60m", "2026-12-28T09:00", "2026-12-28T18:00", "2026-12-29T09:00"]);
  const at = (next: string) => goesOut(next, "UTC", new Date("2026-12-23T10:00:00Z"));
  expect([at("2026-12-24T09:00:00Z"), at("2026-12-28T09:00:00Z")]).toEqual(["Goes out tomorrow at 09:00", "Goes out Mon 28 Dec at 09:00"]);
  const hour = (time: string) => inAnHour("UTC", Date.parse(`2026-12-23T${time}Z`));
  expect([hour("10:00:00"), hour("10:00:20")]).toEqual(["11:00", "11:01"]);
});

test("a message the hub refused goes back in front of what he wrote since", () => {
  expect(putBack("Call the dentist", "")).toBe("Call the dentist");
  expect(putBack("Call the dentist", "Check the oven")).toBe("Call the dentist\n\nCheck the oven");
});

test("a run's one line has no Markdown marks", () => {
  expect(plainLine("Moved **14 notes**. Two left: - `ideas` - [train times](https://example.com/a)")).toBe("Moved 14 notes. Two left: - ideas - train times");
  expect(plainLine("## Today 2 - 1 is 1")).toBe("Today 2 - 1 is 1");
});

test("another cadence keeps the weekday and lands on the next time that fits", () => {
  const daily = { ...emptyDraft(NOW), cadence: "daily" as const, date: "2026-12-01", time: "08:00" };
  expect(recast(daily, "none", 1, NOW).date).toBe("2026-12-23");
  expect(recast({ ...daily, time: "12:00" }, "every", 1, NOW).date).toBe("2026-12-22");
  const friday = { ...daily, cadence: "weekly" as const, date: "2026-12-18" };
  const once = recast(friday, "none", weekday(friday.date), NOW);
  expect(recast(once, "weekly", weekday(friday.date), NOW).date).toBe("2026-12-25");
  expect(recast({ ...daily, date: "" }, "weekly", 1, NOW).date).toBe("2026-12-22");
});
