import { useEffect, useMemo, useSyncExternalStore } from "react";

import type { Language, Words } from "./practice";
import { readWords } from "./practice";
import { colourMap, wordsLoader } from "./practiceWords";
import { engine, useEngine } from "./useEngine";

/** His words as the hub has them, loaded once and again each time practice moves, for every screen that marks them. */
let words: Words | null = null;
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
const loader = wordsLoader(() => engine.practiceWords(), set);

engine.rooms.whenOpen(() => {
  const last = readWords(engine.rooms.get("practice-words"));
  if (last && !words) set(last);
});
engine.whenWiped(() => {
  loader.forget();
  set(null);
  practiceLanguage.set(null);
});

/** Loads his words again, after one was added. */
export const reloadPracticeWords = () => loader.again();

export function usePracticeWords(): Words | null {
  const tick = useEngine((s) => s.practiceTick);
  const online = useEngine((s) => s.link === "online");
  useEffect(() => {
    if (online) loader.load(String(tick));
    else loader.forget();
  }, [tick, online]);
  return useSyncExternalStore(subscribe, get, get);
}

export function useWordColours() {
  const now = usePracticeWords();
  return useMemo(() => colourMap(now), [now]);
}

/** The language being practised, as the practice room or its settings last read it, for the rooms that name it elsewhere. */
let language: Language | null = null;
const tongues = new Set<() => void>();
export const practiceLanguage = {
  set(next: Language | null) {
    if (next?.name === language?.name && next?.code === language?.code) return;
    language = next;
    tongues.forEach((fn) => fn());
  },
  get: () => language,
  subscribe(fn: () => void) {
    tongues.add(fn);
    return () => void tongues.delete(fn);
  },
};
export const usePracticeLanguage = () => useSyncExternalStore(practiceLanguage.subscribe, practiceLanguage.get, practiceLanguage.get);
