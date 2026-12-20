import type { ReactNode } from "react";
import { useSyncExternalStore } from "react";

/**
 * What the practice room shows in the right half of a wide screen while a question is open: the transcript or the
 * word list, in the place of the empty chat. Null hands the half back to Talk.
 */
let side: ReactNode | null = null;
const listeners = new Set<() => void>();

export const practiceSide = {
  set(next: ReactNode | null) {
    if (next === side) return;
    side = next;
    listeners.forEach((fn) => fn());
  },
  get: () => side,
  subscribe(fn: () => void) {
    listeners.add(fn);
    return () => void listeners.delete(fn);
  },
};

export const usePracticeSide = () => useSyncExternalStore(practiceSide.subscribe, practiceSide.get, practiceSide.get);
