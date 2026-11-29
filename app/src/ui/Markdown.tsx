import { memo, useMemo } from "react";
import { Linking, Platform, ScrollView, Text, View, type TextStyle } from "react-native";

import { parse, type Md, type Span } from "../markdown";
import { color, font, space, type } from "../tokens";

const MONO = Platform.select({ android: "monospace", ios: "Menlo", default: "ui-monospace, monospace" });

const open = (url: string) => void Linking.openURL(url).catch(() => undefined);

function Spans({ spans, base }: { spans: Span[]; base: TextStyle }) {
  return (
    <Text style={base} selectable>
      {spans.map((s, i) => {
        const style: TextStyle = {
          ...(s.bold ? { fontFamily: font.heavy } : null),
          ...(s.italic ? { fontStyle: "italic" } : null),
          ...(s.strike ? { textDecorationLine: "line-through" } : null),
          ...(s.code ? { fontFamily: MONO, fontSize: (base.fontSize ?? 15) - 1, color: color.sub } : null),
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
  1: { fontFamily: font.heavy, ...type.title },
  2: { fontFamily: font.heavy, fontSize: 18, lineHeight: 23 },
  3: { fontFamily: font.heavy, ...type.body },
};

function Block({ b, ink }: { b: Md; ink: string }) {
  const body: TextStyle = { color: ink, fontFamily: font.regular, ...type.body };
  switch (b.type) {
    case "p":
      return b.quote ? (
        <View style={{ borderLeftWidth: 2, borderLeftColor: color.line, paddingLeft: space(3) }}>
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
          <Text style={{ ...body, color: color.dim, minWidth: b.ordered ? space(5) : space(3) }}>{b.checked != null ? (b.checked ? "☑" : "☐") : b.ordered ? `${b.n}.` : "•"}</Text>
          <View style={{ flex: 1, minWidth: 0 }}>
            <Spans spans={b.spans} base={{ ...body, ...(b.checked ? { color: color.sub, textDecorationLine: "line-through" } : null) }} />
          </View>
        </View>
      );
    case "code":
      return (
        <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ borderLeftWidth: 2, borderLeftColor: color.line }} contentContainerStyle={{ paddingLeft: space(3) }}>
          <Text selectable style={{ fontFamily: MONO, fontSize: 13, lineHeight: 18, color: color.sub }}>
            {b.text}
          </Text>
        </ScrollView>
      );
    case "table":
      return <Table head={b.head} rows={b.rows} ink={ink} />;
    case "hr":
      return <View style={{ height: 1, backgroundColor: color.line }} />;
  }
}

function Table({ head, rows, ink }: { head: Span[][]; rows: Span[][][]; ink: string }) {
  const cell = (spans: Span[], i: number, strong: boolean) => (
    <View key={i} style={{ width: 132, paddingVertical: space(1.5), paddingRight: space(3) }}>
      <Spans spans={spans} base={{ color: strong ? ink : color.sub, fontFamily: strong ? font.medium : font.regular, ...type.sub }} />
    </View>
  );
  return (
    <ScrollView horizontal showsHorizontalScrollIndicator={false}>
      <View>
        <View style={{ flexDirection: "row", borderBottomWidth: 1, borderBottomColor: color.line }}>{head.map((c, i) => cell(c, i, true))}</View>
        {rows.map((r, k) => (
          <View key={k} style={{ flexDirection: "row", borderBottomWidth: k === rows.length - 1 ? 0 : 1, borderBottomColor: color.line }}>
            {r.map((c, i) => cell(c, i, false))}
          </View>
        ))}
      </View>
    </ScrollView>
  );
}

/** Markdown drawn as type and hairlines, the way the rest of the app looks. */
export const Markdown = memo(function Markdown({ text, ink = color.text }: { text: string; ink?: string }) {
  const blocks = useMemo(() => parse(text), [text]);
  return (
    <View style={{ gap: space(2) }}>
      {blocks.map((b, i) => (
        <Block key={i} b={b} ink={ink} />
      ))}
    </View>
  );
});
