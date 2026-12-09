import { useSyncExternalStore } from "react";

export type Persona = "diablo" | "milim";

export const PERSONAS: Persona[] = ["diablo", "milim"];

type Said = { id: number | null; role: string; persona: string | null };

const known = (persona: string | null): Persona | null => (persona === "milim" || persona === "diablo" ? persona : null);

export function speakers(lines: Said[]): (Persona | null)[] {
  const out: (Persona | null)[] = new Array(lines.length).fill(null);
  let next: Persona | null = null;
  for (let i = lines.length - 1; i >= 0; i--) {
    const l = lines[i];
    if (l.role === "assistant") {
      next = known(l.persona) ?? "diablo";
      out[i] = next;
    } else if (l.role === "user") {
      out[i] = known(l.persona) ?? (l.id == null ? null : next);
    }
  }
  return out;
}

export function only<T extends Said>(lines: T[], who: Persona | null): T[] {
  if (!who) return lines;
  const by = speakers(lines);
  return lines.filter((_, i) => by[i] == null || by[i] === who);
}

export function labels(lines: Said[]): (Persona | null)[] {
  const by = speakers(lines);
  let last: Persona | null = null;
  return lines.map((l, i) => {
    if (l.role !== "assistant") return null;
    const who = by[i];
    const show = who !== last ? who : null;
    last = who;
    return show;
  });
}

let chosen: Persona | null = null;
const listeners = new Set<() => void>();
const subscribe = (fn: () => void) => {
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
  };
};

export function choosePersona(who: Persona | null) {
  if (who === chosen) return;
  chosen = who;
  listeners.forEach((fn) => fn());
}

export function useChosenPersona(): Persona | null {
  return useSyncExternalStore(subscribe, () => chosen, () => chosen);
}
