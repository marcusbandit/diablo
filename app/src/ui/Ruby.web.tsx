import type { GestureResponderEvent, TextStyle } from "react-native";

import type { Run } from "../furigana";
import type { Colour } from "../paint";
import { learnedInk } from "../tokens";
import { RUBY_OPACITY, rubySize } from "./rubySize";
import { Runs } from "./Runs";

export function Ruby({ base, ruby, colour, runs, style }: { base: string; ruby: string; colour?: Colour; runs?: Run[]; style: TextStyle; onPress?: (e: GestureResponderEvent) => void }) {
  const small = rubySize(style.fontSize ?? 16);
  const ink = colour ? { color: learnedInk[colour] } : null;
  return (
    <ruby style={runs ? undefined : (ink ?? undefined)}>
      {runs ? <Runs runs={runs} /> : base}
      <rt style={{ fontSize: small.size, lineHeight: 1, opacity: RUBY_OPACITY, ...ink }}>{ruby}</rt>
    </ruby>
  );
}
