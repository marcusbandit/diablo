/** How he said a word of Japanese, as the hub keeps it (hub/accent.py), laid out for the graph. Heights run from 0, the
 * low step, to 1, the high one; presence/tone.js and app/src/tone.ts draw the same at the desk and on the phone. */

import type { SaidLine, SaidStanding, TonePhrase, TonePoint } from "@diablo/hub";

export const KINDS: Record<string, string> = {
  "no fall": "Voice stayed up",
  fall: "Fell by mistake",
  early: "Fell too soon",
  late: "Fell too late",
  short: "Held too short",
  long: "Held too long",
  stress: "Beat pushed too hard",
};

export const RIGHT = "Right";

/** What a row says of a word: what was off the last time, or that it was right. */
export const howSaid = (one: Pick<SaidStanding, "last" | "problem">) => (one.last === "off" ? KINDS[one.problem] ?? "" : RIGHT);

/** The words he has said, the ones that are wrong first, each group newest first. */
export function inOrder(said: Record<string, SaidStanding>): ({ word: string } & SaidStanding)[] {
  return Object.entries(said)
    .map(([word, one]) => ({ word, ...one }))
    .sort((a, b) => Number(b.last === "off") - Number(a.last === "off") || b.at - a.at);
}

/** The runs of his voice over a phrase, x in morae: a mora without voice in it breaks the line. */
export function runs(his: TonePoint[][]): TonePoint[][] {
  const out: TonePoint[][] = [];
  let run: TonePoint[] = [];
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
export function steps(phrase: Pick<TonePhrase, "moras" | "drop">): TonePoint[] {
  const out = phrase.moras.flatMap(([, high], at): TonePoint[] => [[at, high], [at + 1, high]]);
  const end = phrase.moras.length;
  return phrase.drop ? [...out, [end, 0], [end + 0.5, 0]] : out;
}

/** How long each mora was held beside the one in the middle, 0 to 1, when the length is what was off, else nothing. */
export function beats(line: Pick<SaidLine, "kind">, phrase: TonePhrase): number[] {
  if (line.kind !== "short" && line.kind !== "long") return [];
  const plain = phrase.held.filter((_, at) => !phrase.off.includes(at)).sort((a, b) => a - b);
  const usual = plain[Math.floor(plain.length / 2)] || 1;
  return phrase.held.map((time) => Math.min(1, time / usual / 1.5));
}

/** How wide a phrase is, in morae. */
export const span = (phrase: Pick<TonePhrase, "moras" | "drop">) => phrase.moras.length + (phrase.drop ? 0.5 : 0);
