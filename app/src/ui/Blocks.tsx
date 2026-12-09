import { memo, useContext, useState, type ReactNode } from "react";
import { Image, Linking, Platform, Pressable, Text, View } from "react-native";
// Gesture handler's scroll view takes a sideways drag before the drawer's swipe can.
import { ScrollView } from "react-native-gesture-handler";

import { fromQuestion, settledLine } from "../asks";
import type { Block, Question } from "../engine/wire";
import { S } from "../strings";
import { color, font, space, state, type } from "../tokens";
import { engine } from "../useEngine";
import { AskRow, Chip } from "./Ask";
import { bubble } from "./Bubble";
import { FlightCard } from "./Flight";
import { MailCard } from "./Mail";
import { Code, columns } from "./Markdown";
import { BlockSection } from "./section";
import { useStored } from "./Stored";
import { Viewer } from "./Viewer";

type B = Block & Record<string, unknown>;

const MONO = Platform.select({ android: "monospace", ios: "Menlo", default: "ui-monospace, monospace" });
const str = (v: unknown) => (typeof v === "string" ? v : v == null ? "" : String(v));
const num = (v: unknown) => (typeof v === "number" ? v : Number(v) || 0);
const arr = <T = B,>(v: unknown): T[] => (Array.isArray(v) ? (v as T[]) : []);

const body = { color: color.text, fontFamily: font.regular, ...type.body } as const;
const quiet = { color: color.sub, fontFamily: font.regular, ...type.sub } as const;
const small = { color: color.sub, fontFamily: font.medium, ...type.small } as const;

function Title({ text }: { text: string }) {
  return text ? <Text style={{ color: color.text, fontFamily: font.heavy, ...type.body }}>{text}</Text> : null;
}

function QuestionBlock({ b }: { b: B }) {
  const q = b as unknown as Question;
  const open = !q.state || q.state === "pending";
  const shape = [bubble(false, true), { width: "94%", borderWidth: 2, borderColor: open ? color.attention : color.his }] as const;
  if (open)
    return (
      <View style={shape}>
        <AskRow ask={fromQuestion(q)} showKind={false} />
      </View>
    );
  return (
    <View style={[...shape, { gap: space(1) }]}>
      <Text style={{ ...body, color: color.sub }}>{q.question}</Text>
      <Text style={small}>{settledLine(q)}</Text>
    </View>
  );
}

function Readout({ b }: { b: B }) {
  return (
    <View style={{ gap: space(2) }}>
      <Title text={str(b.title)} />
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(5) }}>
        {arr(b.cells).map((c, i) => (
          <View key={i} style={{ minWidth: 0 }}>
            <Text style={{ color: color.text, fontFamily: font.display, ...type.title }}>{str(c.v)}</Text>
            <Text style={small}>{str(c.k)}</Text>
          </View>
        ))}
      </View>
    </View>
  );
}

function CodeBlock({ b }: { b: B }) {
  return (
    <View style={{ gap: space(1) }}>
      {b.lang ? <Text style={small}>{str(b.lang)}</Text> : null}
      <Code text={str(b.code)} />
    </View>
  );
}

function Diff({ b }: { b: B }) {
  const lines = str(b.diff).split("\n");
  return (
    <View style={{ gap: space(1) }}>
      <Title text={str(b.title)} />
      <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ flexGrow: 0 }}>
        <View>
          {lines.map((l, i) => (
            <Text
              key={i}
              style={{ fontFamily: MONO, fontSize: 12, lineHeight: 17, color: l.startsWith("+") ? state.speaking : l.startsWith("-") ? state.trouble : color.sub }}
            >
              {l || " "}
            </Text>
          ))}
        </View>
      </ScrollView>
    </View>
  );
}

function Table({ b }: { b: B }) {
  const head = arr<string>(b.head);
  const rows = arr<unknown[]>(b.rows);
  const widths = columns([head, ...rows.map((r) => arr(r))].map((r) => r.map(str)));
  const cell = (v: unknown, i: number, strong: boolean) => (
    <Text key={i} style={{ width: widths[i], paddingVertical: space(1.5), paddingRight: space(3), ...(strong ? { color: color.text, fontFamily: font.medium, ...type.sub } : quiet) }}>
      {str(v)}
    </Text>
  );
  return (
    <View style={{ gap: space(1) }}>
      <Title text={str(b.title)} />
      <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ flexGrow: 0 }}>
        <View>
          {head.length ? <View style={{ flexDirection: "row", borderBottomWidth: 1, borderBottomColor: color.hisLine }}>{head.map((c, i) => cell(c, i, true))}</View> : null}
          {rows.map((r, k) => (
            <View key={k} style={{ flexDirection: "row", borderBottomWidth: k === rows.length - 1 ? 0 : 1, borderBottomColor: color.hisLine }}>
              {arr(r).map((c, i) => cell(c, i, false))}
            </View>
          ))}
        </View>
      </ScrollView>
    </View>
  );
}

function Rows({ title, items }: { title: string; items: { title: string; detail?: string; trailing?: string; url?: string }[] }) {
  return (
    <View>
      <Title text={title} />
      {items.map((it, i) => (
        <Pressable
          key={i}
          disabled={!it.url}
          onPress={() => it.url && void Linking.openURL(it.url).catch(() => undefined)}
          style={{ flexDirection: "row", gap: space(3), paddingVertical: space(2), borderTopWidth: i === 0 && !title ? 0 : 1, borderTopColor: color.hisLine }}
        >
          <View style={{ flex: 1, minWidth: 0 }}>
            <Text style={{ ...body, fontFamily: font.medium }}>{it.title}</Text>
            {it.detail ? <Text style={quiet}>{it.detail}</Text> : null}
          </View>
          {it.trailing ? <Text style={quiet}>{it.trailing}</Text> : null}
        </Pressable>
      ))}
    </View>
  );
}

function Picture({ b }: { b: B }) {
  const [ratio, setRatio] = useState(4 / 3);
  const file = str(b.file);
  const stored = useStored(file || null);
  const src = file ? stored.source : b.url ? { uri: str(b.url) } : null;
  const [full, setFull] = useState(false);
  if (!src) return null;
  const label = str(b.caption) || str(b.title) || S.picture.untitled;
  return (
    <View style={{ gap: space(1) }}>
      <Pressable onPress={() => setFull(true)} accessibilityRole="imagebutton" accessibilityLabel={label}>
        <Image
          source={src}
          onLoad={(e) => {
            stored.onLoad();
            const { width, height } = e.nativeEvent.source ?? {};
            if (width && height) setRatio(width / height);
          }}
          style={{ width: "100%", aspectRatio: ratio, borderRadius: 6, backgroundColor: color.raised }}
          resizeMode="contain"
          accessibilityLabel={label}
        />
      </Pressable>
      {full ? <Viewer source={src} label={label} ratio={ratio} onClose={() => setFull(false)} /> : null}
      {b.caption ? <Text style={quiet}>{str(b.caption)}</Text> : null}
    </View>
  );
}

function Progress({ b }: { b: B }) {
  const value = num(b.value);
  const max = num(b.max);
  const frac = max > 0 ? Math.min(1, Math.max(0, value / max)) : 0;
  return (
    <View style={{ gap: space(1.5) }}>
      <View style={{ flexDirection: "row", justifyContent: "space-between", gap: space(3) }}>
        <Text style={{ ...body, fontFamily: font.medium, flex: 1 }}>{str(b.label)}</Text>
        <Text style={quiet}>
          {value} / {max}
        </Text>
      </View>
      <View style={{ height: 6, borderRadius: 3, backgroundColor: color.hisLine }}>
        <View style={{ width: `${frac * 100}%`, height: 6, borderRadius: 3, backgroundColor: color.text }} />
      </View>
      {b.caption ? <Text style={small}>{str(b.caption)}</Text> : null}
    </View>
  );
}

function Stats({ b }: { b: B }) {
  return (
    <Readout b={{ kind: "readout", title: str(b.title), cells: arr(b.items).map((it) => ({ v: `${str(it.value)}${it.unit ? ` ${str(it.unit)}` : ""}`, k: str(it.label) })) }} />
  );
}

/** Buttons from a reply. What a tap did, or why it did nothing, shows under them. */
function Actions({ b }: { b: B }) {
  const section = useContext(BlockSection);
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState<{ text: string; failed: boolean } | null>(null);
  const tap = async (it: B) => {
    if (it.act && typeof it.act === "object") {
      setBusy(true);
      const out = await engine.act(it.act as Record<string, unknown>);
      setBusy(false);
      setSaid("error" in out ? { text: out.error, failed: true } : out.message ? { text: out.message, failed: false } : null);
    } else if (it.say && it.send !== false) void engine.send(str(it.say), section);
  };
  return (
    <View style={{ gap: space(1.5) }}>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(2) }}>
        {arr(b.items).map((it, i) => (
          <Chip key={i} label={str(it.label)} onBubble disabled={busy} onPress={() => void tap(it)} />
        ))}
      </View>
      {said ? <Text style={{ ...quiet, color: said.failed ? state.trouble : color.sub }}>{said.text}</Text> : null}
    </View>
  );
}

function Notice({ b }: { b: B }) {
  return (
    <View style={{ gap: space(0.5) }}>
      {b.title ? <Text style={small}>{str(b.title)}</Text> : null}
      <Text style={{ ...quiet, color: b.tone === "fail" ? state.trouble : color.sub }}>{str(b.text)}</Text>
    </View>
  );
}

const KINDS: Record<string, (props: { b: B }) => ReactNode> = {
  question: QuestionBlock,
  readout: Readout,
  code: CodeBlock,
  diff: Diff,
  table: Table,
  list: ({ b }) => <Rows title={str(b.title)} items={arr(b.items).map((it) => ({ title: str(it.title), detail: str(it.detail), trailing: str(it.trailing), url: str(it.url) }))} />,
  places: ({ b }) => <Rows title={str(b.title)} items={arr(b.places).map((p) => ({ title: str(p.name), detail: str(p.address) || str(p.kind_label) }))} />,
  git: ({ b }) => <Rows title={str(b.title)} items={arr(b.commits).map((c) => ({ title: str(c.text), detail: str(c.kind), trailing: str(c.rtime) }))} />,
  artifact: ({ b }) => <Rows title={[str(b.title), str(b.version)].filter(Boolean).join(" ")} items={arr<string>(b.facts).map((f) => ({ title: str(f) }))} />,
  converter: ({ b }) => <Readout b={{ kind: "readout", title: str(b.title), cells: [{ v: str(b.rate), k: `${str(b.a)} to ${str(b.b)}` }] }} />,
  image: Picture,
  flight: FlightCard,
  mail: MailCard,
  progress: Progress,
  stats: Stats,
  actions: Actions,
  notice: Notice,
  html: ({ b }) => (b.title ? <Text style={small}>{str(b.title)}</Text> : null),
};

/** The blocks of a reply this app knows how to draw. */
export const drawn = (blocks: Block[]) => blocks.filter((b) => b && typeof b.kind === "string" && KINDS[b.kind]);

/** The blocks a reply carries, drawn as type and hairlines in his bubble; a question gets a bubble of its own. */
export const Blocks = memo(function Blocks({ blocks }: { blocks: Block[] }) {
  const shown = drawn(blocks);
  if (!shown.length) return null;
  return (
    <View style={{ gap: space(3) }}>
      {shown.map((b, i) => {
        const Kind = KINDS[b.kind];
        return <Kind key={(b as B).id ? String((b as B).id) : i} b={b as B} />;
      })}
    </View>
  );
});
