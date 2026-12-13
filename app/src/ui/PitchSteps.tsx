import { useState } from "react";
import { Text, View } from "react-native";

import type { Phrase } from "../practice";
import { color, font } from "../tokens";

const LINE = 3;

/** The pitch accent of a Japanese line as a staircase: every kana on its own step, high or low, with a line
 * joining them. A short step down after the last one says the voice falls there once something follows. */
export function PitchSteps({ phrases, ink, label, size = 17 }: { phrases: Phrase[]; ink: string; label: string; size?: number }) {
  const [room, setRoom] = useState(0);
  const step = Math.round(size * 1.5);
  const rise = Math.round(size * 0.85);
  const kana = Math.round(size * 1.35);
  return (
    <View
      accessible
      accessibilityLabel={label}
      onLayout={(e) => setRoom(e.nativeEvent.layout.width)}
      style={{ flexDirection: "row", flexWrap: "wrap", columnGap: size * 0.7, rowGap: size * 0.5, maxWidth: "100%" }}
    >
      {phrases.map((phrase, i) => {
        const tail = phrase.drop ? step / 2 : 0;
        const each = room ? Math.min(step, Math.max(size, (room - tail) / phrase.moras.length)) : step;
        return (
          <View key={i} style={{ flexDirection: "row", height: kana + rise + LINE }}>
            {phrase.moras.map(([text, high], at) => (
              <View key={at} style={{ width: each }}>
                <Text style={{ marginTop: high ? 0 : rise, height: kana, textAlign: "center", color: color.text, fontFamily: font.medium, fontSize: size, lineHeight: kana, includeFontPadding: false }} numberOfLines={1}>
                  {text}
                </Text>
                <View style={{ height: LINE, marginRight: phrase.moras[at + 1]?.[1] === high ? -1 : 0, backgroundColor: ink }} />
                {at > 0 && phrase.moras[at - 1][1] !== high ? (
                  <View style={{ position: "absolute", left: high ? 0 : -LINE, top: kana, width: LINE, height: rise + LINE, backgroundColor: ink }} />
                ) : null}
              </View>
            ))}
            {tail ? (
              <View style={{ width: tail }}>
                <View style={{ position: "absolute", left: -LINE, top: kana, width: LINE, height: rise + LINE, backgroundColor: ink }} />
                <View style={{ marginTop: kana + rise, height: LINE, backgroundColor: ink }} />
              </View>
            ) : null}
          </View>
        );
      })}
    </View>
  );
}
