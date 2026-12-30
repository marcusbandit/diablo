import type { Block } from "./engine/wire";

/** The nutrients the hub estimates for every food, in the order the room shows them. */
export const KEYS = ["protein_g", "carbs_g", "fat_g", "saturated_fat_g", "fibre_g", "sugar_g", "salt_g", "calcium_mg", "iron_mg", "potassium_mg", "vitamin_c_mg", "creatine_g"] as const;
export type Key = (typeof KEYS)[number];
export type Amounts = Partial<Record<Key, number>>;

export const MACROS = ["protein_g", "carbs_g", "fat_g"] as const;
export const REST = ["fibre_g", "sugar_g", "saturated_fat_g", "salt_g", "potassium_mg", "calcium_mg", "iron_mg", "vitamin_c_mg"] as const;
/** kcal in a gram of each macro, for how much of the day each one gave. */
const KCAL_PER_G: Record<(typeof MACROS)[number], number> = { protein_g: 4, carbs_g: 4, fat_g: 9 };

export type Food = { name: string; grams: number | null; kcal: number | null; n: Amounts | null; confidence?: "high" | "medium" | "low"; unit?: "ml"; product?: number };
/** `day` is the start of the meal day it counts for, from the hub; `partial` when some food has no kcal. `app` is the app it came from
 * through Health Connect, and `twin` the entry logged here that may be the same food. */
export type Meal = { id: number; ts: number; day: number | null; what: string; kcal: number | null; items: Food[]; nutrients: Amounts | null; estimated: boolean; partial: boolean; photo: string | null; photos: string[]; app: string | null; twin: number | null };
export type Sums = { kcal: number; meals: number; nutrients: Amounts; withNutrients: number; withoutNutrients: number };
export type Meals = { dayStart: number; today: Sums; meals: Meal[]; now: number };
/** What the hub saw on the photos of one meal, before it is logged. */
export type Draft = { what: string; seen: string; items: Food[]; photo: string; photos: string[] };
/** Whether the hub logs meals from photos, and how many one meal may have. */
export type PhotoRules = { on: boolean; most: number };
export const PHOTO_RULES: PhotoRules = { on: true, most: 6 };

const arr = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);
const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const obj = (v: unknown): Record<string, unknown> | null => (v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : null);
const ids = (many: unknown, one: unknown): string[] => {
  const all = arr(many).filter((x): x is string => typeof x === "string" && !!x);
  return all.length ? [...new Set(all)] : typeof one === "string" && one ? [one] : [];
};

export function amounts(v: unknown): Amounts | null {
  const o = obj(v);
  if (!o) return null;
  const out: Amounts = {};
  for (const k of KEYS) {
    const x = num(o[k]);
    if (x !== null && x >= 0) out[k] = x;
  }
  return Object.keys(out).length ? out : null;
}

export function food(v: unknown): Food | null {
  const o = obj(v);
  if (!o || typeof o.name !== "string" || !o.name.trim()) return null;
  const c = o.confidence;
  return {
    name: o.name,
    grams: num(o.grams),
    kcal: num(o.kcal),
    n: amounts(o.n),
    ...(c === "high" || c === "medium" || c === "low" ? { confidence: c } : null),
    ...(o.unit === "ml" ? { unit: "ml" as const } : null),
    ...(typeof o.product === "number" ? { product: o.product } : null),
  };
}

const foods = (v: unknown) => arr(v).map(food).filter((x): x is Food => x !== null);

function meal(v: unknown): Meal | null {
  const o = obj(v);
  if (!o || typeof o.id !== "number" || typeof o.ts !== "number") return null;
  return {
    id: o.id,
    ts: o.ts,
    day: num(o.day),
    what: typeof o.what === "string" ? o.what : "",
    kcal: num(o.kcal),
    items: foods(o.items),
    nutrients: amounts(o.nutrients),
    estimated: o.estimated === true,
    partial: o.partial === true,
    photo: typeof o.photo === "string" && o.photo ? o.photo : null,
    photos: ids(o.photos, o.photo),
    app: typeof o.app === "string" && o.app ? o.app : null,
    twin: num(o.twin),
  };
}

export const readMealList = (v: unknown): Meal[] => arr(v).map(meal).filter((x): x is Meal => x !== null);

/** How the log and Health Connect stand, from GET /v1/health/meals. */
export type MealSync = { logged: number; written: number; waiting: number; read: number; maybeTwice: number };

export function readMealSync(v: unknown): MealSync | null {
  const o = obj(v);
  if (!o || num(o.logged) === null || num(o.written) === null) return null;
  return { logged: num(o.logged) ?? 0, written: num(o.written) ?? 0, waiting: num(o.waiting) ?? 0, read: num(o.read) ?? 0, maybeTwice: num(o.maybe_twice) ?? 0 };
}

export function readMeals(blocks: Block[] | null): Meals | null {
  const b = blocks?.find((x) => x && x.kind === "meals") as Record<string, unknown> | undefined;
  if (!b) return null;
  const t = obj(b.today) ?? {};
  return {
    dayStart: num(b.day_start) ?? 0,
    now: num(b.now) ?? Date.now() / 1000,
    meals: readMealList(b.meals),
    today: {
      kcal: num(t.kcal) ?? 0,
      meals: num(t.meals) ?? 0,
      nutrients: amounts(t.nutrients) ?? {},
      withNutrients: num(t.with_nutrients) ?? 0,
      withoutNutrients: num(t.without_nutrients) ?? 0,
    },
  };
}

export function readDraft(v: unknown): Draft | null {
  const o = obj(v);
  if (!o || typeof o.photo !== "string") return null;
  const items = foods(o.items);
  if (!items.length) return null;
  return { what: typeof o.what === "string" ? o.what : "", seen: typeof o.seen === "string" ? o.seen : "", items, photo: o.photo, photos: ids(o.photos, o.photo) };
}

/** The photo rules from GET /v1/meals/days; a hub from before them takes photos, six at most. */
export function readPhotoRules(v: unknown): PhotoRules {
  const o = obj(v);
  const most = num(o?.most);
  return { on: o?.on !== false, most: most !== null && most >= 1 ? Math.floor(most) : PHOTO_RULES.most };
}

const round1 = (x: number) => Math.round(x * 10) / 10;
export const nameKey = (s: string) => s.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();

/** The same food at another weight, its numbers per gram kept, the way the hub scales it. */
export function scale(f: Food, grams: number): Food {
  if (!f.grams || grams === f.grams) return { ...f, grams: grams || f.grams };
  const k = grams / f.grams;
  const n = f.n ? (Object.fromEntries(Object.entries(f.n).map(([key, v]) => [key, round1((v as number) * k)])) as Amounts) : null;
  return { ...f, grams, kcal: f.kcal === null ? null : Math.round(f.kcal * k), n };
}

/** One editable line in the sheet: what he typed, and the food it started as. */
export type Line = { key: string; name: string; grams: string; base: Food | null };

let nextKey = 0;
export const lineOf = (f: Food | null): Line => ({ key: `l${nextKey++}`, name: f?.name ?? "", grams: f?.grams ? String(f.grams) : "", base: f });

export function gramsOf(line: Line): number | null {
  const g = Math.round(Number(line.grams.replace(",", ".")));
  return Number.isFinite(g) && g > 0 && g <= 5000 ? g : null;
}

/** What a line weighs in now: its base, scaled when the weight is known, while the name is the base's, else unknown until the hub estimates it. */
export function lineFood(line: Line): Food {
  const grams = gramsOf(line);
  const base = line.base;
  if (base && base.grams && nameKey(base.name) === nameKey(line.name) && nameKey(line.name)) return scale({ ...base, name: line.name.trim() }, grams ?? base.grams);
  if (base && !base.grams && (base.product || !grams) && nameKey(base.name) === nameKey(line.name)) return { ...base, name: line.name.trim() };
  return { name: line.name.trim(), grams, kcal: null, n: null };
}

export function totals(list: Food[]): { kcal: number | null; n: Amounts; unknown: number } {
  const n: Amounts = {};
  let kcal: number | null = null;
  let unknown = 0;
  for (const f of list) {
    if (f.kcal === null) unknown += 1;
    else kcal = (kcal ?? 0) + f.kcal;
    for (const [k, v] of Object.entries(f.n ?? {})) n[k as Key] = round1((n[k as Key] ?? 0) + (v as number));
  }
  return { kcal, n, unknown };
}

const usable = (lines: Line[]) => lines.filter((l) => l.name.trim());

/** The foods as the hub takes them: a line he left alone carries its base, so its numbers are kept. */
export function itemsArg(lines: Line[]): Record<string, unknown>[] {
  return usable(lines).map((l) => ({ name: l.name.trim(), grams: gramsOf(l), ...(l.base ? { base: l.base } : null) }));
}

export const canSave = (lines: Line[]) => usable(lines).length > 0;

export const logTextAct = (text: string, clientId: string) => ({ module: "meals", action: "log", args: { text: text.trim(), client_id: clientId, chats: true } });
export const logItemsAct = (lines: Line[], what: string, photos: string[], clientId: string) => ({
  module: "meals",
  action: "log",
  args: { items: itemsArg(lines), what: what.trim(), client_id: clientId, chats: true, ...(photos.length ? { photo: photos[0], photos } : null) },
});
export const editAct = (id: number, lines: Line[], what: string) => ({ module: "meals", action: "edit", args: { id, items: itemsArg(lines), what: what.trim() } });
export const removeAct = (id: number) => ({ module: "meals", action: "remove", args: { id } });
export const keepAct = (id: number) => ({ module: "meals", action: "keep", args: { id } });
export const reestimateAct = (id: number) => ({ module: "meals", action: "reestimate", args: { id } });

/** How much of the day's energy came from each macro, each 0 to 1, or null with nothing known. */
export function split(n: Amounts): Record<(typeof MACROS)[number], number> | null {
  const kcal = MACROS.map((k) => (n[k] ?? 0) * KCAL_PER_G[k]);
  const sum = kcal.reduce((a, b) => a + b, 0);
  if (sum <= 0) return null;
  return { protein_g: kcal[0] / sum, carbs_g: kcal[1] / sum, fat_g: kcal[2] / sum };
}

export const unitOf = (k: Key) => (k.endsWith("_mg") ? "mg" : "g");

/** 12 g, 2.4 g, 0.6 g, 830 mg. */
export function amount(v: number | undefined): string {
  if (v === undefined) return "";
  return v >= 10 ? String(Math.round(v)) : String(round1(v));
}
