/** Invented history for the Meals and Workout charts: the same made-up days on every run, today included. */
import { amounts, KEYS } from "../src/meals";
import { addDays, daysIn } from "../src/periods";
import { type FakeBody, fakeAverage, type FakeDay, fakeFocus, fakeGoals, fakeMarks, fakePace, type FakeTargets } from "./fakegoals";

type Nutrients = Record<string, number>;
export type FakeMeal = { id: number; day: string; hour: number; minute: number; what: string; kind: "meal" | "snack" | "drink"; kcal: number | null; nutrients: Nutrients | null };

/** A number from 0 to 1 that depends only on its seed. */
const dice = (seed: number) => {
  const x = Math.sin(seed * 127.1 + 311.7) * 43758.5453;
  return x - Math.floor(x);
};

const PLATES: [string, number, number, number, number][] = [
  ["Pasta with tomato sauce", 780, 26, 118, 20],
  ["Chicken, rice and broccoli", 720, 52, 78, 18],
  ["Lentil soup with bread", 610, 29, 86, 14],
  ["Vegetable curry with rice", 820, 22, 112, 28],
  ["Omelette with potatoes", 690, 34, 52, 36],
  ["Pizza with salami", 1180, 46, 138, 48],
];
const BITES: [string, number, number, number, number, "snack" | "drink"][] = [
  ["Yoghurt with berries", 240, 14, 30, 6, "snack"],
  ["Oat milk latte", 160, 5, 22, 6, "drink"],
  ["Apple and almonds", 260, 7, 26, 15, "snack"],
];

function plate(protein: number, carbs: number, fat: number, k: number): Nutrients {
  const r = (n: number) => Math.round(n * 10) / 10;
  return {
    protein_g: r(protein * k), carbs_g: r(carbs * k), fat_g: r(fat * k), saturated_fat_g: r(fat * k * 0.3), fibre_g: r(carbs * k * 0.09),
    sugar_g: r(carbs * k * 0.16), salt_g: r(1.4 * k), calcium_mg: Math.round(130 * k), iron_mg: r(2.6 * k), potassium_mg: Math.round(560 * k), vitamin_c_mg: Math.round(18 * k),
  };
}

/** Seven weeks of made-up food: some days with nothing logged, one with only a snack, one without an estimate, one far over. */
export function fakeMeals(today: string): FakeMeal[] {
  const out: FakeMeal[] = [];
  let id = 1;
  for (let ago = 48; ago >= 0; ago -= 1) {
    const day = addDays(today, -ago);
    if (ago > 0 && (ago % 11 === 4 || ago === 23 || ago === 24)) continue;
    const bite = BITES[Math.floor(dice(ago + 50) * BITES.length)];
    if (ago !== 5)
      for (const [hour, at] of ago === 0 ? [[12, 3]] : [[12, 1], [18, 2]] as [number, number][]) {
        const [what, kcal, p, c, f] = PLATES[ago === 2 ? PLATES.length - 1 : Math.floor(dice(ago * 3 + at) * (PLATES.length - 1))];
        const k = 0.95 + dice(ago * 7 + at) * 0.75;
        const blank = ago === 9 && hour === 18;
        out.push({ id: id++, day, hour, minute: Math.floor(dice(ago + at) * 59), what, kind: "meal", kcal: blank ? null : Math.round(kcal * k), nutrients: blank ? null : plate(p, c, f, k) });
      }
    const [what, kcal, p, c, f, kind] = bite;
    const { iron_mg: _, vitamin_c_mg: __, ...some } = plate(p, c, f, 1);
    out.push({ id: id++, day, hour: 9, minute: 20, what, kind, kcal, nutrients: kind === "drink" ? some : plate(p, c, f, 1) });
  }
  return out;
}

const tsOf = (day: string, hour: number, minute: number) => new Date(`${day}T${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}:00`).getTime() / 1000;

function dayOf(meals: FakeMeal[], today: string, day: string): FakeDay {
  const list = meals.filter((m) => m.day === day);
  const running = day === today;
  const without = list.filter((m) => m.kcal === null).length;
  const kcal = list.some((m) => m.kcal !== null) ? list.reduce((n, m) => n + (m.kcal ?? 0), 0) : null;
  const state = running ? "running" : !list.length ? "none" : without || !list.some((m) => m.kind === "meal") || (kcal ?? 0) < 800 ? "part" : "whole";
  const burned = { kcal: Math.round((1850 + dice(Number(day.replaceAll("-", ""))) * 600) * (running ? 0.55 : 1)), until: tsOf(day, 16, 5), state: running ? "running" : "whole" };
  const nutrients: Nutrients = {};
  const have: Nutrients = {};
  for (const m of list)
    for (const k of KEYS) {
      const v = amounts(m.nutrients)?.[k];
      if (v === undefined) continue;
      nutrients[k] = Math.round(((nutrients[k] ?? 0) + v) * 10) / 10;
      have[k] = (have[k] ?? 0) + 1;
    }
  return { day, state, kcal, entries: list.length, without_kcal: without, nutrients, have, burned, balance: kcal !== null && (state === "whole" || running) ? kcal - burned.kcal : null };
}

type Asked = { since: string; until: string; detail: string | null; average: string | null };

/** GET /v1/meals/days as the hub answers it, from the made-up entries. */
export function mealDays(meals: FakeMeal[], today: string, { since, until, detail, average }: Asked, targets: FakeTargets, body: FakeBody) {
  const end = until < today ? until : today;
  const goals = fakeGoals(targets);
  const rows = (since <= end ? daysIn({ since, until: end }) : []).map((day) => {
    const d = dayOf(meals, today, day);
    return { ...d, kinds: { meal: meals.filter((m) => m.day === day && m.kind === "meal").length }, marks: fakeMarks(d, goals) };
  });
  const first = meals.length ? meals[0].day : null;
  const recent = daysIn({ since: addDays(today, -28), until: addDays(today, -1) }).map((day) => dayOf(meals, today, day));
  const shown = rows.find((d) => d.day === detail);
  const entry = (m: FakeMeal) => ({
    id: m.id, ts: tsOf(m.day, m.hour, m.minute), day: tsOf(m.day, 4, 0), what: m.what, kind: m.kind, kcal: m.kcal, nutrients: m.nutrients, estimated: true, partial: false, photo: null, app: null, twin: null,
    items: [{ name: m.what, grams: 320, kcal: m.kcal, n: m.nutrients }],
  });
  return {
    today, first, targets: {}, estimated: true, now: Date.now() / 1000, days: rows, goals, pace: fakePace(recent, today, first, body),
    ...(detail ? { detail: { day: detail, meals: meals.filter((m) => m.day === detail).map(entry).sort((a, b) => b.ts - a.ts), focus: shown ? fakeFocus(shown.marks, goals, shown.state === "running") : null } } : null),
    ...(average ? { average: fakeAverage(rows.filter((d) => d.day >= average), goals) } : null),
  };
}

const MOVES: [string, string, string, boolean, number][] = [
  ["push-ups", "Push-ups", "push", false, 9], ["inverted rows", "Inverted rows", "pull", false, 8], ["squats", "Squats", "legs", false, 14],
  ["plank", "Plank", "core", true, 35], ["dips", "Dips", "push", false, 5], ["pull-ups", "Pull-ups", "pull", false, 4], ["lying leg raises", "Lying leg raises", "core", false, 10],
];

/** Nine weeks of made-up training: three or four days a week, a climb now and then, slowly getting better. */
export function workoutHistory(today: string, since: string, until: string) {
  const first = addDays(today, -61);
  const end = until < today ? until : today;
  const days = since <= end ? daysIn({ since, until: end }) : [];
  return {
    today, first, now: Date.now() / 1000,
    days: days.map((day) => {
      const n = daysIn({ since: first, until: today }).indexOf(day);
      const seed = Number(day.replaceAll("-", ""));
      if (n < 0) return { day, moves: [], trainings: [] };
      const climb = n % 9 === 5;
      const rest = day !== today && (dice(seed) < 0.38 || (climb && n % 2 === 1));
      const at = Math.floor(dice(seed + 1) * MOVES.length);
      const moves = rest ? [] : [0, 2, 3].slice(0, 2 + (seed % 2)).map((k) => MOVES[(at + k) % MOVES.length]);
      return {
        day,
        moves: moves.map(([id, name, group, timed, base], k) => {
          const best = Math.round(base * (1 + (n / 61) * 0.6) + dice(seed + k) * 3);
          const sets = [best, best - 1, Math.max(1, best - 2 - k)];
          return { id, name, group, timed, sets, ...(id === "dips" && n > 40 ? { kg: [5, 5, null], kinds: ["added", "added", null] } : null) };
        }),
        trainings: climb ? [{ what: "bouldering", minutes: 75 + (n % 4) * 15, effort: n % 2 ? "hard" : "normal" }] : [],
      };
    }),
  };
}
