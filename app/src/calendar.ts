import type { Block } from "./engine/wire";

export const STATES = ["passed", "failed", "enrolled", "planned", "unplaced"] as const;
export type CourseState = (typeof STATES)[number];

/** A dated item. `kind` may be one this build has no name for; it is drawn all the same. */
export type Entry = { id: number; kind: string; title: string; day: string; until: string; at: string; note: string; unconfirmed: boolean; source: string };
export type Course = {
  key: string;
  code: string;
  name: string;
  ects: number;
  state: CourseState;
  period: "" | "january" | "june";
  grade: string;
  tries: number;
  unconfirmed: boolean;
  note: string;
  warning: string;
};
export type Term = { key: string; name: string; number: number; first: string; last: string; now: boolean; ects: number; courses: Course[] };
export type Totals = { total: number; passed: number; enrolled: number; planned: number; unplaced: number; optional: number; expected: number; short: number };
export type Plan = { id: number; name: string; real: boolean; degree: string; note: string; totals: Totals; terms: Term[]; loose: Course[]; owed: Course[]; optional: Course[] };
export type Calendar = { today: string; entries: Entry[]; plans: Plan[] };

type Raw = Record<string, unknown>;
const obj = (v: unknown): Raw => (v && typeof v === "object" ? (v as Raw) : {});
const arr = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);
const str = (v: unknown) => (typeof v === "string" ? v : "");
const num = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? v : 0);
const DAY = /^\d{4}-\d{2}-\d{2}$/;

function entry(v: unknown): Entry | null {
  const x = obj(v);
  if (typeof x.id !== "number" || !str(x.title) || !DAY.test(str(x.day))) return null;
  return { id: x.id, kind: str(x.kind), title: str(x.title), day: str(x.day), until: DAY.test(str(x.until)) ? str(x.until) : "", at: str(x.at), note: str(x.note), unconfirmed: x.unconfirmed === true, source: str(x.source) };
}

function course(v: unknown): Course | null {
  const x = obj(v);
  if (!str(x.key) || !str(x.name)) return null;
  return {
    key: str(x.key),
    code: str(x.code),
    name: str(x.name),
    ects: num(x.ects),
    state: (STATES as readonly string[]).includes(str(x.state)) ? (x.state as CourseState) : "unplaced",
    period: x.period === "january" || x.period === "june" ? x.period : "",
    grade: str(x.grade),
    tries: arr(x.tries).length,
    unconfirmed: x.unconfirmed === true,
    note: str(x.note),
    warning: str(x.warning),
  };
}

const courses = (v: unknown) => arr(v).map(course).filter((c): c is Course => c !== null);

function plan(v: unknown): Plan {
  const x = obj(v);
  const t = obj(x.totals);
  return {
    id: num(x.id),
    name: str(x.name),
    real: x.real === true,
    degree: str(x.degree),
    note: str(x.note),
    totals: { total: num(t.total), passed: num(t.passed), enrolled: num(t.enrolled), planned: num(t.planned), unplaced: num(t.unplaced), optional: num(t.optional), expected: num(t.expected), short: num(t.short) },
    terms: arr(x.terms)
      .map(obj)
      .filter((y) => str(y.key) && str(y.name))
      .map((y) => ({ key: str(y.key), name: str(y.name), number: num(y.number), first: str(y.first), last: str(y.last), now: y.now === true, ects: num(y.ects), courses: courses(y.courses) })),
    loose: courses(x.loose),
    owed: courses(x.owed),
    optional: courses(x.optional),
  };
}

export function readCalendar(blocks: Block[] | null): Calendar | null {
  const b = blocks?.find((x) => x && x.kind === "calendar") as Raw | undefined;
  if (!b) return null;
  return { today: str(b.today), entries: arr(b.entries).map(entry).filter((e): e is Entry => e !== null), plans: arr(obj(b.study).plans).map(plan) };
}

/** The plan picked, or the real one when that what-if is gone. */
export const planOf = (c: Calendar, id: number): Plan | null => c.plans.find((p) => p.id === id) ?? c.plans.find((p) => p.real) ?? null;

/** The calendar on the day it is, for one that was read on an earlier day. */
export const asOf = (c: Calendar, day: string): Calendar => (day > c.today ? { ...c, today: day } : c);

/** What has not ended yet, soonest first. */
export const coming = (c: Calendar): Entry[] => c.entries.filter((e) => (e.until || e.day) >= c.today);

export const within = (c: Calendar, t: Term): Entry[] => c.entries.filter((e) => !e.source && e.day >= t.first && e.day <= t.last);

export type Part = { state: "passed" | "enrolled" | "planned"; share: number };

/** The degree as a bar: the share each state fills, never more than the whole of it. */
export function bar(t: Totals): Part[] {
  const full = Math.max(t.total, t.expected);
  if (full <= 0) return [];
  return (["passed", "enrolled", "planned"] as const).filter((s) => t[s] > 0).map((state) => ({ state, share: t[state] / full }));
}

/** "10 Dec", with the year only when it is not this one, and "28 Sep to 3 Oct" over several days. */
export function dayText(e: Pick<Entry, "day" | "until" | "at">, today: string, months: readonly string[]): string {
  const year = (d: string) => d.slice(0, 4);
  const one = (d: string, bare = year(d) === year(today)) => `${Number(d.slice(8))} ${months[Number(d.slice(5, 7)) - 1] ?? ""}${bare ? "" : ` ${year(d)}`}`;
  const shared = !!e.until && year(e.day) === year(e.until);
  return [e.until ? `${one(e.day, shared || undefined)} to ${one(e.until)}` : one(e.day), e.at].filter(Boolean).join(", ");
}
