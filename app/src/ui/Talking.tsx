import { useGlobalSearchParams, usePathname } from "expo-router";
import { memo } from "react";
import { Pressable, Text, View } from "react-native";

import { S } from "../strings";
import { called, lasted, type Said } from "../talking";
import { color, font, radius, space, speaker, state, type } from "../tokens";
import { useEngine } from "../useEngine";
import { useNow } from "../useNow";
import { useTalkHeads } from "../useTalks";
import { Chevron } from "./Icon";

export function Lasted({ since, until }: { since: number; until?: number | null }) {
  const now = useNow(until == null);
  return <Text style={{ color: color.sub, fontFamily: font.medium, ...type.sub, fontVariant: ["tabular-nums"] }}>{lasted((until ?? now) - since)}</Text>;
}

export function LiveStrip({ go }: { go: (href: string) => void }) {
  const all = useTalkHeads();
  const online = useEngine((s) => s.link === "online");
  const path = usePathname();
  const { id } = useGlobalSearchParams<{ id?: string }>();
  const heads = path === "/live" ? all.filter((head) => head.id !== id) : all;
  if (!online || !heads.length) return null;
  return (
    <View style={{ gap: space(2), paddingHorizontal: space(3), paddingVertical: space(2) }}>
      {heads.map((head) => (
        <Pressable
          key={head.id}
          onPress={() => go(`/live?id=${encodeURIComponent(head.id)}`)}
          accessibilityRole="button"
          style={({ pressed }) => ({ minHeight: 48, flexDirection: "row", alignItems: "center", gap: space(3), paddingHorizontal: space(4), paddingVertical: space(2), borderRadius: radius.field, backgroundColor: pressed ? color.press : color.raised })}
        >
          <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: state.speaking }} />
          <Text numberOfLines={1} style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.medium, ...type.body }}>
            {called(head)}
          </Text>
          {head.began ? <Lasted since={head.began} /> : null}
          <Chevron ink={color.dim} />
        </Pressable>
      ))}
    </View>
  );
}

const INK: Record<Said["who"], string> = { they: color.sub, he: speaker.diablo, owner: color.attention, note: color.dim };

export const SaidLine = memo(function SaidLine({ who, name, text, now }: Omit<Said, "key">) {
  if (who === "note") return <Text style={{ marginTop: space(4), alignSelf: "center", maxWidth: "84%", textAlign: "center", color: color.dim, fontFamily: font.regular, ...type.sub }}>{text}</Text>;
  const theirs = who === "they";
  return (
    <View style={{ marginTop: name ? space(4) : space(1.5), alignItems: theirs ? "flex-start" : "flex-end", gap: space(1) }}>
      {name ? <Text style={{ color: INK[who], fontFamily: font.medium, ...type.sub }}>{name}</Text> : null}
      <View
        style={{
          maxWidth: "84%",
          paddingHorizontal: space(4),
          paddingVertical: space(2.5),
          borderRadius: radius.bubble,
          borderWidth: 1,
          borderColor: who === "owner" ? color.attention : theirs ? color.raised : color.mine,
          backgroundColor: who === "owner" ? "transparent" : theirs ? color.raised : color.mine,
          opacity: now ? 0.65 : 1,
        }}
      >
        <Text style={{ color: color.text, fontFamily: font.body, ...type.chat }}>{text}</Text>
      </View>
    </View>
  );
});
