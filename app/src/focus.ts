import { useSyncExternalStore } from "react";

/** A line Talk should bring into view and mark, such as where a memory came from. */
export type Focus = { section: string; id: number; at: number };

let current: Focus | null = null;
const listeners = new Set<() => void>();
const tell = () => listeners.forEach((fn) => fn());
const subscribe = (fn: () => void) => {
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
  };
};

/** Asks Talk to show message `id` of `section`. A second ask for the same line shows it again. */
export function focusLine(section: string, id: number) {
  current = { section, id, at: Date.now() };
  tell();
}

export function clearFocus() {
  if (!current) return;
  current = null;
  tell();
}

export function useFocus(): Focus | null {
  return useSyncExternalStore(subscribe, () => current, () => current);
}
