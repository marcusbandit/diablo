/** How he says a word: last is right or off, problem what was off the last time it was. */
export type SaidStanding = { right: number; off: number; last: string; problem: string; at: number; streak: number };
/** A place in a mora, 0 to 1, and a height, 0 the low step and 1 the high one. */
export type TonePoint = [number, number];
/** The steps of a phrase, his voice on every mora, how long each was held, and the morae that were off. */
export type TonePhrase = { moras: [string, 0 | 1][]; drop: boolean; his: TonePoint[][]; held: number[]; off: number[] };
export type SaidLine = { id: number; at: number; line: string; right: boolean; problem: string; again: number | null; kind: string; phrases: TonePhrase[] };
/** How the hub draws a Japanese text: the reading over each kanji, and the colour he has each word in, at and end in UTF-16 units. */
export type Paint = { ruby: [string, string][]; marks: [number, number, string][] };
export type WordExample = { sentence: string; reading: string; meaning: string; paint: Paint | null; audio: string; slow: string };
/** What a word's card holds. An English left empty would answer the question that is open. */
export type WordCard = { word: string; paint?: Paint | null; examples: WordExample[]; audio: string; slow: string };
export type SaidHistory = { word: string; standing: SaidStanding | null; said: SaidLine[] };
