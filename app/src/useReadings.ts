import { useEffect, useSyncExternalStore } from "react";

import { hasKanji, Readings, type Pair } from "./furigana";
import { engine } from "./useEngine";

export const readings = new Readings((texts) => engine.furigana(texts));

const SETTLE_MS = 300;

const version = () => readings.version;

export function useReadings(text: string): { pairs: Pair[] | null; expect: boolean } {
  useSyncExternalStore(readings.subscribe, version, version);
  const kanji = hasKanji(text);
  useEffect(() => {
    if (!kanji || readings.get(text)) return;
    const wait = setTimeout(() => readings.want(text), SETTLE_MS);
    return () => clearTimeout(wait);
  }, [text, kanji]);
  const pairs = kanji ? (readings.get(text) ?? null) : null;
  return { pairs: pairs?.length ? pairs : null, expect: kanji && readings.available !== false && (pairs == null || pairs.length > 0) };
}
