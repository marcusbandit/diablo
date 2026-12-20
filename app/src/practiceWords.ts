/** His practice words as a lookup the rest of the app uses: the colour of a word met in chat, and the drawer's glance. */

import type { Standing } from "./lookup";
import { COLOURS, type Colour, readWords, type Words } from "./practice";

/** The learned colours, the ones a word met elsewhere is marked in. A new word is not learned yet, so it is not marked. */
const MARKED: Colour[] = ["red", "yellow", "green"];

/** Each of his learned words by its colour. */
export function colourMap(words: Words | null): Map<string, Colour> {
  const out = new Map<string, Colour>();
  if (!words) return out;
  for (const colour of MARKED) for (const w of words.by[colour]) if (!out.has(w.word)) out.set(w.word, colour);
  return out;
}

/** The colour of a word cut from a text: its surface first, then its dictionary form. */
export const colourOfCut = (map: Map<string, Colour>, cut: { surface: string; lemma: string }): Colour | null => map.get(cut.surface) ?? map.get(cut.lemma) ?? null;

/** The drawer's glance: how many words are red and yellow, null when there are none of either. */
export function glanceOf(words: Words | null): { red: number; yellow: number } | null {
  if (!words) return null;
  const red = words.by.red.length;
  const yellow = words.by.yellow.length;
  return red || yellow ? { red, yellow } : null;
}

/** Where a word stands in his list as it is now: its colour, and its days of those it needs for green. null when the list does
 * not have the word or is not loaded, so a card keeps what the hub said when it was opened. */
export function standingOf(words: Words | null, cut: { surface: string; lemma: string }): Standing | null {
  if (!words) return null;
  for (const name of [cut.surface, cut.lemma])
    for (const colour of COLOURS) {
      const w = words.by[colour].find((x) => x.word === name);
      if (w) return { colour, days: colour === "new" ? 0 : w.days, need: words.need };
    }
  return null;
}

/**
 * Loads his words once per key, the key moving each time practice moves. A load that fails is forgotten, so the same key is
 * tried again, and forget() drops the key when the link goes, so a reconnect reads the list afresh.
 */
export function wordsLoader(fetchWords: () => Promise<unknown>, got: (words: Words) => void) {
  let at: string | null = null;
  return {
    load(key: string) {
      if (at === key) return;
      at = key;
      void fetchWords()
        .catch(() => null)
        .then((raw) => {
          if (at !== key) return;
          const words = readWords(raw);
          if (words) got(words);
          else at = null;
        });
    },
    /** Loads again whatever the key, after a word was added. */
    again() {
      this.load(`${at ?? ""}+`);
    },
    forget() {
      at = null;
    },
  };
}
