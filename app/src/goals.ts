import type { Key } from "./meals";
import { KEYS } from "./meals";

/** Everything with a daily target: the calories and each nutrient. */
/** Creatine is only counted, it has no target. */
export type GoalKey = "kcal" | Exclude<Key, "creatine_g">;
const GOAL_KEYS: readonly GoalKey[] = ["kcal", ...KEYS.filter((k): k is Exclude<Key, "creatine_g"> => k !== "creatine_g")];

/** A floor is reached, a ceiling stayed under, a range landed in. `by` is who decided it: him, or how the hub worked it out. */
export type Goal = {
  key: GoalKey; kind: "floor" | "ceiling" | "range"; unit: string; main: boolean;
  low: number | null; high: number | null; by: string; suggested: { low: number | null; high: number | null };
  why: string; source: { name: string; url: string } | null;
};
/** How one value stands, judged by the hub. `open` and `room` are a running day's, never a verdict. */
export type Stand = "hit" | "over" | "short" | "open" | "room" | "unknown";
export type Mark = { state: Stand; by: number | null };
export type Marks = Partial<Record<GoalKey, Mark>>;
/** What matters most; `key` is null when nothing is off. */
export type Focus = Mark & { key: GoalKey | null };

export type Energy = { days: number; eaten: number; burned: number; balance: number };
export type Average = {
  days: number;
  values: Partial<Record<GoalKey, { value: number; over: number; short: boolean }>>;
  marks: Marks;
  hits: Partial<Record<GoalKey, { hit: number; of: number }>>;
  energy: Energy | null;
  focus: Focus | null;
};

export type Measure = { value: number; ts: number; change: number | null; since: number | null };
export type Takes = { n: number; unit: "week" | "month" | "year" };
/** The finished days of the last weeks and what their average suggests; kilos are negative while he loses. */
export type Pace = {
  window: number; days: number; incomplete: number; rough: boolean; balance: number | null; kgWeek: number | null;
  goal: { kg: number; left: number; takes: Takes | null } | null; weight: Measure | null; waist: Measure | null;
};

export type TopFood = { name: string; amount: number; share: number; times: number };
export type GoalDetail = { goal: Goal; foods: TopFood[]; total: number };

type Loose = Record<string, unknown>;
const obj = (v: unknown): Loose | null => (v && typeof v === "object" && !Array.isArray(v) ? (v as Loose) : null);
const arr = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);
const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const text = (v: unknown) => (typeof v === "string" ? v : "");
const known = <T>(x: T | null): x is T => x !== null;
const keyOf = (v: unknown): GoalKey | null => GOAL_KEYS.find((k) => k === v) ?? null;

function readGoal(v: unknown): Goal | null {
  const o = obj(v);
  const key = keyOf(o?.key);
  const kind = (["floor", "ceiling", "range"] as const).find((k) => k === o?.kind);
  if (!o || !key || !kind) return null;
  const low = num(o.low);
  const high = num(o.high);
  if ((kind !== "ceiling" && low === null) || (kind !== "floor" && high === null)) return null;
  const s = obj(o.suggested);
  const from = obj(o.source);
  return {
    key, kind, unit: text(o.unit), main: o.main === true, low, high, by: text(o.by), suggested: { low: num(s?.low), high: num(s?.high) },
    why: text(o.why), source: from && /^https:/.test(text(from.url)) ? { name: text(from.name), url: text(from.url) } : null,
  };
}

export const readGoals = (v: unknown): Goal[] => arr(v).map(readGoal).filter(known);

const STANDS: readonly Stand[] = ["hit", "over", "short", "open", "room", "unknown"];
function readMark(v: unknown): Mark | null {
  const o = obj(v);
  return o ? { state: STANDS.find((s) => s === o.state) ?? "unknown", by: num(o.by) } : null;
}

function perKey<T>(v: unknown, read: (x: unknown) => T | null): Partial<Record<GoalKey, T>> {
  const o = obj(v) ?? {};
  return Object.fromEntries(GOAL_KEYS.map((k) => [k, read(o[k])] as const).filter(([, x]) => x !== null)) as Partial<Record<GoalKey, T>>;
}
export const readMarks = (v: unknown): Marks => perKey(v, readMark);

export function readFocus(v: unknown): Focus | null {
  const mark = readMark(v);
  if (!mark) return null;
  const key = keyOf(obj(v)?.key);
  return key || mark.state === "hit" ? { ...mark, key } : null;
}

function readEnergy(v: unknown): Energy | null {
  const o = obj(v);
  const [days, eaten, burned, balance] = [num(o?.days), num(o?.eaten), num(o?.burned), num(o?.balance)];
  return days && eaten !== null && burned !== null && balance !== null ? { days, eaten, burned, balance } : null;
}

export function readAverage(v: unknown): Average | null {
  const o = obj(v);
  if (!o) return null;
  return {
    days: num(o.days) ?? 0,
    values: perKey(o.values, (x) => {
      const one = obj(x);
      const value = num(one?.value);
      return value === null ? null : { value, over: num(one?.over) ?? 0, short: one?.short === true };
    }),
    marks: readMarks(o.marks),
    hits: perKey(o.hits, (x) => {
      const one = obj(x);
      return one ? { hit: num(one.hit) ?? 0, of: num(one.of) ?? 0 } : null;
    }),
    energy: readEnergy(o.energy),
    focus: readFocus(o.focus),
  };
}

function readMeasure(v: unknown): Measure | null {
  const o = obj(v);
  const value = num(o?.value);
  return value === null ? null : { value, ts: num(o?.ts) ?? 0, change: num(o?.change), since: num(o?.since) };
}

export function readPace(v: unknown): Pace | null {
  const o = obj(v);
  if (!o) return null;
  const g = obj(o.goal);
  const kg = num(g?.kg);
  const t = obj(g?.takes);
  const n = num(t?.n);
  const unit = (["week", "month", "year"] as const).find((u) => u === t?.unit);
  return {
    window: num(o.window) ?? 28, days: num(o.days) ?? 0, incomplete: num(o.incomplete) ?? 0, rough: o.rough !== false,
    balance: num(o.balance), kgWeek: num(o.kg_week),
    goal: kg ? { kg, left: num(g?.left) ?? kg, takes: n !== null && unit ? { n, unit } : null } : null,
    weight: readMeasure(o.weight), waist: readMeasure(o.waist),
  };
}

export function readGoalDetail(v: unknown): GoalDetail | null {
  const o = obj(v);
  const goal = readGoal(o?.goal);
  if (!o || !goal) return null;
  const foods = arr(o.foods).map(obj).filter(known).filter((f) => text(f.name) && num(f.amount) !== null);
  return { goal, total: num(o.total) ?? 0, foods: foods.map((f) => ({ name: text(f.name), amount: num(f.amount) ?? 0, share: num(f.share) ?? 0, times: num(f.times) ?? 1 })) };
}

/** A value that fills this much of a target's line stands on its upper end, so every target sits in one place. */
export const FULL = 0.8;
/** Where a value, and the ends of its target, stand on a line from 0 to 1. */
export function lineOfGoal(goal: Pick<Goal, "low" | "high">, value: number): { value: number; low: number | null; high: number | null } {
  const end = goal.high ?? goal.low ?? 1;
  const at = (n: number) => Math.max(0, Math.min(1, (n / end) * FULL));
  return { value: at(value), low: goal.low === null ? null : at(goal.low), high: goal.high === null ? null : at(goal.high) };
}

/** What he typed as a number, null when it is not one. A comma is a decimal one, unless three digits follow it. */
export function typed(s: string): number | null {
  const n = Number(/^\d{1,3},\d{3}$/.test(s.trim()) ? s.replace(",", "") : s.trim().replace(",", "."));
  return s.trim() && Number.isFinite(n) && n > 0 ? n : null;
}

export const targetAct = (key: GoalKey, low: number | null, high: number | null) => ({ module: "meals", action: "target", args: { key, low, high } });
export type Body = { waist: string; weight: string; goal: string };
/** Only what he changed goes, an emptied field as one to take away. */
export const bodyAct = (was: Body, now: Body) => ({
  module: "meals", action: "body",
  args: Object.fromEntries((["waist", "weight", "goal"] as const).filter((k) => was[k].trim() !== now[k].trim()).map((k) => [k, now[k].trim()])),
});
/** An emptied field or a number; anything else cannot be saved. */
export const fine = (s: string) => !s.trim() || typed(s) !== null;

