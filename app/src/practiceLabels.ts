/** The labels that name the language being practised, from its profile, with today's Japanese ones for a hub that does not say. */

import type { Ask, Language } from "./practice";
import { S } from "./strings";

const T = S.practice;

/** The room's title. */
export const roomTitle = (language: Language | null) => language?.name ?? S.rooms.practice;

/** What a question asks, the language named where it is one to answer in. */
export function askLabel(ask: Ask, language: Language | null): string {
  const named = language ? T.askIn[ask] : undefined;
  return named ? named(language!.name) : (T.ask[ask] ?? "");
}

/** The field's placeholder while he asks about the language. */
export const askAbout = (language: Language | null) => (language ? T.askAbout(language.name) : T.io.askPlaceholder);

/** The name of the pitch line he is to follow: the profile's standard, plain for a language that names none. */
export const targetLabel = (language: Language | null) => (!language ? T.tone.target : language.pitchStandard ? T.tone.targetOf(language.pitchStandard) : T.tone.targetPlain);
