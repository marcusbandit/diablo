import type { Effort } from "./workout";
import { addDays, daysBetween, isDay, weekdayOf } from "./periods";

export const GROUPS = ["push", "pull", "legs", "core", "cardio", "other"] as const;
export type GroupName = (typeof GROUPS)[number];

export type WeightKind = "total" | "added" | "assisted";
const KINDS: readonly WeightKind[] = ["total", "added", "assisted"];
/** One exercise on one day: its sets in reps, or seconds when timed, and the kilos behind each set when he used any. */
export type Move = { id: string; name: string; group: GroupName; timed: boolean; sets: number[]; kg: (number | null)[]; kinds: (WeightKind | null)[] };
export type Training = { what: string; minutes: number; effort: Effort | null };
export type WorkoutDay = { day: string; moves: Move[]; trainings: Training[] };
export type WorkoutHistory = { today: string; first: string | null; days: WorkoutDay[] };

type Loose = Record<string, unknown>;
const obj = (v: unknown): Loose | null => (v && typeof v === "object" && !Array.isArray(v) ? (v as Loose) : null);
const arr = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);
const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);

function readMove(v: unknown): Move | null {
  const o = obj(v);
  if (!o || typeof o.id !== "string" || !o.id) return null;
  const sets = arr(o.sets).map(num).filter((n): n is number => n !== null && n > 0);
  if (!sets.length) return null;
  const kg = arr(o.kg).map(num);
  const kinds = arr(o.kinds).map((k) => KINDS.find((x) => x === k) ?? null);
  const group = GROUPS.find((g) => g === o.group) ?? "other";
  return { id: o.id, name: typeof o.name === "string" && o.name ? o.name : o.id, group, timed: o.timed === true, sets, kg: sets.map((_, i) => kg[i] ?? null), kinds: sets.map((_, i) => (kg[i] ? (kinds[i] ?? "total") : null)) };
}

function readTraining(v: unknown): Training | null {
  const o = obj(v);
  const minutes = num(o?.minutes);
  if (!o || minutes === null || minutes <= 0) return null;
  const effort = (["easy", "normal", "hard"] as const).find((e) => e === o.effort) ?? null;
  return { what: typeof o.what === "string" ? o.what : "", minutes, effort };
}

const known = <T>(x: T | null): x is T => x !== null;

export function readWorkoutHistory(v: unknown): WorkoutHistory | null {
  const o = obj(v);
  if (!o || !isDay(o.today) || !Array.isArray(o.days)) return null;
  const days = o.days.map(obj).filter((d): d is Loose => d !== null && isDay(d.day));
  return {
    today: o.today,
    first: isDay(o.first) ? o.first : null,
    days: days.map((d) => ({ day: d.day as string, moves: arr(d.moves).map(readMove).filter(known), trainings: arr(d.trainings).map(readTraining).filter(known) })),
  };
}

export type Counts = Record<GroupName, number>;
export const none = (): Counts => ({ push: 0, pull: 0, legs: 0, core: 0, cardio: 0, other: 0 });

export function setsByGroup(days: readonly WorkoutDay[]): Counts {
  const out = none();
  for (const d of days) for (const m of d.moves) out[m.group] += m.sets.length;
  return out;
}

export const total = (c: Counts) => GROUPS.reduce((n, g) => n + c[g], 0);
export const trained = (d: WorkoutDay) => d.moves.length > 0 || d.trainings.length > 0;
export const minutesOf = (days: readonly WorkoutDay[]) => days.reduce((n, d) => n + d.trainings.reduce((m, t) => m + t.minutes, 0), 0);
/** Reps of the moves counted in reps; a hold's seconds are another unit and stay out. */
export const repsOf = (days: readonly WorkoutDay[]) => days.reduce((n, d) => n + d.moves.reduce((m, x) => (x.timed || x.group === "other" ? m : m + x.sets.reduce((a, b) => a + b, 0)), 0), 0);

/** Every exercise in these days, the one on most days first. */
export function exercisesIn(days: readonly WorkoutDay[]): { id: string; name: string; group: GroupName; timed: boolean; days: number }[] {
  const out = new Map<string, { id: string; name: string; group: GroupName; timed: boolean; days: number; last: string }>();
  for (const d of days)
    for (const m of d.moves) {
      const had = out.get(m.id);
      if (had) (had.days += 1), (had.last = d.day);
      else out.set(m.id, { id: m.id, name: m.name, group: m.group, timed: m.timed, days: 1, last: d.day });
    }
  return [...out.values()].sort((a, b) => b.days - a.days || (a.last < b.last ? 1 : -1)).map(({ last: _, ...e }) => e);
}

export type Point = { day: string; best: number; total: number; kg: number | null; kind: WeightKind | null };

/** How much a set's weight made it harder: an assisted one counts under none at all. */
const load = (m: Move, i: number) => (m.kinds[i] === "assisted" ? -(m.kg[i] ?? 0) : (m.kg[i] ?? 0));

/**
 * One exercise over time: its best set and everything it added up to, on each day he did it. The best
 * is one set he did, its weight its own: the most reps, the heavier of two alike, and an assisted set
 * only on a day without any other.
 */
export function progress(days: readonly WorkoutDay[], id: string): Point[] {
  return days.flatMap((d) => {
    const m = d.moves.find((x) => x.id === id);
    if (!m) return [];
    const all = m.sets.map((_, i) => i);
    const own = all.filter((i) => m.kinds[i] !== "assisted");
    const top = (own.length ? own : all).reduce((a, b) => (m.sets[b] > m.sets[a] || (m.sets[b] === m.sets[a] && load(m, b) > load(m, a)) ? b : a));
    return [{ day: d.day, best: m.sets[top], total: m.sets.reduce((a, b) => a + b, 0), kg: m.kg[top], kind: m.kinds[top] }];
  });
}

/** Sets a week for the weeks from `since` to `until`, Monday first. `from` is the Monday; a week before the log began is null. */
export function weekly(history: WorkoutHistory, since: string, until: string): { from: string; counts: Counts | null }[] {
  const monday = addDays(since, -weekdayOf(since));
  const n = Math.floor(daysBetween(monday, until) / 7) + 1;
  return Array.from({ length: n }, (_, i) => {
    const from = addDays(monday, i * 7);
    const last = addDays(from, 6);
    if (!history.first || last < history.first) return { from, counts: null };
    return { from, counts: setsByGroup(history.days.filter((d) => d.day >= from && d.day <= last)) };
  });
}
