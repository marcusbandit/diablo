import * as Clipboard from "expo-clipboard";
import { Image } from "expo-image";
import { memo, useMemo, useState } from "react";
import { Linking, Platform, Pressable, ScrollView, StyleSheet, Text, View, type TextStyle } from "react-native";

import { HtmlView } from "../blocks/HtmlView";
import { fonts, size, sp, tint, useTheme } from "../theme";
import { IconButton, Label, Mono } from "../ui/parts";
import { Viewer } from "../ui/Viewer";
import { hasKanji, segments, walk, type Piece } from "./furigana";
import { parseMarkdown, type Align, type MdBlock, type Span } from "./parse";
import { Ruby } from "./Ruby";
import { rubySize } from "./rubySize";
import { useReadings } from "./useReadings";

export function openLink(url: string) {
  if (/^https?:\/\//i.test(url) || /^mailto:/i.test(url)) Linking.openURL(url).catch(() => undefined);
}

type Marks = { pieces: (Piece[] | null)[] | null; reserve: boolean };

const INLINE_BREAKS_SELECTION = Platform.OS !== "web";

function copyable(text: string, ruled: boolean, selectable: boolean | undefined) {
  if (!ruled || !INLINE_BREAKS_SELECTION) return { selectable };
  return selectable ? { selectable: false, onLongPress: () => void Clipboard.setStringAsync(text).catch(() => undefined) } : {};
}

const ruled = (pieces: (Piece[] | null)[] | null | undefined) => !!pieces?.some((p) => p?.some((x) => "base" in x));

const NONE: Marks = { pieces: null, reserve: false };

function reserved(base: TextStyle, reserve: boolean): TextStyle {
  if (!reserve) return base;
  const px = base.fontSize ?? 16;
  const line = base.lineHeight ?? Math.round(px * 1.5);
  return { ...base, lineHeight: line + rubySize(px, line).extra };
}

function Pieces({ pieces, style }: { pieces: Piece[]; style: TextStyle }) {
  return (
    <>
      {pieces.map((p, k) => ("base" in p ? <Ruby key={k} base={p.base} ruby={p.ruby} style={style} /> : p.text))}
    </>
  );
}

export function RubyText({ text, style, selectable }: { text: string; style: TextStyle; selectable?: boolean }) {
  const { pairs, expect } = useReadings(text);
  const pieces = useMemo(() => (pairs ? segments(text, pairs).pieces : null), [text, pairs]);
  return (
    <Text {...copyable(text, ruled([pieces]), selectable)} style={reserved(style, expect)}>
      {pieces ? <Pieces pieces={pieces} style={style} /> : text}
    </Text>
  );
}

/** Inline spans as one Text, so they wrap together. */
export function Spans({ spans, style, color, marks = NONE }: { spans: Span[]; style?: object; color?: string; marks?: Marks }) {
  const { c } = useTheme();
  const base = StyleSheet.flatten([{ fontFamily: fonts.reading, fontSize: size.normal, lineHeight: 24, color: color ?? c.ink }, style]) as TextStyle;
  return (
    <Text {...copyable(spans.map((s) => s.text).join(""), ruled(marks.pieces), true)} style={reserved(base, marks.reserve)}>
      {spans.map((s, i) => {
        const own = StyleSheet.flatten([
          s.bold ? { fontWeight: "700" as const } : null,
          s.italic ? { fontStyle: "italic" as const } : null,
          s.code ? { fontFamily: fonts.mono, fontSize: size.small + 1, backgroundColor: c.sunken } : null,
          s.strike ? { textDecorationLine: "line-through" as const } : null,
          s.link ? { color: c.accentInk, textDecorationLine: "underline" as const } : null,
        ]) as TextStyle;
        const pieces = marks.pieces?.[i];
        return (
          <Text key={i} onPress={s.link ? () => openLink(s.link!) : undefined} style={own}>
            {pieces ? <Pieces pieces={pieces} style={{ ...base, ...own }} /> : s.code ? ` ${s.text} ` : s.text}
          </Text>
        );
      })}
    </Text>
  );
}

export function CodeBlock({ code, lang, title }: { code: string; lang?: string | null; title?: string }) {
  const { c } = useTheme();
  const [copied, setCopied] = useState(false);
  const copy = () => {
    Clipboard.setStringAsync(code).catch(() => undefined);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };
  return (
    <View style={{ backgroundColor: c.sunken, borderLeftWidth: 2, borderLeftColor: c.tCode }}>
      <View style={{ flexDirection: "row", alignItems: "center", paddingLeft: sp(3) }}>
        <Label style={{ flex: 1 }} numberOfLines={1}>
          {title || lang || "code"}
        </Label>
        <IconButton icon={copied ? "check" : "copy"} label={copied ? "Copied" : "Copy"} onPress={copy} size={18} color={copied ? c.ok : c.muted} />
      </View>
      <ScrollView horizontal nestedScrollEnabled showsHorizontalScrollIndicator contentContainerStyle={{ paddingHorizontal: sp(3), paddingBottom: sp(3) }}>
        <Mono selectable>{code.replace(/\s+$/, "")}</Mono>
      </ScrollView>
    </View>
  );
}

const textAlign = (a: Align) => (a === "center" ? "center" : a === "right" ? "right" : "left");

/** A table that scrolls sideways. Each column is as wide as its longest cell needs, within limits. */
export function TableView({ header, rows, align, marks = [] }: { header: Span[][]; rows: Span[][][]; align?: Align[]; marks?: Marks[] }) {
  const { c } = useTheme();
  const columns = Math.max(header.length, ...rows.map((r) => r.length));
  const widths = Array.from({ length: columns }, (_, col) => {
    const longest = Math.max(
      ...[header, ...rows].map((r) => (r[col] ?? []).map((s) => s.text).join("").length),
      2,
    );
    return Math.min(Math.max(longest * 8 + 24, 72), 280);
  });
  const at = (r: number, col: number) => marks[r === 0 ? col : header.length + rows.slice(0, r - 1).reduce((n, x) => n + x.length, 0) + col];
  const row = (cells: Span[][], head: boolean, key: string | number, r: number) => (
    <View key={key} style={{ flexDirection: "row", borderBottomWidth: 1, borderBottomColor: head ? c.lineStrong : c.line }}>
      {widths.map((w, col) => (
        <View key={col} style={{ width: w, paddingHorizontal: sp(2), paddingVertical: sp(2) }}>
          <Spans
            spans={cells[col] ?? []}
            marks={col < cells.length ? at(r, col) : undefined}
            style={{ fontFamily: head ? fonts.titles : fonts.reading, fontSize: 15, lineHeight: 21, fontWeight: head ? "600" : "400", textAlign: textAlign(align?.[col] ?? "none") }}
          />
        </View>
      ))}
    </View>
  );
  return (
    <ScrollView horizontal nestedScrollEnabled showsHorizontalScrollIndicator style={{ flexGrow: 0 }}>
      <View style={{ borderLeftWidth: 2, borderLeftColor: c.tTable, backgroundColor: c.raised }}>
        {header.length ? row(header, true, "h", 0) : null}
        {rows.map((r, i) => row(r, false, i, i + 1))}
      </View>
    </ScrollView>
  );
}

function MdView({ block, marks }: { block: MdBlock; marks: Marks[] }) {
  const { c } = useTheme();
  const m = marks[0] ?? NONE;
  let body: React.ReactNode;
  switch (block.type) {
    case "heading": {
      const px = [24, 21, 18, 16, 16, 16][block.level - 1] ?? 16;
      body = <Spans spans={block.spans} style={{ fontFamily: fonts.titles, fontWeight: "700", fontSize: px, lineHeight: px + 8 }} marks={m} />;
      break;
    }
    case "paragraph":
      body = <Spans spans={block.spans} marks={m} />;
      break;
    case "item": {
      const mark = block.checked != null ? null : block.ordered ? `${block.number}.` : "•";
      body = (
        <View style={{ flexDirection: "row", paddingLeft: block.depth * 18, gap: sp(2) }}>
          {block.checked != null ? (
            <View style={{ paddingTop: 4 }}>
              <View
                style={{
                  width: 16,
                  height: 16,
                  borderWidth: 1.5,
                  borderColor: block.checked ? c.ok : c.lineStrong,
                  backgroundColor: block.checked ? tint(c.ok.startsWith("#") ? c.ok : "#63c7a4", 0.25) : "transparent",
                  alignItems: "center",
                  justifyContent: "center",
                }}
              >
                {block.checked ? <View style={{ width: 8, height: 8, backgroundColor: c.ok }} /> : null}
              </View>
            </View>
          ) : (
            <Text style={{ fontFamily: fonts.titles, fontSize: size.normal, lineHeight: 24, color: c.accentInk, minWidth: block.ordered ? 22 : 12 }}>{mark}</Text>
          )}
          <View style={{ flex: 1 }}>
            <Spans spans={block.spans} color={block.checked ? c.muted : undefined} style={block.checked ? { textDecorationLine: "line-through" } : undefined} marks={m} />
          </View>
        </View>
      );
      break;
    }
    case "code":
      body = <CodeBlock code={block.text} lang={block.lang} />;
      break;
    case "table":
      body = <TableView header={block.header} rows={block.rows} align={block.align} marks={marks} />;
      break;
    case "html":
      body = <HtmlView html={block.html} />;
      break;
    case "image":
      body = /^https?:\/\//i.test(block.url) ? (
        <Picture url={block.url} alt={block.alt} />
      ) : (
        <Label>{block.alt || "picture"}</Label>
      );
      break;
    case "rule":
      body = <View style={{ height: 1, backgroundColor: c.line, marginVertical: sp(1) }} />;
      break;
  }
  if (!block.quote) return <>{body}</>;
  return (
    <View style={{ borderLeftWidth: 3, borderLeftColor: c.lineStrong, paddingLeft: sp(3) * block.quote, opacity: 0.92 }}>{body}</View>
  );
}

function Picture({ url, alt }: { url: string; alt?: string }) {
  const { c } = useTheme();
  const [full, setFull] = useState(false);
  return (
    <>
      <Pressable onPress={() => setFull(true)} accessibilityRole="imagebutton" accessibilityLabel={alt}>
        <Image source={{ uri: url }} style={{ width: "100%", height: 220, backgroundColor: c.sunken }} contentFit="contain" accessibilityLabel={alt} />
      </Pressable>
      {full ? <Viewer source={{ uri: url }} label={alt} onClose={() => setFull(false)} /> : null}
    </>
  );
}

/** A reply's Markdown, drawn natively. */
export const Markdown = memo(function Markdown({ text }: { text: string }) {
  const blocks = useMemo(() => parseMarkdown(text), [text]);
  const { pairs, expect } = useReadings(text);
  const marks = useMemo(() => {
    const lists = blocks.map(spanLists);
    const flat = walk(lists.flat(), pairs);
    let at = 0;
    return lists.map((ls) =>
      ls.map((spans): Marks => {
        const pieces = flat[at++];
        return { pieces: pieces.some(Boolean) ? pieces : null, reserve: expect && spans.some((s) => !s.code && hasKanji(s.text)) };
      }),
    );
  }, [blocks, pairs, expect]);
  return (
    <View style={{ gap: sp(2.5) }}>
      {blocks.map((b, i) => (
        <MdView key={i} block={b} marks={marks[i]} />
      ))}
    </View>
  );
});

function spanLists(b: MdBlock): Span[][] {
  if (b.type === "paragraph" || b.type === "heading" || b.type === "item") return [b.spans];
  if (b.type === "table") return [...b.header, ...b.rows.flat()];
  return [];
}
