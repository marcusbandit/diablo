import type { ReactNode } from "react";
import { Pressable, ScrollView, Text, TextInput, View } from "react-native";
import { useReanimatedKeyboardAnimation } from "react-native-keyboard-controller";
import Animated, { FadeIn, FadeOut, useAnimatedStyle } from "react-native-reanimated";

import { S } from "../strings";
import { color, font, radius, space, tone, type } from "../tokens";

/** A panel up from the bottom over the page, riding on the keyboard. A tap beside it closes it. */
export function Sheet({ onClose, inset, children }: { onClose: () => void; inset: number; children: ReactNode }) {
  const keyboard = useReanimatedKeyboardAnimation();
  const lift = useAnimatedStyle(() => ({ paddingBottom: -keyboard.height.value }));
  return (
    <Animated.View entering={FadeIn.duration(160)} exiting={FadeOut.duration(120)} style={[{ position: "absolute", left: 0, right: 0, top: 0, bottom: 0, backgroundColor: color.scrim }, lift]}>
      <Pressable style={{ flex: 1, minHeight: space(12) }} onPress={onClose} accessibilityRole="button" accessibilityLabel={S.meals.cancel} />
      <View style={{ flexShrink: 1, maxHeight: "92%", backgroundColor: color.surface, borderTopLeftRadius: 24, borderTopRightRadius: 24, width: "100%", maxWidth: 720, alignSelf: "center" }}>
        <ScrollView contentContainerStyle={{ padding: space(4), paddingBottom: space(4) + inset, gap: space(4) }} keyboardShouldPersistTaps="handled">{children}</ScrollView>
      </View>
    </Animated.View>
  );
}

export function Button({ text, onPress, kind = "plain", disabled = false }: { text: string; onPress: () => void; kind?: "primary" | "plain" | "danger"; disabled?: boolean }) {
  const bg = kind === "primary" ? color.text : color.raised;
  const ink = kind === "primary" ? color.bg : kind === "danger" ? tone.fail : color.text;
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="button"
      style={({ pressed }) => ({ flexGrow: 1, flexBasis: 0, minWidth: 96, alignItems: "center", backgroundColor: bg, opacity: disabled ? 0.4 : pressed ? 0.8 : 1, borderRadius: radius.field, paddingVertical: space(3), paddingHorizontal: space(4) })}
    >
      <Text style={{ color: ink, fontFamily: font.heavy, ...type.body }}>{text}</Text>
    </Pressable>
  );
}

/** A number he types, its name before it and its unit after it. `warn` marks one to look at. */
export function NumberField({ name, unit, value, onChange, onSubmit, warn = false }: { name: string; unit: string; value: string; onChange: (s: string) => void; onSubmit?: () => void; warn?: boolean }) {
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: space(3) }}>
      <Text style={{ flex: 1, minWidth: 0, color: warn ? color.attention : color.text, fontFamily: font.regular, ...type.body }}>{name}</Text>
      <View style={{ flexDirection: "row", alignItems: "center", backgroundColor: color.raised, borderRadius: radius.field, paddingRight: space(3) }}>
        <TextInput
          value={value}
          onChangeText={(s) => onChange(s.replace(/[^0-9.,]/g, ""))}
          onSubmitEditing={onSubmit}
          keyboardType="decimal-pad"
          returnKeyType="done"
          selectTextOnFocus
          maxLength={7}
          accessibilityLabel={`${name}, ${unit}`}
          style={{ width: 88, textAlign: "right", paddingLeft: space(3), paddingRight: space(1.5), paddingVertical: space(2.5), color: color.text, fontFamily: font.medium, ...type.body, fontVariant: ["tabular-nums"] }}
        />
        <Text style={{ minWidth: 28, color: color.dim, fontFamily: font.regular, ...type.sub }}>{unit}</Text>
      </View>
    </View>
  );
}
