import { Pressable, Text, View, type GestureResponderEvent, type TextStyle } from "react-native";

import { rubySize } from "./rubySize";

export function Ruby({ base, ruby, style, onPress }: { base: string; ruby: string; style: TextStyle; onPress?: (e: GestureResponderEvent) => void }) {
  const size = style.fontSize ?? 16;
  const line = style.lineHeight ?? Math.round(size * 1.5);
  const small = rubySize(size, line);
  const body = (
    <View style={{ alignItems: "center", transform: [{ translateY: small.drop }] }}>
      <Text style={{ fontFamily: style.fontFamily, fontSize: small.size, lineHeight: small.line, color: style.color, opacity: 0.72, includeFontPadding: false }}>{ruby}</Text>
      <Text style={{ ...style, lineHeight: line, marginTop: -small.tuck }}>{base}</Text>
    </View>
  );
  return onPress ? <Pressable onPress={onPress}>{body}</Pressable> : body;
}
