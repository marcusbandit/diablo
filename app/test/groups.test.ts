import { afterAll, describe, expect, test } from "bun:test";

import { arrange, dayTitle, firstUnread, headTime, type GroupLine } from "../src/groups";

const zone = process.env.TZ;
process.env.TZ = "Europe/Copenhagen";
afterAll(() => {
  if (zone === undefined) delete process.env.TZ;
  else process.env.TZ = zone;
});

const at = (y: number, m: number, d: number, h = 12, min = 0, s = 0) => new Date(y, m - 1, d, h, min, s).getTime() / 1000;
const noon = at(2026, 12, 9);

let id = 0;
const line = (role: string, ts: number, extra: Partial<GroupLine> = {}): GroupLine => ({ id: ++id, role, ts, persona: null, meta: null, ...extra });
const you = (ts: number, extra?: Partial<GroupLine>) => line("user", ts, extra);
const diablo = (ts: number, extra?: Partial<GroupLine>) => line("assistant", ts, { persona: "diablo", ...extra });
const milim = (ts: number) => line("assistant", ts, { persona: "milim" });
const heads = (lines: GroupLine[], unread: number | null = null) => arrange(lines, unread).map((r) => r.head);
const days = (lines: GroupLine[]) => arrange(lines).map((r) => r.day != null);
const reply = { reply_to: { id: 1, speaker: "diablo", ts: 1, source: "", excerpt: "Example" } };

describe("when a message starts a new group", () => {
  test("seven minutes after the group began, not a second earlier", () => {
    expect(heads([diablo(noon), diablo(noon + 419)])).toEqual([true, false]);
    expect(heads([diablo(noon), diablo(noon + 420)])).toEqual([true, true]);
  });

  test("the gap counts from the first message of the group, not from the one before", () => {
    expect(heads([0, 180, 360, 540, 720].map((s) => diablo(noon + s)))).toEqual([true, false, false, true, false]);
  });

  test("a message stamped before the group began counts the same way", () => {
    expect(heads([you(noon), you(noon - 419), you(noon - 420)])).toEqual([true, false, true]);
  });

  test("every change of sender, Diablo to Milim included", () => {
    expect(heads([you(noon), diablo(noon + 1), milim(noon + 2), milim(noon + 3), diablo(noon + 4), you(noon + 5)])).toEqual([true, true, true, false, true, true]);
    expect(arrange([you(noon), diablo(noon), milim(noon)]).map((r) => r.sender)).toEqual(["you", "diablo", "milim"]);
  });

  test("your lines stay together whichever of them you talked to", () => {
    expect(heads([you(noon, { persona: "diablo" }), you(noon + 5, { persona: "milim" })])).toEqual([true, false]);
  });

  test("a reply starts one, and plain messages after it join it", () => {
    expect(heads([you(noon), you(noon + 5, { meta: reply }), you(noon + 9), you(noon + 12, { meta: reply })])).toEqual([true, true, false, true]);
  });

  test("cards, files, spoken lines and unsent lines change nothing", () => {
    const card = diablo(noon + 5, { meta: { objects: [{ kind: "question", id: "q1" }] } });
    const waiting = you(noon + 25, { id: null });
    expect(heads([diablo(noon), card, you(noon + 20, { meta: { origin: { via: "voice" } } }), waiting])).toEqual([true, false, true, false]);
  });

  test("a notice has no header, notices sit together, and the next message starts again", () => {
    const rows = arrange([diablo(noon), line("system", noon + 1), line("system", noon + 2), diablo(noon + 3)]);
    expect(rows.map((r) => r.head)).toEqual([true, false, false, true]);
    expect(rows.map((r) => r.last)).toEqual([true, false, true, true]);
  });

  test("the New line breaks a group", () => {
    const lines = [diablo(noon), diablo(noon + 10), diablo(noon + 20)];
    expect(heads(lines, 1)).toEqual([true, true, false]);
    expect(arrange(lines, 1).map((r) => r.unread)).toEqual([false, true, false]);
  });

  test("older history loading in above pulls the old top into its group", () => {
    const held = [diablo(noon + 300), diablo(noon + 500)];
    expect(heads(held)).toEqual([true, false]);
    expect(heads([diablo(noon), diablo(noon + 100), ...held])).toEqual([true, false, false, true]);
    expect(days([diablo(noon), ...held])).toEqual([true, false, false]);
  });

  test("a message landing live leaves every row above it alone", () => {
    const held = [you(noon), diablo(noon + 4)];
    const before = arrange(held);
    const after = arrange([...held, diablo(noon + 8)]);
    expect(after[0]).toEqual(before[0]);
    expect(after[1]).toEqual({ ...before[1], last: false });
    expect(after[2]).toMatchObject({ head: false, last: true });
  });
});

describe("the day dividers", () => {
  test("midnight starts a new day and a new group, seconds apart", () => {
    const lines = [diablo(at(2026, 12, 8, 23, 59, 58)), diablo(at(2026, 12, 9, 0, 0, 1)), diablo(at(2026, 12, 9, 0, 0, 9))];
    expect(days(lines)).toEqual([true, true, false]);
    expect(heads(lines)).toEqual([true, true, false]);
  });

  test("the clock change keeps a day of 25 hours one day, and seven real minutes seven", () => {
    const first = at(2026, 10, 25, 0, 30);
    expect(days([diablo(first), diablo(first + 24 * 3600), diablo(first + 24.6 * 3600)])).toEqual([true, false, true]);
    const twice = Date.UTC(2026, 9, 25, 0, 58) / 1000;
    expect(heads([diablo(twice), diablo(twice + 300), diablo(twice + 3600)])).toEqual([true, false, true]);
    const spring = Date.UTC(2026, 2, 29, 0, 58) / 1000;
    expect(heads([diablo(spring), diablo(spring + 300)])).toEqual([true, false]);
  });

  test("a line written offline yesterday and sent today joins today, with its own header", () => {
    const lines = [diablo(at(2026, 12, 8, 20)), you(at(2026, 12, 9, 0, 2)), you(at(2026, 12, 8, 23, 59), { id: null }), you(at(2026, 12, 9, 0, 3))];
    expect(days(lines)).toEqual([true, true, false, false]);
    expect(heads(lines)).toEqual([true, true, true, true]);
  });

  test("a line with no time joins what is above it", () => {
    expect(days([diablo(noon), diablo(0), diablo(noon + 60)])).toEqual([true, false, false]);
    expect(heads([diablo(noon), diablo(0), diablo(noon + 60)])).toEqual([true, false, false]);
  });

  test("the label is the whole date, today too", () => {
    expect(dayTitle(noon)).toBe("9 December 2026");
    expect(dayTitle(at(2025, 1, 3))).toBe("3 January 2025");
  });

  test("a new day and New share one row", () => {
    const rows = arrange([diablo(at(2026, 12, 8, 20)), diablo(noon)], 1);
    expect(rows[1]).toMatchObject({ day: noon, unread: true, head: true });
  });
});

describe("the time in a header", () => {
  const now = at(2026, 12, 9, 14, 30);

  test("today the time, yesterday in words, older with the date", () => {
    expect(headTime(at(2026, 12, 9, 9, 5), now)).toBe("09:05");
    expect(headTime(at(2026, 12, 8, 23, 59), now)).toBe("Yesterday at 23:59");
    expect(headTime(at(2026, 12, 7, 8, 1), now)).toBe("07/12/2026 08:01");
    expect(headTime(at(2025, 1, 3, 18, 0), now)).toBe("03/01/2025 18:00");
  });

  test("a clock a little ahead still reads as today, and no time is nothing", () => {
    expect(headTime(at(2026, 12, 10, 0, 0), at(2026, 12, 9, 23, 59))).toBe("00:00");
    expect(headTime(0, now)).toBe("");
  });

  test("yesterday holds across the clock change", () => {
    expect(headTime(at(2026, 10, 25, 0, 30), at(2026, 10, 26, 0, 10))).toBe("Yesterday at 00:30");
    expect(headTime(at(2026, 3, 28, 23, 30), at(2026, 3, 29, 23, 50))).toBe("Yesterday at 23:30");
  });
});

describe("where the New line is drawn", () => {
  test("above the first reply from its message on, never above a line of yours", () => {
    const lines = [diablo(noon, { id: 10 }), you(noon, { id: 11 }), milim(noon)].map((l, i) => ({ ...l, id: 10 + i }));
    expect(firstUnread(lines, 11)).toBe(2);
    expect(firstUnread(lines, 10)).toBe(0);
    expect(firstUnread(lines, 13)).toBeNull();
    expect(firstUnread(lines, null)).toBeNull();
  });
});
