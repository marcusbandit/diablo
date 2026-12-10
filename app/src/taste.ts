import type { Block } from "./engine/wire";

export const STANCES = ["love", "like", "neutral", "dislike", "hate", "avoid"] as const;
export const CATEGORIES = ["food", "clothing", "style", "places", "sites", "music", "other"] as const;
export const ASPIRATIONS = ["", "toward", "away"] as const;

export type Stance = (typeof STANCES)[number];
export type Aspiration = (typeof ASPIRATIONS)[number];
export type Entry = {
  id: number;
  item: string;
  context: string;
  stance: Stance;
  note: string;
  certainty: "high" | "medium" | "low";
  aspiration: Aspiration;
  source: string;
};
export type Group = { category: string; entries: Entry[] };
export type Person = { person: string; key: string; own: boolean; groups: Group[] };
export type Taste = { owner: string; people: Person[] };

/** What the editor holds: an entry being added (no id) or changed. */
export type Draft = {
  id?: number;
  item: string;
  context: string;
  person: string;
  category: string;
  stance: Stance;
  note: string;
  aspiration: Aspiration;
};

const arr = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);
const str = (v: unknown) => (typeof v === "string" ? v : "");

function entry(v: unknown): Entry | null {
  const x = v as Record<string, unknown> | null;
  if (!x || typeof x.id !== "number" || !str(x.item)) return null;
  const stance = (STANCES as readonly string[]).includes(str(x.stance)) ? (x.stance as Stance) : "neutral";
  const certainty = x.certainty === "low" || x.certainty === "medium" ? x.certainty : "high";
  const aspiration = x.aspiration === "toward" || x.aspiration === "away" ? x.aspiration : "";
  return { id: x.id, item: str(x.item), context: str(x.context), stance, note: str(x.note), certainty, aspiration, source: str(x.source) };
}

export function readTaste(blocks: Block[] | null): Taste | null {
  const b = blocks?.find((x) => x && x.kind === "taste") as Record<string, unknown> | undefined;
  if (!b) return null;
  const people = arr(b.people)
    .map((v) => v as Record<string, unknown> | null)
    .filter((p): p is Record<string, unknown> => !!p && !!str(p.person))
    .map((p) => ({
      person: str(p.person),
      key: str(p.key),
      own: p.own === true,
      groups: arr(p.groups)
        .map((g) => g as Record<string, unknown> | null)
        .filter((g): g is Record<string, unknown> => !!g && !!str(g.category))
        .map((g) => ({ category: str(g.category), entries: arr(g.entries).map(entry).filter((e): e is Entry => e !== null) }))
        .filter((g) => g.entries.length > 0),
    }))
    .filter((p) => p.groups.length > 0);
  return { owner: str(b.owner) || "Marcus", people };
}

export const count = (t: Taste) => t.people.reduce((n, p) => n + p.groups.reduce((m, g) => m + g.entries.length, 0), 0);

export function blank(item = ""): Draft {
  return { item: item.trim(), context: "", person: "", category: "food", stance: "dislike", note: "", aspiration: "" };
}

export function draftOf(p: Person, g: Group, e: Entry): Draft {
  return { id: e.id, item: e.item, context: e.context, person: p.own ? "" : p.person, category: g.category, stance: e.stance, note: e.note, aspiration: e.aspiration };
}

const clean = (s: string, n: number) => s.replace(/\s+/g, " ").trim().slice(0, n);

/** The act that saves a draft: add for a new entry, update for one that has an id. */
export function saveAct(d: Draft, owner: string): Record<string, unknown> {
  const args: Record<string, unknown> = {
    item: clean(d.item, 80),
    context: clean(d.context, 80),
    person: clean(d.person, 40) || owner,
    category: clean(d.category, 30).toLowerCase() || "other",
    stance: d.stance,
    note: clean(d.note, 240),
    aspiration: d.aspiration || "none",
  };
  if (d.id === undefined) return { module: "taste", action: "add", args: { ...args, aspiration: d.aspiration || undefined } };
  return { module: "taste", action: "update", args: { ...args, id: d.id } };
}

export function removeAct(id: number): Record<string, unknown> {
  return { module: "taste", action: "remove", args: { id } };
}

/** A removal shows at once; the hub's panel replaces the screen when it answers. */
export function applyRemove(t: Taste, id: number): Taste {
  const people = t.people
    .map((p) => ({ ...p, groups: p.groups.map((g) => ({ ...g, entries: g.entries.filter((e) => e.id !== id) })).filter((g) => g.entries.length > 0) }))
    .filter((p) => p.groups.length > 0);
  return { ...t, people };
}
