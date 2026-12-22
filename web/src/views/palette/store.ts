import { useSyncExternalStore } from "react";

export type Panel = "palette" | "shortcuts" | null;

let open: Panel = null;
const listeners = new Set<() => void>();

export function openPanel(next: Panel): void {
  if (open === next) return;
  open = next;
  for (const l of listeners) l();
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
