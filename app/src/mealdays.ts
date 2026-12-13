import type { Amounts, Key, Meal } from "./meals";
import { amounts, readMealList } from "./meals";
import { isDay, mean } from "./periods";

/** `part` covers only some of a finished day; `running` is today, still counting. */
export type Burned = { kcal: number; until: number; state: "whole" | "running" | "part" };
/** One day of the food log. `kcal` is null with nothing logged or nothing estimated: no data, never zero eaten. */
export type MealDay = {
  day: string;
  state: "none" | "running" | "part" | "whole";
  kcal: number | null;
  entries: number;
  /** Entries whose calories nobody could estimate. */
  without_kcal: number;
  nutrients: Amounts;
  /** How many entries carry each nutrient. */
  have: Amounts;
  burned: Burned | null;
  /** Eaten minus burned; null unless both sides cover the same time. */
  balance: number | null;
};
export type MealHistory = { today: string; first: string | null; targets: Partial<Record<Key | "kcal", number>>; days: MealDay[]; detail: { day: string; meals: Meal[] } | null };

type Loose = Record<string, unknown>;
const obj = (v: unknown): Loose | null => (v && typeof v === "object" && !Array.isArray(v) ? (v as Loose) : null);
const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const one = <T extends string>(v: unknown, of: readonly T[], other: T): T => (of.includes(v as T) ? (v as T) : other);

function readBurned(v: unknown): Burned | null {
  const o = obj(v);
  const kcal = num(o?.kcal);
  return o && kcal !== null && kcal > 0 ? { kcal, until: num(o.until) ?? 0, state: one(o.state, ["whole", "running", "part"], "part") } : null;
}

function readDay(v: unknown): MealDay | null {
  const o = obj(v);
  if (!o || !isDay(o.day)) return null;
  return {
    day: o.day,
    state: one(o.state, ["none", "running", "part", "whole"], "part"),
    kcal: num(o.kcal),
    entries: num(o.entries) ?? 0,
    without_kcal: num(o.without_kcal) ?? 0,
    nutrients: amounts(o.nutrients) ?? {},
    have: amounts(o.have) ?? {},
    burned: readBurned(o.burned),
    balance: num(o.balance),
  };
}

export function readMealHistory(v: unknown): MealHistory | null {
  const o = obj(v);
  if (!o || !isDay(o.today) || !Array.isArray(o.days)) return null;
  const targets = obj(o.targets) ?? {};
  const kcal = num(targets.kcal);
  const detail = obj(o.detail);
  return {
    today: o.today,
    first: isDay(o.first) ? o.first : null,
    targets: { ...amounts(targets), ...(kcal ? { kcal } : null) },
    days: o.days.map(readDay).filter((d): d is MealDay => d !== null),
    detail: detail && isDay(detail.day) ? { day: detail.day, meals: readMealList(detail.meals) } : null,
  };
}

/** A day that can stand in an average: finished, and nothing known to be missing from its log. */
export const counts = (d: MealDay) => d.state === "whole";

export const kcalMean = (days: MealDay[]) => mean(days.map((d) => (counts(d) ? d.kcal : null)));
export const burnedMean = (days: MealDay[]) => mean(days.map((d) => (d.burned?.state === "whole" ? d.burned.kcal : null)));

/** The mean of the finished days' balances, today left out. */
export const balanceMean = (days: MealDay[]) => mean(days.map((d) => (counts(d) ? d.balance : null)));

/** A nutrient a day. Days where no entry has it are left out; `short` is set when some entry on a counted day lacks it, so the true mean is higher. */
export function nutrientMean(days: MealDay[], key: Key): { value: number; over: number; short: boolean } | null {
  const used = days.filter((d) => counts(d) && d.nutrients[key] !== undefined);
  const found = mean(used.map((d) => d.nutrients[key]));
  return found && { ...found, short: used.some((d) => lacking(d, key) > 0) };
}

/** Entries on this day without the nutrient. */
export const lacking = (d: MealDay, key: Key) => Math.max(0, d.entries - (d.have[key] ?? 0));
