/** His practice words as a lookup the rest of the app uses: the colour of a word met in chat, and the drawer's glance. */

import type { Colour, Words } from "./practice";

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
