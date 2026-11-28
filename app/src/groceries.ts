import type { Block } from "./engine/wire";

export type Item = { id: number; name: string };
export type Often = { name: string; times: number };
export type Groceries = { need: Item[]; got: Item[]; home: Item[]; often: Often[] };
export type Change = "bought" | "unbought" | "used" | "tossed" | "remove" | "clear";

const arr = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);

function item(v: unknown): Item | null {
  const x = v as Record<string, unknown> | null;
  if (!x || typeof x.id !== "number" || typeof x.name !== "string" || !x.name) return null;
  return { id: x.id, name: x.name };
}

const items = (v: unknown) => arr(v).map(item).filter((x): x is Item => x !== null);

export function readGroceries(blocks: Block[] | null): Groceries | null {
  const b = blocks?.find((x) => x && x.kind === "groceries") as Record<string, unknown> | undefined;
  if (!b) return null;
  const often = arr(b.often)
    .map((v) => v as Record<string, unknown> | null)
    .filter((x): x is Record<string, unknown> => !!x && typeof x.name === "string" && !!x.name)
    .map((x) => ({ name: x.name as string, times: typeof x.times === "number" ? x.times : 0 }));
  return { need: items(b.need), got: items(b.got), home: items(b.home), often };
}

export const cleanName = (raw: string) => raw.replace(/\s+/g, " ").trim().replace(/^[.,;:]+|[.,;:]+$/g, "").slice(0, 60).trim();

export function addAct(name: string): Record<string, unknown> {
  return { module: "groceries", action: "add", args: { name: cleanName(name) } };
}

export function changeAct(change: Change, id?: number): Record<string, unknown> {
  return { module: "groceries", action: change, args: id === undefined ? {} : { id } };
}

/** What the screen shows at once, before the hub answers; the hub's panel replaces it. */
export function apply(g: Groceries, change: Change, id?: number): Groceries {
  const take = (list: Item[]) => list.find((x) => x.id === id);
  const without = (list: Item[]) => list.filter((x) => x.id !== id);
  switch (change) {
    case "bought": {
      const x = take(g.need);
      return x ? { ...g, need: without(g.need), got: [x, ...g.got] } : g;
    }
    case "unbought": {
      const x = take(g.got);
      return x ? { ...g, got: without(g.got), need: [...g.need, x] } : g;
    }
    case "remove":
      return { ...g, need: without(g.need), got: without(g.got) };
    case "used":
    case "tossed":
      return { ...g, got: without(g.got), home: without(g.home) };
    case "clear":
      return { ...g, got: [], home: [...g.got, ...g.home] };
  }
}

const key = (s: string) => cleanName(s).toLowerCase().replace(/[^\p{L}\p{N}_ ]+/gu, "").trim();

/** A new item shows at once; one already on the list is left alone, a ticked one goes back to buy. */
export function applyAdd(g: Groceries, name: string, tempId: number): Groceries {
  const k = key(name);
  if (!k || g.need.some((x) => key(x.name) === k)) return g;
  const ticked = g.got.find((x) => key(x.name) === k);
  if (ticked) return { ...g, got: g.got.filter((x) => x !== ticked), need: [...g.need, ticked] };
  const shown = cleanName(name);
  return { ...g, need: [...g.need, { id: tempId, name: shown.charAt(0).toUpperCase() + shown.slice(1) }], often: g.often.filter((o) => key(o.name) !== k) };
}
