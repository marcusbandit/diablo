import { useSyncExternalStore } from "react";

export type Panel = "palette" | "shortcuts" | "find" | "pins" | null;

let open: Panel = null;
const listeners = new Set<() => void>();

export function openPanel(next: Panel): void {
  if (open === next) return;
  open = next;
  for (const l of listeners) l();
}

/** Closes one panel, and leaves another that is open alone. */
export function closePanel(which: Panel): void {
  if (open === which) openPanel(null);
}

export function usePanel(): Panel {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => open,
  );
}
