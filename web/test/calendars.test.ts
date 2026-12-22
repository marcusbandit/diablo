import type { CalendarAccount, Planned } from "@diablo/hub";
import { describe, expect, test } from "bun:test";
import { byDay, dayAfter, sample, signedInSince } from "../src/views/calendars/lists";

const one = (title: string, day: string, over: Partial<Planned> = {}): Planned => ({ kind: "event", title, day, until: "", at: "", end: "", source: "", color: "", note: "", unconfirmed: false, ...over });
const account = (id: string, over: Partial<CalendarAccount> = {}): CalendarAccount => ({ id, kind: "google", name: id, user: "", problem: "", signed_out: false, checked: 1, fixed: false, calendars: [], ...over });

describe("calendars", () => {
  test("the day after is right over a change of the hour and of the year", () => {
    expect(dayAfter("2026-10-24", 2)).toBe("2026-10-26");
    expect(dayAfter("2026-12-31")).toBe("2027-01-01");
  });

  test("something over several days stands on each of them, and a night only on its first", () => {
    const days = byDay("2026-12-19", [one("Trip", "2026-12-18", { until: "2026-12-20" }), one("Party", "2026-12-20", { at: "22:00", end: "02:00", until: "2026-12-21" }), one("Far", "2027-01-20")]);
    expect(days.map((d) => [d.day, d.entries.map((e) => e.title)])).toEqual([
      ["2026-12-19", ["Trip"]],
      ["2026-12-20", ["Trip", "Party"]],
    ]);
  });

  test("a sign in is done when its account is there", () => {
    expect(signedInSince([], [account("a", { kind: "ics" })], "google")).toBeUndefined();
    expect(signedInSince([account("a")], [account("a"), account("b")], "google")?.id).toBe("b");
    const out = account("a", { signed_out: true });
    expect(signedInSince([out], [out], "google", "a")).toBeUndefined();
    expect(signedInSince([out], [account("a")], "google", "a")?.id).toBe("a");
  });

  test("the preview has something on two days", () => expect(byDay("2026-12-19", sample("2026-12-19").entries)).toHaveLength(2));
});
