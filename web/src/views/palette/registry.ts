import type { Hub, Section } from "@diablo/hub";
import { score, wordsOf } from "../../lib/find";
import type { Route } from "../../lib/route";

export type PaletteEntry = {
  id: string;
  title: string;
  icon?: string;
  /** More words that find it, never shown. */
  words?: string;
  /** Short text at the end of the row, such as a room or a date. */
  note?: string;
  keys?: string;
  run: () => void;
};

export type PaletteContext = {
  hub: Hub;
  go: (route: Route) => void;
  route: Route;
  /** The rooms the sidebar shows, and every room that can still be opened. */
  rooms: Section[];
  sections: Section[];
  /** The ids of the parts of the hub that have a place in the app. */
  parts: string[];
  theme: "dark" | "light";
  toggleTheme: () => void;
  toggleSidebar: () => void;
  notifications: { on: boolean; set: (on: boolean) => Promise<void> };
  toast: (text: string, tone?: "ok" | "fail") => void;
};

/** One group of the palette. A source that fails to load is left out, the rest still show. */
export type PaletteSource = {
  id: string;
  title: string;
  entries: (ctx: PaletteContext) => PaletteEntry[] | Promise<PaletteEntry[]>;
  /** Asked for and shown only once something is typed. */
  typedOnly?: boolean;
};

export type PaletteGroup = { id: string; title: string; entries: PaletteEntry[] };

const EACH = 7;

/** The groups that match, best group first; every group in its own order while nothing is typed. */
export function matching(groups: (PaletteGroup & { typedOnly?: boolean })[], query: string): PaletteGroup[] {
  const words = wordsOf(query);
  if (!words.length) return groups.filter((g) => !g.typedOnly && g.entries.length);
  return groups
    .map((g) => {
      const found = g.entries
        .map((entry) => ({ entry, at: score(words, entry.title, `${g.title} ${entry.words ?? ""} ${entry.note ?? ""}`) }))
        .filter((x) => x.at > 0)
        .sort((a, b) => b.at - a.at);
      return { id: g.id, title: g.title, best: found[0]?.at ?? 0, entries: found.slice(0, EACH).map((x) => x.entry) };
    })
    .filter((g) => g.entries.length)
    .sort((a, b) => b.best - a.best)
    .map(({ id, title, entries }) => ({ id, title, entries }));
}
