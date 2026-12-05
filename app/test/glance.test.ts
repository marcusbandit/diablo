import { describe, expect, test } from "bun:test";

import type { Reminder, Trip } from "../src/engine/wire";
import { countdown, nextLeg, shopping, ticksBySecond, upcoming, work } from "../src/glance";
import { stack } from "../src/tasks";
import { flightBlock, task } from "./fakehub";

const NOW = Date.parse("2026-12-05T12:00:00Z") / 1000;
const reminder = (id: number, text: string, due: string | null, repeats = "once"): Reminder => ({ id, text, repeats, next_due_utc: due });

describe("reminders at a glance", () => {
  test("only those still to come, soonest first", () => {
    const rows = [
      reminder(1, "Later", "2026-12-06T09:00:00Z", "daily"),
      reminder(2, "Soon", "2026-12-05T12:30:00Z"),
      reminder(3, "Gone", "2026-12-05T11:00:00Z"),
      reminder(4, "No time", null),
      reminder(5, "  ", "2026-12-05T13:00:00Z"),
    ];
    expect(upcoming(rows, NOW).map((r) => [r.id, r.text, r.repeats])).toEqual([
      ["2", "Soon", ""],
      ["1", "Later", "daily"],
    ]);
  });

  test("the countdown is as exact as it matters", () => {
    expect(countdown(NOW + 40, NOW)).toBe("40 s");
    expect(countdown(NOW + 12 * 60 + 5, NOW)).toBe("12 min 5 s");
    expect(countdown(NOW + 5 * 3600 + 12 * 60 + 30, NOW)).toBe("5 h 12 min");
    expect(countdown(NOW + 5 * 3600, NOW)).toBe("5 h");
    expect(countdown(NOW + 2 * 86400 + 4 * 3600 + 59, NOW)).toBe("2 d 4 h");
    expect(countdown(NOW + 3 * 86400, NOW)).toBe("3 d");
    expect(countdown(NOW - 10, NOW)).toBe("0 s");
  });

  test("the clock ticks by the second only in the last hour", () => {
    expect(ticksBySecond(NOW + 3599, NOW)).toBe(true);
    expect(ticksBySecond(NOW + 3600, NOW)).toBe(false);
  });
});

describe("the grocery list at a glance", () => {
  test("the count, the first three and how many more", () => {
    const need = ["Oat milk", "Rye bread", "Apples", "Lentils", "Carrots"].map((name, i) => ({ id: i + 1, name }));
    expect(shopping({ need, got: [], home: [], often: [] })).toEqual({ count: 5, top: ["Oat milk", "Rye bread", "Apples"], more: 2 });
    expect(shopping({ need: [], got: [{ id: 9, name: "Ticked" }], home: [], often: [] })).toEqual({ count: 0, top: [], more: 0 });
  });
});

describe("work at a glance", () => {
  test("what waits on him comes first, then what runs", () => {
    const s = stack(
      [
        { ...task("run", "working"), updated_at: 50 },
        { ...task("wait", "waiting"), updated_at: 10 },
        { ...task("queue", "queued"), updated_at: 60 },
        { ...task("more", "working"), updated_at: 40 },
        { ...task("done", "done"), finished_at: NOW - 60 },
      ],
      NOW,
    );
    const w = work(s);
    expect(w.cards.map((t) => t.id)).toEqual(["wait", "run", "more"]);
    expect(w.more).toBe(1);
  });
});

describe("the next trip", () => {
  const trip = (leg: number): Trip => ({ flight: flightBlock(), message: 7, section: "diablo", leg, departs: NOW + 86400 });

  test("draws the leg the hub named", () => {
    expect(nextLeg(trip(1))?.leg.flight).toBe("EX 1235");
    expect(nextLeg(trip(0))?.leg.status).toBe("cancelled");
    expect(nextLeg(trip(0))?.flight.booking).toBe("ABC123");
  });

  test("falls back to the first leg and draws nothing without legs", () => {
    expect(nextLeg(trip(9))?.leg.flight).toBe("EX 1234");
    expect(nextLeg({ ...trip(0), flight: { kind: "flight", legs: [] } })).toBeNull();
    expect(nextLeg(null)).toBeNull();
  });
});
