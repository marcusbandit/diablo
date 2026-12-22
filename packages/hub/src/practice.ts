/** How he says a word: last is right or off, problem what was off the last time it was. */
export type SaidStanding = { right: number; off: number; last: string; problem: string; at: number; streak: number };
/** A place in a mora, 0 to 1, and a height, 0 the low step and 1 the high one. */
export type TonePoint = [number, number];
/** The steps of a phrase, his voice on every mora, how long each was held, and the morae that were off. */
export type TonePhrase = { moras: [string, 0 | 1][]; drop: boolean; his: TonePoint[][]; held: number[]; off: number[] };
export type SaidLine = { id: number; at: number; line: string; right: boolean; problem: string; again: number | null; kind: string; phrases: TonePhrase[] };
export type SaidHistory = { word: string; standing: SaidStanding | null; said: SaidLine[] };
