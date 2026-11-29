import { router } from "expo-router";
import { memo, useState } from "react";
import { Pressable, Text, View } from "react-native";

import { answer, useAnswers } from "../answers";
import { type Ask, simple } from "../asks";
import { S } from "../strings";
import { color, font, radius, space, type } from "../tokens";

/** Opens one ask on its own page, with an option already picked when one was tapped. */
export function openAsk(ask: Ask, pick?: number) {
  router.push({ pathname: "/ask", params: { key: ask.key, ...(pick != null ? { pick: String(pick) } : {}) } });
}

/** A short answer button. His pick is filled in the attention colour; the rest sit quiet. */
export function Chip({ label, strong, onPress, disabled }: { label: string; strong?: boolean; onPress: () => void; disabled?: boolean }) {
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="button"
      hitSlop={{ top: space(1.5), bottom: space(1.5) }}
      style={({ pressed }) => ({
        backgroundColor: strong ? color.attention : color.line,
        borderRadius: radius.control,
        paddingHorizontal: space(3.5),
        paddingVertical: space(2),
        opacity: disabled ? 0.5 : pressed ? 0.75 : 1,
      })}
    >
      <Text style={{ color: strong ? color.attentionInk : color.text, fontFamily: font.heavy, ...type.sub }}>{label}</Text>
    </Pressable>
  );
}

/**
 * One thing that waits on him, as a row: what kind of ask it is, the question, and its options
 * as buttons. A simple one is answered with a tap right here; anything else opens on its own
 * page with the tapped option picked. Inline in Talk it hangs off a line in the attention colour.
 */
export const AskRow = memo(function AskRow({ ask, inline = false, showKind = true }: { ask: Ask; inline?: boolean; showKind?: boolean }) {
  const { failed } = useAnswers();
  const [busy, setBusy] = useState(false);
  const error = failed.get(ask.key);
  const quick = simple(ask);

  const tap = (i: number) => {
    if (!quick) return openAsk(ask, i);
    setBusy(true);
    void answer(ask, [i], "").finally(() => setBusy(false));
  };

  return (
    <View style={[{ gap: space(1.5) }, inline ? { borderLeftWidth: 3, borderLeftColor: color.attention, paddingLeft: space(3) } : null]}>
      {showKind ? (
        <Text numberOfLines={1} style={{ color: color.dim, fontFamily: font.medium, ...type.small }}>
          {ask.kind}
        </Text>
      ) : null}
      <Pressable onPress={() => openAsk(ask)} accessibilityRole="button" style={({ pressed }) => ({ opacity: pressed ? 0.7 : 1 })}>
        <Text style={{ color: color.text, fontFamily: font.medium, fontSize: 16, lineHeight: 21 }}>{ask.question}</Text>
      </Pressable>
      {ask.options.length ? (
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(2), marginTop: space(1) }}>
          {ask.options.map((o, i) => (
            <Chip key={i} label={o.label} strong={o.recommended} disabled={busy} onPress={() => tap(i)} />
          ))}
        </View>
      ) : null}
      {error ? <Text style={{ color: color.attention, fontFamily: font.regular, ...type.sub }}>{error}</Text> : null}
    </View>
  );
});
