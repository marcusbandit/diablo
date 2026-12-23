import { type Dispatch, type SetStateAction, useEffect, useState } from "react";

import { engine } from "./useEngine";
import type { View } from "./usePeriod";

export function useRoom<T>(key: string, read: (raw: never) => T | null): [T | null, Dispatch<SetStateAction<T | null>>] {
  const last = () => {
    const raw = engine.rooms.get(key);
    return raw == null ? null : read(raw as never);
  };
  const [value, set] = useState<T | null>(last);
  useEffect(() => engine.rooms.whenOpen(() => set((now) => now ?? last())), [key]);
  return [value, set];
}

type Last = { view: View; raw: unknown };

export function remember(name: string, view: View, raw: unknown): unknown {
  if (raw != null) engine.remember(`${name}:${view.span}`, { view, raw } satisfies Last);
  return raw;
}

export function recall<T>(name: string, read: (raw: never) => T | null) {
  return (span: View["span"]): { view: View; data: T } | null => {
    const last = engine.rooms.get(`${name}:${span}`) as Last | null;
    const data = last && read(last.raw as never);
    return data ? { view: last.view, data } : null;
  };
}
