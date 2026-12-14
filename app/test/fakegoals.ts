/** The targets, marks, average and pace the hub works out for the Meals room, over the made-up days. */
import { addDays } from "../src/periods";

type Numbers = Record<string, number>;
type Bound = number | null;
export type FakeDay = { day: string; state: string; kcal: number | null; entries: number; without_kcal: number; nutrients: Numbers; have: Numbers; burned: { kcal: number; until: number; state: string } | null; balance: number | null };
type Goal = { key: string; kind: "floor" | "ceiling" | "range"; unit: string; main: boolean; low: Bound; high: Bound; by: string; suggested: { low: Bound; high: Bound }; why: string; source: { name: string; url: string } };
type Mark = { state: string; by: number | null };
export type FakeBody = { waist: { value: number; ts: number }[]; weight: { value: number; ts: number }[]; goal: number | null };
export type FakeTargets = Record<string, { low: Bound; high: Bound }>;

const NNR = { name: "Nordic Nutrition Recommendations 2023", url: "https://doi.org/10.6027/nord2023-003" };
const WHO = { name: "WHO, Healthy diet", url: "https://www.who.int/news-room/fact-sheets/detail/healthy-diet" };
const EU = { name: "EU food label reference intakes", url: "https://eur-lex.europa.eu/eli/reg/2011/1169/oj" };
const CUT = { name: "Murphy and Koehler, 2022", url: "https://doi.org/10.1111/sms.14075" };
const MUSCLE = { name: "Morton et al., 2018", url: "https://doi.org/10.1136/bjsports-2017-097608" };

const ALL: [string, Goal["kind"], string, Bound, Bound, string, Goal["source"]][] = [
  ["kcal", "range", "kcal", 1650, 1950, "You burn about 2,150 kcal a day. Eating 200 to 500 kcal less loses fat and still lets muscle grow.", CUT],
  ["protein_g", "floor", "g", 120, null, "120 g is a fair start for building muscle while you lose fat. Once you add your weight, it becomes 1.6 g a kilo.", MUSCLE],
  ["carbs_g", "range", "g", 205, 270, "45 to 60% of your calories, to fuel your training.", NNR],
  ["fat_g", "range", "g", 50, 80, "25 to 40% of your calories. Your body needs some, but fat has the most calories per gram.", NNR],
  ["fibre_g", "floor", "g", 35, null, "35 g a day is recommended for men. It keeps you full on fewer calories.", NNR],
  ["sugar_g", "ceiling", "g", null, 80, "This counts all sugar, including fruit and milk. It follows the reference on food labels, scaled to your calories.", EU],
  ["salt_g", "ceiling", "g", null, 5, "Under 5 g a day helps keep blood pressure down.", WHO],
  ["saturated_fat_g", "ceiling", "g", null, 20, "Under 10% of your calories is better for your heart.", NNR],
  ["potassium_mg", "floor", "mg", 3500, null, "3,500 mg a day is recommended for adults. It helps counter the effect of salt on blood pressure.", NNR],
  ["calcium_mg", "floor", "mg", 950, null, "950 mg a day is recommended for adults. Your bones need it.", NNR],
  ["iron_mg", "floor", "mg", 9, null, "9 mg a day is recommended for men. Your blood needs it to carry oxygen.", NNR],
  ["vitamin_c_mg", "floor", "mg", 110, null, "110 mg a day is recommended for men. It also helps your body absorb iron.", NNR],
];
const MAIN = 7;
const PRIORITY = ["protein_g", "fibre_g", "kcal", "salt_g", "sugar_g", "carbs_g", "fat_g"];
const shown = (n: number) => (n < 10 ? Math.round(n * 10) / 10 : Math.round(n));
const mean = (all: number[]) => all.reduce((a, b) => a + b, 0) / all.length;

export const fakeGoals = (his: FakeTargets): Goal[] =>
  ALL.map(([key, kind, unit, low, high, why, source], i) => ({ key, kind, unit, main: i < MAIN, ...(his[key] ?? { low, high }), by: his[key] ? "him" : "guide", suggested: { low, high }, why, source }));

function judge(g: Goal, value: number | null, running: boolean, short: boolean): Mark {
  if (value === null) return { state: "unknown", by: null };
  const v = shown(value);
  if (g.high !== null && v > g.high) return { state: "over", by: shown(v - g.high) };
  if (g.low !== null && v >= g.low && (g.high === null || !short)) return { state: "hit", by: null };
  if (short && !running) return { state: "unknown", by: null };
  if (g.low !== null && v < g.low) return { state: running ? "open" : "short", by: shown(g.low - v) };
  if (g.low === null && running) return { state: "room", by: shown((g.high ?? 0) - v) };
  return { state: "hit", by: null };
}

function valueOf(d: FakeDay, key: string): [number | null, boolean] {
  if (d.state === "running" && !d.entries) return [0, false];
  return key === "kcal" ? [d.kcal, d.without_kcal > 0] : [d.nutrients[key] ?? null, (d.have[key] ?? 0) < d.entries];
}

export const fakeMarks = (d: FakeDay, goals: Goal[]): Record<string, Mark> =>
  d.state === "running" || d.state === "whole" ? Object.fromEntries(goals.map((g) => { const [v, short] = valueOf(d, g.key); return [g.key, judge(g, v, d.state === "running", short)]; })) : {};

export function fakeFocus(marks: Record<string, Mark>, goals: Goal[], running = false) {
  let off = PRIORITY.flatMap((key) => {
    const m = marks[key];
    const g = goals.find((x) => x.key === key)!;
    return m && ["over", "short", "open"].includes(m.state) ? [{ share: (m.by ?? 0) / ((m.state === "over" ? g.high : g.low) ?? 1), key, ...m }] : [];
  });
  if (!off.length && goals.some((g) => g.main && (marks[g.key]?.state ?? "unknown") === "unknown")) return null;
  if (!off.length) return { key: null, state: "hit", by: null };
  const over = off.filter((o) => o.state === "over");
  const protein = off.filter((o) => o.key === "protein_g" && o.share >= 0.25);
  if (running) off = over.length ? over : protein.length ? protein : off;
  const { share: _, ...most } = off.reduce((a, b) => (b.share > a.share ? b : a));
  return most;
}

function energy(days: FakeDay[]) {
  const full = days.filter((d) => d.state === "whole" && d.balance !== null);
  if (!full.length) return null;
  const eaten = Math.round(mean(full.map((d) => d.kcal ?? 0)));
  const burned = Math.round(mean(full.map((d) => d.burned?.kcal ?? 0)));
  return { days: full.length, eaten, burned, balance: eaten - burned };
}

export function fakeAverage(days: FakeDay[], goals: Goal[]) {
  const whole = days.filter((d) => d.state === "whole");
  const values: Record<string, unknown> = {};
  const marks: Record<string, Mark> = {};
  const hits: Record<string, unknown> = {};
  for (const g of goals) {
    const found = whole.map((d) => valueOf(d, g.key)).filter((x): x is [number, boolean] => x[0] !== null);
    if (!found.length) continue;
    const short = found.some((x) => x[1]);
    const value = shown(mean(found.map((x) => x[0])));
    values[g.key] = { value, over: found.length, short };
    marks[g.key] = judge(g, value, false, short);
    const known = found.map(([v, s]) => judge(g, v, false, s).state).filter((s) => s !== "unknown");
    hits[g.key] = { hit: known.filter((s) => s === "hit").length, of: known.length };
  }
  return { days: whole.length, values, marks, hits, energy: energy(days), focus: fakeFocus(marks, goals) };
}

export function fakePace(days: FakeDay[], today: string, first: string | null, body: FakeBody) {
  const last = days.filter((d) => d.day >= addDays(today, -28) && d.day < today && first !== null && d.day >= first);
  const e = energy(last);
  const week = e ? Math.round(((e.balance * 7) / 7700) * 10) / 10 || 0 : null;
  const measure = (all: FakeBody["waist"]) => {
    const now = all.at(-1);
    return now ? { ...now, change: all.length > 1 ? Math.round((now.value - all[0].value) * 10) / 10 : null, since: all.length > 1 ? all[0].ts : null } : null;
  };
  const weeks = body.goal && week && week < 0 ? Math.max(1, Math.round(body.goal / -week)) : null;
  const takes = weeks === null ? null : weeks <= 12 ? { n: weeks, unit: "week" } : { n: Math.round(weeks / 4.35), unit: "month" };
  return {
    days: 0, eaten: null, burned: null, balance: null, ...e, window: 28, incomplete: last.length - (e?.days ?? 0), rough: (e?.days ?? 0) < 14, kcal_per_kg: 7700, kg_week: week,
    goal: body.goal ? { kg: body.goal, left: body.goal, takes } : null, weight: measure(body.weight), waist: measure(body.waist),
  };
}

export function fakeFoods(key: string, meals: { what: string; kcal: number | null; nutrients: Numbers | null }[]) {
  const found = new Map<string, { name: string; amount: number; times: number }>();
  for (const m of meals) {
    const n = key === "kcal" ? m.kcal : (m.nutrients?.[key] ?? null);
    if (!n) continue;
    const one = found.get(m.what) ?? { name: m.what, amount: 0, times: 0 };
    found.set(m.what, { ...one, amount: one.amount + n, times: one.times + 1 });
  }
  const all = [...found.values()].sort((a, b) => b.amount - a.amount);
  const total = all.reduce((n, f) => n + f.amount, 0);
  return { foods: all.slice(0, 5).map((f) => ({ ...f, amount: shown(f.amount), share: f.amount / total })), total: shown(total) };
}
