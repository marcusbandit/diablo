import { Pressable, Text, View } from "react-native";

import { clock, dayLabel } from "../days";
import type { ReplyLink } from "../engine/wire";
import { quoteBy } from "../replies";
import { S } from "../strings";
import { color, font, space, type } from "../tokens";
import { Cross } from "./Icon";

/** When the quoted line was said: its time today, else its day and time. */
function said(ts: number | null): string {
  if (ts == null) return "";
  const day = dayLabel(ts);
  return day === S.days.today ? clock(ts) : `${day} ${clock(ts)}`;
}

/**
 * The line a reply points at, as a compact quote: who said it and when over the first words, with a
 * bar in the speaker's colour. Inside a sent reply a tap shows the original; above the field the
 * cross takes the reply away. Only beside the cross does the quote grow, and then sideways: inside a
 * sent bubble the parent is a column, where growing would stretch it down to the screen's height.
 */
export function Quote({ link, ink, onPress, onClose }: { link: ReplyLink; ink: string; onPress?: () => void; onClose?: () => void }) {
  const by = quoteBy(link, ink);
  const when = said(link.ts);
  const body = (
    <View style={{ flexDirection: "row", gap: space(2.5), flexShrink: 1, flexGrow: onClose ? 1 : 0 }}>
      <View style={{ width: 3, borderRadius: 2, backgroundColor: by.tint }} />
      <View style={{ flexShrink: 1, flexGrow: 1, gap: space(0.5), paddingVertical: space(0.5) }}>
        <Text numberOfLines={1} style={{ ...type.small }}>
          <Text style={{ color: by.tint, fontFamily: font.medium }}>{by.name}</Text>
          {when ? <Text style={{ color: color.dim, fontFamily: font.body, fontVariant: ["tabular-nums"] }}>{`  ${when}`}</Text> : null}
        </Text>
        <Text numberOfLines={2} style={{ color: color.sub, fontFamily: font.body, ...type.sub }}>
          {link.excerpt}
        </Text>
      </View>
    </View>
  );
  if (onClose) {
    return (
      <View accessibilityLabel={`${S.reply.quoted} ${by.name}: ${link.excerpt}`} style={{ flexDirection: "row", alignItems: "center", gap: space(2), paddingLeft: space(2.5), paddingTop: space(1.5) }}>
        {body}
        <Pressable
          onPress={onClose}
          accessibilityRole="button"
          accessibilityLabel={S.reply.close}
          hitSlop={space(2)}
          style={({ pressed }) => ({ width: 28, height: 28, borderRadius: 14, alignItems: "center", justifyContent: "center", backgroundColor: pressed ? color.press : "transparent" })}
        >
          <Cross ink={color.sub} size={12} />
        </Pressable>
      </View>
    );
  }
  return (
    <Pressable
      onPress={onPress}
      disabled={!onPress}
      accessibilityRole="button"
      accessibilityLabel={`${S.reply.show}. ${by.name}: ${link.excerpt}`}
      style={({ pressed }) => ({ borderRadius: 12, paddingHorizontal: space(2.5), paddingVertical: space(2), backgroundColor: pressed ? "rgba(255,255,255,0.08)" : "rgba(0,0,0,0.22)" })}
    >
      {body}
    </Pressable>
  );
}
