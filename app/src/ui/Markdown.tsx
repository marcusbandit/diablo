import { createContext, memo, useContext, useMemo } from "react";
import { Linking, PixelRatio, Platform, Text, View, type TextStyle } from "react-native";
// Gesture handler's scroll view takes a sideways drag before the drawer's swipe can.
import { ScrollView } from "react-native-gesture-handler";

import { parse, type Md, type Span } from "../markdown";
import { color, font, radius, space, type } from "../tokens";
import { Check } from "./Icon";

const MONO = Platform.select({ android: "monospace", ios: "Menlo", default: "ui-monospace, monospace" });

/** Whether text can be selected. The conversation turns it off on a phone, where a long press opens the line's menu, which copies. */
export const Selectable = createContext(true);

const open = (url: string) => void Linking.openURL(url).catch(() => undefined);

function Spans({ spans, base }: { spans: Span[]; base: TextStyle }) {
  const selectable = useContext(Selectable);
  return (
    <Text style={base} selectable={selectable}>
      {spans.map((s, i) => {
        const style: TextStyle = {
          ...(s.bold ? { fontFamily: font.medium, fontWeight: "600" } : null),
          ...(s.italic ? { fontStyle: "italic" } : null),
          ...(s.strike ? { textDecorationLine: "line-through" } : null),
          ...(s.code ? { fontFamily: MONO, fontSize: (base.fontSize ?? 15) - 1 } : null),
          ...(s.link ? { textDecorationLine: "underline", color: color.text } : null),
        };
        return (
          <Text key={i} style={style} onPress={s.link ? () => open(s.link!) : undefined} accessibilityRole={s.link ? "link" : undefined}>
            {s.text}
          </Text>
        );
      })}
    </Text>
  );
}

const HEAD: Record<number, TextStyle> = {
  1: { fontFamily: font.display, ...type.title },
  2: { fontFamily: font.medium, fontSize: 18, lineHeight: 25 },
  3: { fontFamily: font.medium, ...type.chat },
};

function Block({ b, ink }: { b: Md; ink: string }) {
  const body: TextStyle = { color: ink, fontFamily: font.regular, ...type.chat };
  switch (b.type) {
    case "p":
      return b.quote ? (
        <View style={{ borderLeftWidth: 3, borderLeftColor: color.hisLine, paddingLeft: space(3) }}>
          <Spans spans={b.spans} base={{ ...body, color: color.sub }} />
        </View>
      ) : (
        <Spans spans={b.spans} base={body} />
      );
    case "h":
      return <Spans spans={b.spans} base={{ ...body, ...(HEAD[b.level] ?? HEAD[3]) }} />;
    case "li":
      return (
        <View style={{ flexDirection: "row", gap: space(1.5), paddingLeft: b.depth * space(4) + (b.quote ? space(3) : 0) }}>
          {b.checked != null ? (
            <View style={{ height: type.chat.lineHeight, justifyContent: "center", marginRight: space(0.5) }}>
              <Check on={b.checked} ink={color.sub} mark={color.his} />
            </View>
          ) : (
            <Text style={{ ...body, color: color.sub, minWidth: b.ordered ? space(5) : space(3) }}>{b.ordered ? `${b.n}.` : "•"}</Text>
          )}
          <View style={{ flexShrink: 1, minWidth: 0 }}>
            <Spans spans={b.spans} base={{ ...body, ...(b.checked ? { color: color.sub, textDecorationLine: "line-through" } : null) }} />
          </View>
        </View>
      );
    case "code":
      return <Code text={b.text} />;
    case "table":
      return <Table head={b.head} rows={b.rows} ink={ink} />;
    case "hr":
      return <View style={{ height: 1, backgroundColor: color.hisLine }} />;
  }
}

/** Code on a darker panel that scrolls sideways. */
export function Code({ text }: { text: string }) {
  const selectable = useContext(Selectable);
  return (
    <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ flexGrow: 0, backgroundColor: color.raised, borderRadius: radius.field }} contentContainerStyle={{ paddingHorizontal: space(3), paddingVertical: space(2.5) }}>
      <Text selectable={selectable} style={{ fontFamily: MONO, fontSize: 13, lineHeight: 19, color: color.text }}>
        {text}
      </Text>
    </ScrollView>
  );
}

/** How wide each column of a table is, from its longest cell and the system's font size. */
export function columns(rows: string[][]): number[] {
  const out: number[] = [];
  const scale = PixelRatio.getFontScale();
  for (const row of rows) row.forEach((c, i) => (out[i] = Math.max(out[i] ?? 0, Math.min(190 * scale, Math.max(48, c.length * 9.2 * scale + space(3))))));
  return out;
}

const words = (spans: Span[]) => spans.map((s) => s.text).join("");

function Table({ head, rows, ink }: { head: Span[][]; rows: Span[][][]; ink: string }) {
  const widths = columns([head, ...rows].map((r) => r.map(words)));
  const cell = (spans: Span[], i: number, strong: boolean) => (
    <View key={i} style={{ width: widths[i], paddingVertical: space(1.5), paddingRight: space(3) }}>
      <Spans spans={spans} base={{ color: strong ? ink : color.sub, fontFamily: strong ? font.heavy : font.regular, ...type.sub }} />
    </View>
  );
  return (
    <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ flexGrow: 0 }}>
      <View>
        <View style={{ flexDirection: "row", borderBottomWidth: 1, borderBottomColor: color.hisLine }}>{head.map((c, i) => cell(c, i, true))}</View>
        {rows.map((r, k) => (
          <View key={k} style={{ flexDirection: "row", borderBottomWidth: k === rows.length - 1 ? 0 : 1, borderBottomColor: color.hisLine }}>
            {r.map((c, i) => cell(c, i, false))}
          </View>
        ))}
      </View>
    </ScrollView>
  );
}

/** Space above a block: a list holds together, a heading stands off what came before it. */
function above(b: Md, before: Md | undefined): number {
  if (!before) return 0;
  if (b.type === "li" && before.type === "li" && (b.depth || before.depth || (b.ordered === before.ordered && (b.checked == null) === (before.checked == null)))) return space(1);
  if (b.type === "h") return space(4);
  return space(2.5);
}

/** Markdown drawn as type and hairlines, inside his bubble. */
export const Markdown = memo(function Markdown({ text, ink = color.text }: { text: string; ink?: string }) {
  const blocks = useMemo(() => parse(text), [text]);
  return (
    <View>
      {blocks.map((b, i) => (
        <View key={i} style={{ marginTop: above(b, blocks[i - 1]) }}>
          <Block b={b} ink={ink} />
        </View>
      ))}
    </View>
  );
});
