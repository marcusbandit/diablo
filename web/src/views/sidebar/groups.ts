import type { PartScreen } from "@diablo/hub";

export type Group<T> = { id: string; icon: string; items: T[] };

const WORK = "work";

/** The groups of the menu in the order they are drawn, each with the icon of its row. */
export const GROUPS = [
  { id: WORK, icon: "page" },
  { id: "talk", icon: "chats" },
  { id: "setup", icon: "bolt" },
] as const;

/** The group each page of the hub's parts belongs to. A page this table does not know goes in the first group. */
export const HOME: Record<string, string> = {
  schedules: WORK,
  calendars: WORK,
  artifacts: WORK,
  pictures: WORK,
  browser: WORK,
  publish: WORK,
  japanese: WORK,
  calls: "talk",
  meetings: "talk",
  group: "talk",
  chats: "talk",
  skills: "setup",
  connections: "setup",
};

/** The hub's pages in their groups, empty groups left out, the hub's own order kept inside each. */
export function grouped(screens: PartScreen[]): Group<PartScreen>[] {
  return GROUPS.map((g) => ({ id: g.id as string, icon: g.icon as string, items: screens.filter((s) => (HOME[s.id] ?? WORK) === g.id) })).filter(
    (g) => g.items.length > 0,
  );
}

/** The group a page is in, or null for one that stands on its own. */
export function groupOf(id: string | undefined): string | null {
  if (!id) return null;
  return HOME[id] ?? WORK;
}
