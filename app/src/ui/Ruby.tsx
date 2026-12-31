import { Pressable, Text, View, type GestureResponderEvent, type TextStyle } from "react-native";

import type { Run } from "../furigana";
import type { Colour } from "../paint";
import { learnedInk } from "../tokens";
import { RUBY_OPACITY, rubySize } from "./rubySize";
import { Runs } from "./Runs";

/** Kanji under their reading, both in the ink of colour. runs is the kanji cut by colour, where one does not cover them. */
export function Ruby({ base, ruby, colour, runs, style, onPress }: { base: string; ruby: string; colour?: Colour; runs?: Run[]; style: TextStyle; onPress?: (e: GestureResponderEvent) => void }) {
  const size = style.fontSize ?? 16;
  const line = style.lineHeight ?? Math.round(size * 1.5);
  const small = rubySize(size, line);
  const ink = colour ? learnedInk[colour] : style.color;
  const body = (
    <View style={{ alignItems: "center", transform: [{ translateY: small.drop }] }}>
      <Text style={{ fontFamily: style.fontFamily, fontSize: small.size, lineHeight: small.line, color: ink, opacity: RUBY_OPACITY, includeFontPadding: false }}>{ruby}</Text>
      <Text style={{ ...style, color: runs ? style.color : ink, lineHeight: line, marginTop: -small.tuck }}>{runs ? <Runs runs={runs} /> : base}</Text>
    </View>
  );
  return onPress ? <Pressable onPress={onPress}>{body}</Pressable> : body;
}
