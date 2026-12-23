import { type Dispatch, type SetStateAction, useEffect, useState } from "react";

import { standsFor, type View } from "./periods";
import { engine } from "./useEngine";

export function useRoom<T>(key: string, read: (raw: never) => T | null): [T | null, Dispatch<SetStateAction<T | null>>] {
  const last = () => {
    const raw = engine.rooms.get(key);
    return raw == null ? null : read(raw as never);
  };
  const [value, set] = useState<T | null>(last);
  useEffect(() => engine.rooms.whenOpen(() => set((now) => now ?? last())), [key]);
  useEffect(() => engine.whenWiped(() => set(null)), []);
  return [value, set];
}

type Last = { view: View; raw: unknown };

export function remember(name: string, view: View, raw: unknown): unknown {
  if (raw != null) engine.remember(`${name}:${view.span}`, { view, raw } satisfies Last);
  return raw;
}

/** What a page last showed for a period, when that is still what belongs under its title today. */
export function recall<T extends { today: string }>(name: string, read: (raw: never) => T | null, rolling = false) {
  return (view: View, today: string): { view: View; data: T } | null => {
    const last = engine.rooms.get(`${name}:${view.span}`) as Last | null;
    const data = last && read(last.raw as never);
    return data && standsFor(last.view, data.today, view, today, rolling) ? { view, data } : null;
  };
}
