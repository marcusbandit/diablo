import { useEffect, useMemo, useSyncExternalStore } from "react";

import { readWords, type Words } from "./practice";
import { colourMap } from "./practiceWords";
import { engine, useEngine } from "./useEngine";

/** His words as the hub has them, loaded once and again each time practice moves, for every screen that marks them. */
let words: Words | null = null;
let loadedAt: string | null = null;
const listeners = new Set<() => void>();
const set = (next: Words | null) => {
  words = next;
  listeners.forEach((fn) => fn());
};
const subscribe = (fn: () => void) => {
  listeners.add(fn);
  return () => void listeners.delete(fn);
};
const get = () => words;

function load(at: string) {
  if (loadedAt === at) return;
  loadedAt = at;
  void engine.practiceWords().then((raw) => {
    const got = readWords(raw);
    if (got && loadedAt === at) set(got);
  });
}

/** Loads his words again, after one was added. */
export const reloadPracticeWords = () => load(`${loadedAt ?? ""}+`);

export function usePracticeWords(): Words | null {
  const tick = useEngine((s) => s.practiceTick);
  const online = useEngine((s) => s.link === "online");
  useEffect(() => {
    if (online) load(String(tick));
  }, [tick, online]);
  return useSyncExternalStore(subscribe, get, get);
}

export function useWordColours() {
  const now = usePracticeWords();
  return useMemo(() => colourMap(now), [now]);
}
