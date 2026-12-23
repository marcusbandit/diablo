import { useCallback, useMemo, useSyncExternalStore } from "react";

const TIDY = "diablo.sidebar.tidy";
const OPEN = "diablo.sidebar.groups";

const listeners = new Set<() => void>();
const subscribe = (on: () => void) => {
  listeners.add(on);
  const other = (e: StorageEvent) => (e.key === null || e.key === TIDY || e.key === OPEN) && on();
  window.addEventListener("storage", other);
  return () => {
    listeners.delete(on);
    window.removeEventListener("storage", other);
  };
};

function read(key: string): string {
  try {
    return localStorage.getItem(key) ?? "";
  } catch {
    return "";
  }
}

function write(key: string, value: string): void {
  try {
    localStorage.setItem(key, value);
  } catch {
  }
  listeners.forEach((on) => on());
}

export const parseOpen = (raw: string): string[] => {
  try {
    const list = JSON.parse(raw);
    return Array.isArray(list) ? list.filter((x): x is string => typeof x === "string") : [];
  } catch {
    return [];
  }
};

/** Whether the grouped sidebar is on. It is, until he switches it off on this device. */
export function useTidy(): [boolean, (on: boolean) => void] {
  const raw = useSyncExternalStore(subscribe, () => read(TIDY));
  const set = useCallback((on: boolean) => write(TIDY, on ? "on" : "off"), []);
  return [raw !== "off", set];
}

/** The groups he has opened, kept on this device. */
export function useOpenGroups(): [Set<string>, (id: string, open: boolean) => void] {
  const raw = useSyncExternalStore(subscribe, () => read(OPEN));
  const open = useMemo(() => new Set(parseOpen(raw)), [raw]);
  const set = useCallback((id: string, on: boolean) => {
    const next = new Set(parseOpen(read(OPEN)));
    if (on) next.add(id);
    else next.delete(id);
    write(OPEN, JSON.stringify([...next]));
  }, []);
  return [open, set];
}
