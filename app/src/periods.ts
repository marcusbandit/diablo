import { S } from "./strings";

/** How much time a page of history shows at once. */
export type Span = "day" | "week" | "month";
export const SPANS: readonly Span[] = ["day", "week", "month"];

const DAY_MS = 86_400_000;

/** Days are the hub's ISO dates, counted in UTC here so a clock change never makes a day 23 hours long. */
const at = (day: string) => Date.parse(`${day}T00:00:00Z`);
const iso = (ms: number) => new Date(ms).toISOString().slice(0, 10);

export const isDay = (v: unknown): v is string => typeof v === "string" && /^\d{4}-\d{2}-\d{2}$/.test(v) && !Number.isNaN(at(v)) && iso(at(v)) === v;
export const addDays = (day: string, n: number) => iso(at(day) + n * DAY_MS);
export const daysBetween = (from: string, to: string) => Math.round((at(to) - at(from)) / DAY_MS);
/** 0 is Monday. */
export const weekdayOf = (day: string) => (new Date(at(day)).getUTCDay() + 6) % 7;
export const dateOf = (day: string) => Number(day.slice(8));

export type Range = { since: string; until: string };
export type View = { span: Span; day: string };

/** The day, the week from Monday to Sunday, or the calendar month that holds `day`. With `ending`, weeks are seven days up to it instead. */
export function rangeOf(span: Span, day: string, ending?: string): Range {
  if (span === "day") return { since: day, until: day };
  if (span === "week" && ending) {
    const until = addDays(ending, -7 * Math.floor(daysBetween(day, ending) / 7));
    return { since: addDays(until, -6), until };
  }
  if (span === "week") {
    const since = addDays(day, -weekdayOf(day));
    return { since, until: addDays(since, 6) };
  }
  const since = `${day.slice(0, 7)}-01`;
  return { since, until: addDays(`${addDays(since, 31).slice(0, 7)}-01`, -1) };
}

/** The same span one step back or on, named by its first day. */
export function step(span: Span, day: string, by: 1 | -1, ending?: string): string {
  const { since, until } = rangeOf(span, day, ending);
  return by > 0 ? addDays(until, 1) : rangeOf(span, addDays(since, -1), ending).since;
}

export function daysIn(range: Range): string[] {
  return Array.from({ length: daysBetween(range.since, range.until) + 1 }, (_, i) => addDays(range.since, i));
}

/** Nothing lies before this period: the log begins in it, or is empty. Not so while `first` is still unknown. */
export const startsLog = (range: Range, first: string | null | undefined) => first === null || (first !== undefined && range.since <= first);

/** Whether an answer for `last`, given when it was the day `read`, is still all there is to show under the title of `asked`. */
export function standsFor(last: View, read: string, asked: View, today: string, rolling = false): boolean {
  if (last.span !== asked.span) return false;
  const was = rangeOf(last.span, last.day, rolling ? read : undefined);
  const now = rangeOf(asked.span, asked.day, rolling ? today : undefined);
  return was.since === now.since && was.until === now.until && (read === today || was.until < read);
}

/** The day a clock reads when days roll at `hour`, until the hub has said which day it is on. */
export function localDay(hour: number, now = Date.now()): string {
  const d = new Date(now - hour * 3_600_000);
  const two = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
}

/** The day the hub said it is on, as long as the day here is the one it was heard on. */
export const dayNow = (known: { today: string; heard: string }, local: string) => (known.heard === local ? known.today : local);

export const holds = (range: Range, day: string) => range.since <= day && day <= range.until;

const month = (day: string) => S.days.month[Number(day.slice(5, 7)) - 1];
const shortMonth = (day: string) => month(day).slice(0, 3);
const yearOf = (day: string, today: string) => (day.slice(0, 4) === today.slice(0, 4) ? "" : ` ${day.slice(0, 4)}`);

/** Today, Yesterday, else "Thu 12 March", with the year only when it is not this one. */
export function dayTitle(day: string, today: string): string {
  if (day === today) return S.days.today;
  if (day === addDays(today, -1)) return S.days.yesterday;
  return `${weekdayShort(day)} ${dateOf(day)} ${month(day)}${yearOf(day, today)}`;
}

export const weekdayShort = (day: string) => S.days.weekday[(weekdayOf(day) + 1) % 7].slice(0, 3);
export const weekdayLetter = (day: string) => S.days.weekday[(weekdayOf(day) + 1) % 7].slice(0, 1);
export const shortDate = (day: string) => `${dateOf(day)} ${shortMonth(day)}`;

export function periodTitle(span: Span, day: string, today: string, ending?: string): string {
  if (span === "day") return dayTitle(day, today);
  const { since, until } = rangeOf(span, day, ending);
  if (span === "month") return `${month(since)}${yearOf(since, today)}`;
  if (holds({ since, until }, today)) return ending ? S.periods.lastSeven : S.periods.thisWeek;
  if (!ending && holds({ since, until }, addDays(today, -7))) return S.periods.lastWeek;
  const from = since.slice(0, 7) === until.slice(0, 7) ? `${dateOf(since)}` : shortDate(since);
  return `${from} ${S.periods.to} ${shortDate(until)}${yearOf(until, today)}`;
}

/** The mean of what is known, with how many values stand behind it; null when nothing is. */
export function mean(values: readonly (number | null | undefined)[]): { value: number; over: number } | null {
  const known = values.filter((v): v is number => typeof v === "number" && Number.isFinite(v));
  return known.length ? { value: known.reduce((a, b) => a + b, 0) / known.length, over: known.length } : null;
}

/** A round top for an axis that has to hold `max`, with its step: 1, 2, 2.5 or 5 times a power of ten. */
export function scaleOf(max: number, lines = 3, whole = false): { top: number; step: number } {
  if (!(max > 0)) return { top: 1, step: 1 };
  const raw = max / lines;
  const power = 10 ** Math.floor(Math.log10(raw));
  const found = [1, 2, 2.5, 5, 10].map((k) => k * power).find((s) => s >= raw - 1e-9 && (!whole || Number.isInteger(s))) ?? 10 * power;
  const size = whole ? Math.max(1, found) : found;
  return { top: Math.ceil(max / size - 1e-9) * size, step: size };
}
