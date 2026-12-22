/** How he said a line of Japanese, as the hub drew it (hub/parts/practice/accent_lesson.py), laid out for the graph. Heights run from 0,
 * the low step, to 1, the high one; presence/tone.js draws the same at the desk. */

import type { Colour, Phrase } from "./practice";

export type Point = [number, number];
/** his holds up to three points per mora, [place in it, height]; held is how long each was; off the morae that went wrong. */
export type TonePhrase = Phrase & { his: Point[][]; held: number[]; off: number[] };
/** kind is what went wrong, "" when nothing did; result what came of a second try, whose first one is before. model is the key of
 * the model reading (GET /v1/coach/model/{key}) and take that of his own try (GET /v1/coach/take/{key}), each "" when there is none. */
export type Tone = { line: string; meaning: string; colour: Colour | null; kind: string; result: string; model: string; take: string; phrases: TonePhrase[]; before: Point[][][] };

/** The runs of his voice over a phrase, x in morae: a mora without voice in it breaks the line. */
export function runs(his: Point[][]): Point[][] {
  const out: Point[][] = [];
  let run: Point[] = [];
  his.forEach((points, at) => {
    if (!points.length) {
      if (run.length) out.push(run);
      run = [];
    }
    for (const [place, height] of points) run.push([at + place, height]);
  });
  return run.length ? [...out, run] : out;
}

/** The corners of the target, with the step down behind a phrase that falls at its end. */
export function steps(phrase: Phrase): Point[] {
  const out = phrase.moras.flatMap(([, high], at): Point[] => [[at, high], [at + 1, high]]);
  const end = phrase.moras.length;
  return phrase.drop ? [...out, [end, 0], [end + 0.5, 0]] : out;
}

/** How long each mora was held beside the one in the middle, 0 to 1, when the length is what was off, else nothing. */
export function beats(kind: string, phrase: TonePhrase): number[] {
  if (kind !== "short" && kind !== "long") return [];
  const plain = phrase.held.filter((_, at) => !phrase.off.includes(at)).sort((a, b) => a - b);
  const usual = plain[Math.floor(plain.length / 2)] || 1;
  return phrase.held.map((time) => Math.min(1, time / usual / 1.5));
}

/** How wide a phrase is, in morae. */
export const span = (phrase: Phrase) => phrase.moras.length + (phrase.drop ? 0.5 : 0);

const WIDEST = 64;
const ROOMY = 34;
const KANA = 20;

/** How wide a mora is drawn in the room there is, and how tall its kana: phrases that do not fit beside each other go on
 * rows of their own before their morae get narrow. */
export function fit(phrases: Pick<TonePhrase, "moras" | "drop">[], room: number, gap: number): { each: number; kana: number } {
  const spans = phrases.map(span);
  const beside = (room - 1 - gap * (spans.length - 1)) / spans.reduce((sum, one) => sum + one, 0);
  const each = Math.max(1, beside >= ROOMY ? Math.min(WIDEST, beside) : Math.min(ROOMY, (room - 1) / Math.max(...spans)));
  const longest = Math.max(...phrases.flatMap((one) => one.moras.map(([kana]) => kana.length)));
  return { each, kana: Math.max(1, Math.min(KANA, (each - 2) / longest)) };
}
