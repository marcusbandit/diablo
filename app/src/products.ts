import { type Amounts, amounts, type Key, nameKey } from "./meals";

/** Food off a package: what a scan or a nutrition label gave, how much of it was eaten, and the label as he corrects it. */
export const UNITS = ["serving", "g", "ml", "pack"] as const;
export type Unit = (typeof UNITS)[number];
export const BASES = ["g", "ml", "serving"] as const;
export type Basis = (typeof BASES)[number];
export type Size = { amount: number; unit: "g" | "ml" };
export type Values = Amounts & { kcal?: number };
/** `missing` names the main numbers nobody knows, and `units` the ways to say how much, the likeliest first. */
export type Product = {
  id: number;
  code: string | null;
  name: string;
  brand: string;
  basis: Basis;
  serving: Size | null;
  pack: Size | null;
  values: Values;
  units: Unit[];
  missing: string[];
  sourceTitle: string | null;
  link: string | null;
};
export type Trouble = "no_code" | "wrong_code" | "missing" | "own" | "offline" | "busy";
export type Scanned = { at: "product"; product: Product; loggedAt: number | null } | { at: "trouble"; why: Trouble; code: string | null };
export type Choice = { id: number; name: string; brand: string };

/** The numbers a label form holds, in the order a label prints them. */
export const FIELDS = ["kcal", "fat_g", "saturated_fat_g", "carbs_g", "sugar_g", "fibre_g", "protein_g", "salt_g"] as const;
export type Field = (typeof FIELDS)[number];
export type Form = {
  id: number | null;
  code: string | null;
  name: string;
  brand: string;
  basis: Basis;
  serving: string;
  servingUnit: Size["unit"];
  pack: string;
  packUnit: Size["unit"];
  values: Record<Field, string>;
  doubts: string[];
  photo: string | null;
  /** The products it may belong to, when the hub cannot tell; null when it is clear. */
  ask: Choice[] | null;
};

const obj = (v: unknown): Record<string, unknown> | null => (v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : null);
const str = (v: unknown) => (typeof v === "string" ? v : "");
const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const one = <T extends string>(list: readonly T[], v: unknown): T | null => (list.includes(v as T) ? (v as T) : null);
const strings = (v: unknown) => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : []);

function size(v: unknown): Size | null {
  const o = obj(v);
  const amount = num(o?.amount);
  const unit = one(["g", "ml"] as const, o?.unit);
  return amount && amount > 0 && unit ? { amount, unit } : null;
}

function values(v: unknown): Values {
  const kcal = num(obj(v)?.kcal);
  return { ...amounts(v), ...(kcal !== null && kcal >= 0 ? { kcal } : null) };
}

export function readProduct(v: unknown): Product | null {
  const o = obj(v);
  const basis = one(BASES, o?.basis);
  const id = num(o?.id);
  if (!o || id === null || !basis) return null;
  const link = str(o.link);
  return {
    id,
    code: str(o.code) || null,
    name: str(o.name),
    brand: str(o.brand),
    basis,
    serving: size(o.serving),
    pack: size(o.pack),
    values: values(o.values),
    units: strings(o.units).filter((u): u is Unit => UNITS.includes(u as Unit)),
    missing: strings(o.missing),
    sourceTitle: str(o.source_title) || null,
    link: /^https:\/\//.test(link) ? link : null,
  };
}

const TROUBLES: Record<string, Trouble> = { no_code: "no_code", wrong_code: "wrong_code", missing: "missing", offline: "offline", busy: "busy" };

export function readScan(v: unknown): Scanned | null {
  const o = obj(v);
  if (!o) return null;
  const product = readProduct(o.product);
  if (product) return { at: "product", product, loggedAt: num(o.logged_at) };
  const why = TROUBLES[str(o.state)];
  return why ? { at: "trouble", why: why === "missing" && o.own === true ? "own" : why, code: str(o.code) || null } : null;
}

/** Whether the hub has the module, and whether it is on, from GET /v1/components. */
export type Module = { has: boolean; enabled: boolean; on: boolean };
export function readModule(v: unknown): Module | null {
  const list = obj(v)?.components;
  if (!Array.isArray(list)) return null;
  const row = list.map(obj).find((x) => x?.id === "products");
  return { has: !!row, enabled: row?.enabled === true, on: row?.on === true };
}

/** A number as he types it, with a comma or a point. Empty is unknown, and so is anything that is no number. */
export function typedNumber(s: string): number | null {
  const text = s.trim().replace(",", ".");
  if (!/^(\d+\.?\d*|\.\d+)$/.test(text)) return null;
  const n = Number(text);
  return Number.isFinite(n) ? n : null;
}

const plain = (n: number | null | undefined) => (n == null ? "" : String(Math.round(n * 100) / 100));

/** How many times the product's numbers an amount is, and what it weighs. The hub works it out the same way when it logs. */
export function times(p: Pick<Product, "basis" | "serving" | "pack">, amount: number, unit: Unit): { times: number; size: Size | null } | null {
  let much = amount;
  let of: Unit = unit;
  if (of === "pack") {
    if (!p.pack) return null;
    much *= p.pack.amount;
    of = p.pack.unit;
  }
  if (of === "serving") {
    if (p.basis === "serving") return { times: much, size: p.serving && { amount: much * p.serving.amount, unit: p.serving.unit } };
    if (!p.serving) return null;
    much *= p.serving.amount;
    of = p.serving.unit;
  }
  const eaten = { amount: much, unit: of as Size["unit"] };
  if (p.basis === "serving") return p.serving?.unit === of ? { times: much / p.serving.amount, size: eaten } : null;
  return p.basis === of ? { times: much / 100, size: eaten } : null;
}

const MOST = 5000;
const MOST_SERVINGS = 50;

/** What an amount holds, or null when it is no amount he can have eaten. A number the product lacks stays out. */
export function eaten(p: Product, typed: string, unit: Unit): { kcal: number | null; n: Amounts; size: Size | null } | null {
  const amount = typedNumber(typed);
  if (!amount || ((unit === "serving" || unit === "pack") && amount > MOST_SERVINGS)) return null;
  const t = times(p, amount, unit);
  if (!t || (t.size && (t.size.amount < 0.5 || t.size.amount > MOST))) return null;
  const { kcal, ...rest } = p.values;
  const n: Amounts = {};
  for (const [key, value] of Object.entries(rest)) n[key as Key] = Math.round((value as number) * t.times * 10) / 10;
  return { kcal: kcal === undefined ? null : Math.round(kcal * t.times), n, size: t.size };
}

/** What the amount starts on for a unit: one serving or pack, else a serving's weight, else 100. */
export function startAmount(p: Product, unit: Unit): string {
  if (unit === "serving" || unit === "pack") return "1";
  return p.serving?.unit === unit ? plain(p.serving.amount) : "100";
}

const blankValues = () => Object.fromEntries(FIELDS.map((k) => [k, ""])) as Record<Field, string>;
const filled = (v: Values) => Object.fromEntries(FIELDS.map((k) => [k, plain(v[k])])) as Record<Field, string>;

export const blankForm = (code: string | null): Form => ({
  id: null, code, name: "", brand: "", basis: "g", serving: "", servingUnit: "g", pack: "", packUnit: "g", values: blankValues(), doubts: [], photo: null, ask: null,
});

export const formOf = (p: Product): Form => ({
  ...blankForm(p.code),
  id: p.id,
  name: p.name,
  brand: p.brand,
  basis: p.basis,
  serving: plain(p.serving?.amount),
  servingUnit: p.serving?.unit ?? (p.basis === "ml" ? "ml" : "g"),
  pack: plain(p.pack?.amount),
  packUnit: p.pack?.unit ?? (p.basis === "ml" ? "ml" : "g"),
  values: filled(p.values),
});

/** What the hub read on a photo: the label as a form, or only a barcode. */
export function readLabel(v: unknown): { at: "label"; form: Form } | { at: "code"; code: string } | null {
  const o = obj(v);
  if (o?.state === "code" && str(o.code)) return { at: "code", code: str(o.code) };
  const d = obj(o?.draft);
  const basis = one(BASES, d?.basis);
  if (!o || !d || !basis) return null;
  const choices = (Array.isArray(o.choices) ? o.choices : []).flatMap((c): Choice[] => {
    const x = obj(c);
    const id = num(x?.id);
    return x && id !== null && str(x.name) ? [{ id, name: str(x.name), brand: str(x.brand) }] : [];
  });
  const form = formOf({
    id: num(o.product) ?? 0, code: str(d.code) || null, name: str(d.name), brand: str(d.brand), basis, serving: size(d.serving), pack: size(d.pack),
    values: values(d.values), units: [], missing: [], sourceTitle: null, link: null,
  });
  return { at: "label", form: { ...form, id: num(o.product), doubts: strings(d.doubts), photo: str(d.photo) || null, ask: o.belongs === "ask" ? choices : null } };
}

/**
 * A label photographed from the page of a product that has no code: it is that product's when the label names no other.
 * One that names another product is asked about.
 */
export function labelFrom(f: Form, p: Product | null): Form {
  if (!p || p.code || f.id === p.id || f.code) return f;
  const named = f.ask === null && f.name.trim() !== "";
  if (!named || nameKey(f.name) === nameKey(p.name)) return { ...f, id: p.id, name: p.name || f.name, brand: p.brand || f.brand, ask: null };
  const here = { id: p.id, name: p.name, brand: p.brand };
  return { ...f, id: null, ask: [here] };
}

/** He said which product the label is of: one he has, or a new one by its name. */
export const pick = (f: Form, c: Choice): Form => ({ ...f, id: c.id, name: c.name, brand: c.brand });
export const rename = (f: Form, name: string): Form => (f.ask && f.id !== null ? { ...f, id: null, brand: "", name } : { ...f, name });

export const setBasis = (f: Form, basis: Basis): Form => ({
  ...f,
  basis,
  doubts: f.doubts.filter((d) => d !== "basis"),
  ...(basis === "serving" ? null : { servingUnit: f.serving ? f.servingUnit : basis, packUnit: f.pack ? f.packUnit : basis }),
});
export const setValue = (f: Form, key: Field, text: string): Form => ({ ...f, values: { ...f.values, [key]: text }, doubts: f.doubts.filter((d) => d !== key) });

const wrong = (s: string) => s.trim() !== "" && typedNumber(s) === null;

/** Whether the form can be kept: a name, one number at least, and nothing typed that is no number. */
export const canKeep = (f: Form) =>
  !!f.name.trim() && FIELDS.some((k) => typedNumber(f.values[k]) !== null) && ![f.serving, f.pack, ...FIELDS.map((k) => f.values[k])].some(wrong);

/** The form as the hub takes it. An empty field is left out, never sent as zero. */
export function bodyOf(f: Form): Record<string, unknown> {
  const sized = (text: string, unit: Size["unit"]) => {
    const amount = typedNumber(text);
    return amount ? { amount, unit } : null;
  };
  const known = FIELDS.flatMap((k) => {
    const n = typedNumber(f.values[k]);
    return n === null ? [] : [[k, n]];
  });
  return {
    ...(f.id !== null ? { id: f.id } : null),
    ...(f.code ? { code: f.code } : null),
    name: f.name.trim(),
    brand: f.brand.trim(),
    basis: f.basis,
    serving: sized(f.serving, f.servingUnit),
    pack: sized(f.pack, f.packUnit),
    values: Object.fromEntries(known),
    ...(f.photo ? { photo: f.photo } : null),
  };
}

const LINGER_MS = 2500;

/**
 * Lets one code through at a time. A camera reports the same code many times a second: while one is worked on nothing
 * else gets in, and once the camera looks again the same package has to leave the picture before it counts again.
 */
export function gate() {
  let shut = false;
  let last = "";
  let seen = 0;
  return {
    take(text: string, now: number): boolean {
      if (!text || shut) return false;
      const lingers = text === last && now - seen < LINGER_MS;
      if (text === last) seen = now;
      if (lingers) return false;
      shut = true;
      last = text;
      seen = now;
      return true;
    },
    open(now: number) {
      shut = false;
      seen = now;
    },
  };
}
