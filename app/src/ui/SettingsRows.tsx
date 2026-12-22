import { router } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { Children, type ReactNode } from "react";
import { Pressable, ScrollView, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useAsks } from "../answers";
import { doing } from "../engine/derive";
import { cause } from "../engine/hubload";
import { mood } from "../mood";
import { MoodBlock } from "../MoodBlock";
import { S } from "../strings";
import { color, font, radius, space, type } from "../tokens";
import { useEngine } from "../useEngine";
import { Chevron } from "./Icon";

const back = () => (router.canGoBack() ? router.back() : router.replace("/"));

/** A settings page: his block with the page's name, back to where it was opened from, then the cards. */
export function SettingsPage({ title, label, onBack = back, children }: { title: string; label?: string; onBack?: () => void; children: ReactNode }) {
  const insets = useSafeAreaInsets();
  const s = useEngine((x) => x);
  const asks = useAsks();
  const m = mood(doing(s, false), asks.length, s.link, cause(s.hubWatch, Date.now()));
  return (
    <View style={{ flex: 1, backgroundColor: color.bg }}>
      <StatusBar style="light" />
      <MoodBlock mood={{ ...m, headline: title }} label={label ?? m.headline} inset={insets.top} onBack={onBack} backLabel={S.back} />
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ paddingHorizontal: space(4), paddingTop: space(1), paddingBottom: space(6) + insets.bottom, gap: space(6) }}>
        {children}
      </ScrollView>
    </View>
  );
}

/** A card of rows, the way system settings group them, under its title when it has one. */
export function Group({ title, children }: { title?: string; children: ReactNode }) {
  const rows = Children.toArray(children).filter(Boolean);
  if (!rows.length) return null;
  return (
    <View style={{ gap: space(2) }}>
      {title ? <Text style={{ color: color.sub, fontFamily: font.medium, ...type.sub, paddingHorizontal: space(4) }}>{title}</Text> : null}
      <View style={{ backgroundColor: color.raised, borderRadius: radius.card, overflow: "hidden" }}>
        {rows.map((r, i) => (
          <View key={i}>
            {i ? <View style={{ height: 1, backgroundColor: color.line, marginLeft: space(4) }} /> : null}
            {r}
          </View>
        ))}
      </View>
    </View>
  );
}

/** One setting: its name, what it is now on the right, and a chevron or a control when it does something. */
export function Line({ label, value, onPress, right, warn }: { label: string; value?: string | null; onPress?: () => void; right?: ReactNode; warn?: boolean }) {
  return (
    <Pressable
      onPress={onPress}
      disabled={!onPress}
      accessibilityRole={onPress ? "button" : undefined}
      style={({ pressed }) => ({ minHeight: 56, flexDirection: "row", alignItems: "center", gap: space(3), paddingHorizontal: space(4), paddingVertical: space(2), backgroundColor: pressed ? color.press : "transparent" })}
    >
      <Text style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.regular, ...type.row }}>{label}</Text>
      {value ? <Text style={{ flexShrink: 1, color: warn ? color.attention : color.dim, fontFamily: font.regular, ...type.sub, textAlign: "right" }}>{value}</Text> : null}
      {/* In a box of its own: iOS puts a bare switch at the top of the row. */}
      {right ? <View>{right}</View> : onPress ? <Chevron ink={color.dim} /> : null}
    </Pressable>
  );
}
