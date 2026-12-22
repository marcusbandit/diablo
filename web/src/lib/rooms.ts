import type { Section } from "@diablo/hub";
import { panelTouched } from "./messages";

const kept = (s: Section) => !s.deleted && !s.hidden;

export const roomsKept = (all: Section[]): Section[] =>
  all.filter(kept).sort((a, b) => a.position - b.position || a.id.localeCompare(b.id));

export function roomsShown(all: Section[]): Section[] {
  return roomsKept(all).filter((s) => s.on !== false);
}

export function wakesRoom(all: Section[], modules: unknown): boolean {
  return all.some((s) => kept(s) && s.on === false && panelTouched(s.panels, modules));
}
