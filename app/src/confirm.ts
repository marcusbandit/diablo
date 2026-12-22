/** The words he says aloud to send an answer, which are never part of the answer (hub/parts/practice/confirmwords.py reads the same list). */

export type Confirmed = { words: string; said: boolean };

/** Said as they are, these can only be a confirmation: nothing a word is quizzed on reads like them. */
const STRONG = "confirming|that's my answer|that is my answer";
/** Plain words that are also answers to a quiz (to confirm, to send, done), so only a closing sentence of their own counts. */
const WEAK = "confirm|confirmed|i confirm|submit|submit it|send|send it|final answer|done";
/** A line that is only one of these is a confirmation, since nothing else is said with them alone. */
const SOLO = "i confirm|submit it|send it|final answer";
const LOOSE = "yes|yeah|yep|ok|okay";
const SEP = "[\\s,.;:!?-]";
const STOP = "[,.;:!?]";

const BARE = new RegExp(`^${SEP}*(?:(?:${LOOSE})${SEP}+)?(?:${STRONG}|${SOLO}|(?:${LOOSE})${SEP}+(?:${WEAK}))${SEP}*$`, "i");
const STRONG_TAIL = new RegExp(`^(.*\\S)${SEP}+(?:(?:${LOOSE})${SEP}+)?(?:${STRONG})${SEP}*$`, "i");
const WEAK_TAIL = new RegExp(`^(.*\\S${STOP})\\s*(?:(?:${LOOSE})${SEP}+)?(?:${WEAK})${SEP}*$`, "i");
const LOOSE_TAIL = new RegExp(`^(.*[.!?])\\s*(?:${LOOSE})${SEP}*$`, "i");

/**
 * What he said with the words that confirm it taken off the end, and whether any were there. His own words stay exactly
 * as heard: only the closing confirmation goes. A line that is nothing but a confirmation has no words left, and a bare
 * yes, ok, confirm or done is an answer, never a confirmation.
 */
export function confirmed(raw: string): Confirmed {
  let words = raw.trim();
  if (BARE.test(words)) return { words: "", said: true };
  let said = false;
  for (let i = 0; i < 3; i++) {
    const cut = STRONG_TAIL.exec(words) ?? WEAK_TAIL.exec(words) ?? LOOSE_TAIL.exec(words);
    if (!cut) break;
    words = cut[1].trim();
    said = true;
  }
  return { words: said ? words.replace(/[\s,;:-]+$/, "") : words, said };
}

/** Whether what he has said so far ends in a confirmation after other words, so the line can be sent now. */
export const endsConfirmed = (live: string): boolean => {
  const { words, said } = confirmed(live);
  return said && words.length > 0;
};
