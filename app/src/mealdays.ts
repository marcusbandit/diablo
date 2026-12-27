import { type Average, type Focus, type Goal, type GoalKey, type Marks, type Pace, readAverage, readFocus, readGoals, readMarks, readPace } from "./goals";
import type { Amounts, Key, Meal, PhotoRules } from "./meals";
import { amounts, readMealList, readPhotoRules } from "./meals";
import { isDay } from "./periods";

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
  /** Entries that were a real meal, not a snack or a drink. */
  meals: number;
  nutrients: Amounts;
  /** How many entries carry each nutrient. */
  have: Amounts;
  burned: Burned | null;
  /** Eaten minus burned; null unless both sides cover the same time. */
  balance: number | null;
  /** How the day stands against each target; empty for a day without food or plainly missing some. */
  marks: Marks;
};
/** One day's creatine, all estimates: the powder in ml and grams, what the food held, and both together. */
export type Creatine = { day: string; ml: number; doses: number; supplementG: number; foodG: number; totalG: number };
export type MealHistory = {
  today: string; first: string | null; days: MealDay[]; goals: Goal[]; pace: Pace | null; average: Average | null; photos: PhotoRules;
  detail: { day: string; meals: Meal[]; focus: Focus | null; creatine: Creatine | null } | null;
};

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
  const entries = num(o.entries) ?? 0;
  return {
    day: o.day,
    state: one(o.state, ["none", "running", "part", "whole"], "part"),
    kcal: num(o.kcal),
    entries,
    without_kcal: num(o.without_kcal) ?? 0,
    meals: num(obj(o.kinds)?.meal) ?? entries,
    nutrients: amounts(o.nutrients) ?? {},
    have: amounts(o.have) ?? {},
    burned: readBurned(o.burned),
    balance: num(o.balance),
    marks: readMarks(o.marks),
  };
}

function readCreatine(v: unknown): Creatine | null {
  const o = obj(v);
  if (!o || !isDay(o.day)) return null;
  return { day: o.day, ml: num(o.ml) ?? 0, doses: num(o.doses) ?? 0, supplementG: num(o.supplement_g) ?? 0, foodG: num(o.food_g) ?? 0, totalG: num(o.total_g) ?? 0 };
}

export function readMealHistory(v: unknown): MealHistory | null {
  const o = obj(v);
  if (!o || !isDay(o.today) || !Array.isArray(o.days)) return null;
  const detail = obj(o.detail);
  return {
    today: o.today,
    first: isDay(o.first) ? o.first : null,
    days: o.days.map(readDay).filter((d): d is MealDay => d !== null),
    goals: readGoals(o.goals),
    pace: readPace(o.pace),
    average: readAverage(o.average),
    photos: readPhotoRules(o.photos),
    detail: detail && isDay(detail.day) ? { day: detail.day, meals: readMealList(detail.meals), focus: readFocus(detail.focus), creatine: readCreatine(detail.creatine) } : null,
  };
}

/** A day that can stand in an average: finished, and nothing known to be missing from its log. */
export const counts = (d: MealDay) => d.state === "whole";

/** Entries on this day without the nutrient. */
export const lacking = (d: MealDay, key: Key) => Math.max(0, d.entries - (d.have[key] ?? 0));

/** What he had of something that day; null when nobody knows. A running day with nothing logged is zero so far. */
export function valueOn(d: MealDay, key: GoalKey): { value: number; short: boolean } | null {
  if (d.state === "running" && !d.entries) return { value: 0, short: false };
  const value = key === "kcal" ? d.kcal : (d.nutrients[key] ?? null);
  return value === null ? null : { value, short: key === "kcal" ? d.without_kcal > 0 : lacking(d, key) > 0 };
}

/** Why a finished day is left out of the averages, or null when it is not. */
export function gapIn(d: MealDay): "none" | "kcal" | "snacks" | "little" | "burned" | null {
  if (d.state === "none") return "none";
  if (d.state === "part") return d.without_kcal ? "kcal" : d.meals ? "little" : "snacks";
  return d.state === "whole" && d.burned?.state !== "whole" ? "burned" : null;
}
