import { createContext, memo, useContext, useMemo, useRef } from "react";
import { Linking, PixelRatio, Platform, Text, View, type TextStyle } from "react-native";
// Gesture handler's scroll view takes a sideways drag before the drawer's swipe can.
import { ScrollView } from "react-native-gesture-handler";

import { hasKanji, segments, walk, type Pair, type Piece } from "../furigana";
import { type Grown, grow, type Md, type Span } from "../markdown";
import { inked, type Paint } from "../paint";
import { color, font, radius, space, type } from "../tokens";
import { readings, useReadings } from "../useReadings";
import { Check } from "./Icon";
import { rubySize } from "./rubySize";
import { Parts, Pieces } from "./Words";
import type { Cut } from "../lookup";
import { useCuts, useCutsOf } from "../useWords";

const MONO = Platform.select({ android: "monospace", ios: "Menlo", default: "ui-monospace, monospace" });

/** Whether text can be selected. The conversation turns it off on a phone, where a long press opens the line's menu, which copies. */
export const Selectable = createContext(true);

const open = (url: string) => void Linking.openURL(url).catch(() => undefined);

type Marks = { pieces: (Piece[] | null)[] | null; reserve: boolean; cuts?: (Cut[] | null)[] };

const NONE: Marks = { pieces: null, reserve: false };

export function reserved(base: TextStyle, reserve: boolean): TextStyle {
  if (!reserve) return base;
  const size = base.fontSize ?? 16;
  const line = base.lineHeight ?? Math.round(size * 1.5);
  return { ...base, lineHeight: line + rubySize(size, line).extra };
}

/** A line with the readings over its kanji: the ones it came with, else the hub's. paint is how the hub draws it, when it says. */
export function RubyText({ text, known: given, paint, style, selectable }: { text: string; known?: Pair[] | null; paint?: Paint | null; style: TextStyle; selectable?: boolean }) {
  const known = given ?? paint?.ruby;
  const asked = useReadings(known ? "" : text);
  const pairs = known ?? asked.pairs;
  const expect = known ? known.length > 0 : asked.expect;
  const pieces = useMemo(() => {
    const plain = pairs ? segments(text, pairs).pieces : null;
    return paint?.marks.length ? inked(plain ?? [{ text }], paint.marks) : plain;
  }, [text, pairs, paint]);
  const cuts = useCuts(text);
  return (
    <Text selectable={selectable} style={reserved(style, expect)}>
      {cuts ? <Parts pieces={pieces ?? [{ text }]} cuts={cuts} painted={paint !== undefined} style={style} /> : pieces ? <Pieces pieces={pieces} style={style} /> : text}
    </Text>
  );
}

function Spans({ spans, base: plainBase, marks = NONE }: { spans: Span[]; base: TextStyle; marks?: Marks }) {
  const selectable = useContext(Selectable);
  const base = reserved(plainBase, marks.reserve);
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
        const pieces = marks.pieces?.[i];
        const cuts = s.link || s.code ? null : (marks.cuts?.[i] ?? null);
        return (
          <Text key={i} style={style} onPress={s.link ? () => open(s.link!) : undefined} accessibilityRole={s.link ? "link" : undefined}>
            {cuts ? <Parts pieces={pieces ?? [{ text: s.text }]} cuts={cuts} style={{ ...plainBase, ...style }} /> : pieces ? <Pieces pieces={pieces} style={{ ...plainBase, ...style }} /> : s.text}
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

const UNMARKED: Marks[] = [];

const Block = memo(function Block({ b, ink, marks: given, open: writing }: { b: Md; ink: string; marks: Marks[]; open: boolean }) {
  const marks = useMemo(() => (writing ? spanLists(b).map((spans): Marks => (kanjiIn(spans) ? { pieces: null, reserve: true } : NONE)) : given), [writing, b, given]);
  const m = marks[0] ?? NONE;
  const body: TextStyle = { color: ink, fontFamily: font.regular, ...type.chat };
  switch (b.type) {
    case "p":
      return b.quote ? (
        <View style={{ borderLeftWidth: 3, borderLeftColor: color.hisLine, paddingLeft: space(3) }}>
          <Spans spans={b.spans} base={{ ...body, color: color.sub }} marks={m} />
        </View>
      ) : (
        <Spans spans={b.spans} base={body} marks={m} />
      );
    case "h":
      return <Spans spans={b.spans} base={{ ...body, ...(HEAD[b.level] ?? HEAD[3]) }} marks={m} />;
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
            <Spans spans={b.spans} base={{ ...body, ...(b.checked ? { color: color.sub, textDecorationLine: "line-through" } : null) }} marks={m} />
          </View>
        </View>
      );
    case "code":
      return <Code text={b.text} />;
    case "table":
      return <Table head={b.head} rows={b.rows} ink={ink} marks={marks} />;
    case "hr":
      return <View style={{ height: 1, backgroundColor: color.hisLine }} />;
  }
});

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

function Table({ head, rows, ink, marks }: { head: Span[][]; rows: Span[][][]; ink: string; marks: Marks[] }) {
  const widths = columns([head, ...rows].map((r) => r.map(words)));
  const at = (row: number, i: number) => marks[row === 0 ? i : head.length + rows.slice(0, row - 1).reduce((n, r) => n + r.length, 0) + i];
  const cell = (spans: Span[], i: number, strong: boolean, row: number) => (
    <View key={i} style={{ width: widths[i], paddingVertical: space(1.5), paddingRight: space(3) }}>
      <Spans spans={spans} base={{ color: strong ? ink : color.sub, fontFamily: strong ? font.heavy : font.regular, ...type.sub }} marks={at(row, i)} />
    </View>
  );
  return (
    <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ flexGrow: 0 }}>
      <View>
        <View style={{ flexDirection: "row", borderBottomWidth: 1, borderBottomColor: color.hisLine }}>{head.map((c, i) => cell(c, i, true, 0))}</View>
        {rows.map((r, k) => (
          <View key={k} style={{ flexDirection: "row", borderBottomWidth: k === rows.length - 1 ? 0 : 1, borderBottomColor: color.hisLine }}>
            {r.map((c, i) => cell(c, i, false, k + 1))}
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

export const Markdown = memo(function Markdown({ text, ink = color.text, live = false }: { text: string; ink?: string; live?: boolean }) {
  const grown = useRef<Grown | null>(null);
  const blocks = useMemo(() => (grown.current = grow(grown.current, text)).blocks, [text]);
  const { pairs, expect } = useReadings(live ? "" : text);
  const lists = useMemo(() => (live ? null : blocks.map(spanLists)), [blocks, live]);
  const spanTexts = useMemo(() => (lists ?? []).flat(2).map((s) => (s.code || s.link ? "" : s.text)), [lists]);
  const cuts = useCutsOf(spanTexts);
  const marks = useMemo(() => {
    if (!lists || (!pairs && !expect && !cuts.some(Boolean))) return null;
    const flat = walk(lists.flat(), pairs);
    let at = 0;
    let span = 0;
    return lists.map((ls) =>
      ls.map((spans): Marks => {
        const pieces = flat[at++];
        const own = spans.map(() => cuts[span++]);
        return { pieces: pieces.some(Boolean) ? pieces : null, reserve: expect && kanjiIn(spans), cuts: own };
      }),
    );
  }, [lists, pairs, expect, cuts]);
  return (
    <View>
      {blocks.map((b, i) => (
        <View key={i} style={{ marginTop: above(b, blocks[i - 1]) }}>
          <Block b={b} ink={ink} marks={marks?.[i] ?? UNMARKED} open={live && readings.available !== false} />
        </View>
      ))}
    </View>
  );
});

const kanjiIn = (spans: Span[]) => spans.some((s) => !s.code && hasKanji(s.text));

function spanLists(b: Md): Span[][] {
  if (b.type === "p" || b.type === "h" || b.type === "li") return [b.spans];
  if (b.type === "table") return [...b.head, ...b.rows.flat()];
  return [];
}
