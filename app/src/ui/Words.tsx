import { createContext, useContext, useEffect, useMemo, useRef, useState } from "react";
import { BackHandler, type GestureResponderEvent, Platform, Pressable, Text, useWindowDimensions, View, type TextStyle } from "react-native";

import type { Piece } from "../furigana";
import { type Cut, place, splitPieces, type Standing } from "../lookup";
import { useChosenPersona } from "../persona";
import type { Colour } from "../practice";
import { ears } from "../practiceVoice";
import { colourOfCut, standingOf } from "../practiceWords";
import { S } from "../strings";
import { color, font, learned, radius, space, type } from "../tokens";
import { reloadPracticeWords, usePracticeWords, useWordColours } from "../usePracticeWords";
import { engine } from "../useEngine";
import { popup, remember, useDetail, useOpened } from "../useWords";
import { Speaker, Stop } from "./Icon";
import { PitchSteps } from "./PitchSteps";
import { Ruby } from "./Ruby";
import { Tip } from "./Tip";

const T = S.practice.io;
const WIDTH = 300;
const NONE = new Map<string, Colour>();
const DOT: Record<Colour, string> = { ...learned, new: color.dim };
const INK: Record<Colour, string> = { ...learned, new: color.sub };
/** One of his learned words marked in a text: underlined in its colour. Android draws an underline only in the text's own
 * colour, so there the word gets a faint wash of its colour in place of the line. */
const marked = (colour: Colour): TextStyle =>
  Platform.OS === "android" ? { backgroundColor: `${DOT[colour]}2e` } : { textDecorationLine: "underline", textDecorationColor: DOT[colour], textDecorationStyle: "solid" };

function Pieces({ pieces, style, onPress }: { pieces: Piece[]; style: TextStyle; onPress?: (e: GestureResponderEvent) => void }) {
  return (
    <>
      {pieces.map((p, k) => ("base" in p ? <Ruby key={k} base={p.base} ruby={p.ruby} style={style} onPress={onPress} /> : p.text))}
    </>
  );
}

/** Text a person is selecting is not a tap: a click that ends a drag over words must not open one. */
const selecting = () => Platform.OS === "web" && typeof window !== "undefined" && !!window.getSelection?.()?.toString();

function Word({ cut, pieces, style, colour }: { cut: Cut; pieces: Piece[]; style: TextStyle; colour: Colour | null }) {
  const open = (e: GestureResponderEvent) => {
    if (selecting()) return;
    const n = e.nativeEvent;
    popup.open(cut, { x: n.pageX ?? n.locationX ?? 0, y: n.pageY ?? n.locationY ?? 0 });
  };
  return (
    <Text onPress={open} suppressHighlighting style={colour ? marked(colour) : undefined}>
      <Pieces pieces={pieces} style={style} onPress={Platform.OS === "web" ? undefined : open} />
    </Text>
  );
}

/** Whether his learned words are marked in their colour here: everywhere but the practice room, whose own cards say it. */
export const MarkWords = createContext(true);

/** The pieces of a text, with each word that can be opened a tap target. Without the words it is the pieces. */
export function Parts({ pieces, cuts, style }: { pieces: Piece[]; cuts: Cut[] | null; style: TextStyle }) {
  const groups = useMemo(() => splitPieces(pieces, cuts), [pieces, cuts]);
  const mark = useContext(MarkWords);
  const all = useWordColours();
  const colours = mark ? all : NONE;
  return (
    <>
      {groups.map((g, i) =>
        g.cut ? <Word key={i} cut={g.cut} pieces={g.pieces} style={style} colour={g.cut.kind === "word" ? colourOfCut(colours, g.cut) : null} /> : <Pieces key={i} pieces={g.pieces} style={style} />,
      )}
    </>
  );
}

/** Where the word stands in his practice: its colour, and for yellow and red the days it has of those it needs for green. */
function Standing({ of }: { of: Standing }) {
  const bars = (of.colour === "yellow" || of.colour === "red") && of.need > 0;
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: space(2) }}>
      <View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: DOT[of.colour] }} />
      <Text style={{ color: INK[of.colour], fontFamily: font.heavy, ...type.sub }}>{S.practice.colour[of.colour]}</Text>
      {bars ? (
        <Tip tip={T.wordDays(of.days, of.need)} tint={false} style={{ flexDirection: "row", gap: space(1), paddingVertical: space(1) }}>
          <View accessible accessibilityLabel={T.wordDays(of.days, of.need)} style={{ flexDirection: "row", gap: space(1) }}>
            {Array.from({ length: of.need }, (_, i) => (
              <View key={i} style={{ width: 6, height: 14, borderRadius: 3, backgroundColor: i < of.days ? DOT[of.colour] : color.line }} />
            ))}
          </View>
        </Tip>
      ) : null}
    </View>
  );
}

const pillStyle = ({ pressed, hovered }: { pressed: boolean; hovered: boolean }) =>
  ({ alignSelf: "flex-start", minHeight: 40, flexDirection: "row", alignItems: "center", gap: space(1.5), justifyContent: "center", paddingHorizontal: space(3.5), borderRadius: radius.control, backgroundColor: pressed || hovered ? color.hisLine : color.press }) as const;

function Card({ cut }: { cut: Cut }) {
  const got = useDetail(cut);
  const [shown, setShown] = useState(false);
  const [playing, setPlaying] = useState(false);
  const [adding, setAdding] = useState<"no" | "busy" | "failed">("no");
  const persona = useChosenPersona();
  const d = got.detail;
  // His list as it is now outranks what the hub said when the word was first opened: the card keeps no colour from back then.
  const live = standingOf(usePracticeWords(), cut);
  const standing = live ?? d.practice;
  const reading = d.reading && d.reading !== cut.surface ? d.reading : "";
  const say = () => {
    if (playing) return ears.hush();
    setPlaying(true);
    void ears.replay(cut.surface, persona).finally(() => setPlaying(false));
  };
  const sounding = useRef(false);
  sounding.current = playing;
  useEffect(() => () => void (sounding.current && ears.hush()), []);
  const add = async () => {
    setAdding("busy");
    const ok = await engine.addPracticeWord(d.lemma || cut.surface, d.reading, d.meaning ?? "");
    setAdding(ok ? "no" : "failed");
    if (!ok) return;
    remember(cut, { ...d, practice: { colour: "new", days: 0, need: 0 } });
    reloadPracticeWords();
  };
  return (
    <View style={{ gap: space(3) }}>
      <View style={{ gap: space(0.5) }}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: space(2) }}>
          <Text style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.medium, fontSize: 30, lineHeight: 38 }}>{cut.surface}</Text>
          {ears.can.say ? (
            <Tip
              onPress={say}
              label={T.wordPlay}
              tip={T.wordPlay}
              tint={false}
              style={({ pressed, hovered }) => ({ width: 44, height: 44, borderRadius: 22, alignItems: "center", justifyContent: "center", backgroundColor: playing ? color.text : pressed || hovered ? color.hisLine : color.press })}
            >
              {playing ? <Stop ink={color.bg} /> : <Speaker ink={color.sub} />}
            </Tip>
          ) : null}
        </View>
        {reading ? (
          <Text style={{ color: color.sub, fontFamily: font.medium, ...type.body }}>{reading}</Text>
        ) : !d.reading ? (
          <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub }}>{got.status === "loading" ? T.wordLoading : T.wordNoReading}</Text>
        ) : null}
      </View>
      {got.status === "failed" ? <Text style={{ color: color.attention, fontFamily: font.regular, ...type.sub }}>{T.wordLookupFailed}</Text> : null}
      {standing ? <Standing of={standing} /> : null}
      {got.status === "ready" ? (
        d.pitch ? (
          <PitchSteps phrases={d.pitch} ink={color.sub} label={T.wordPitch} room={WIDTH - space(10)} size={16} />
        ) : (
          <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub }}>{T.wordNoPitch}</Text>
        )
      ) : got.status === "loading" ? (
        <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub }}>{T.wordLoading}</Text>
      ) : null}
      {got.status !== "loading" ? (
        shown ? (
          <View style={{ gap: space(2) }}>
            <Text selectable style={{ color: d.meaning ? color.text : color.dim, fontFamily: font.regular, ...type.body }}>
              {d.meaning ?? T.wordNoMeaning}
            </Text>
            <Tip onPress={() => setShown(false)} label={T.wordHide} tint={false} style={pillStyle}>
              <Text style={{ color: color.text, fontFamily: font.medium, ...type.body }}>{T.wordHide}</Text>
            </Tip>
          </View>
        ) : (
          <Tip onPress={() => setShown(true)} label={T.wordShow} tint={false} style={pillStyle}>
            <Text style={{ color: color.text, fontFamily: font.medium, ...type.body }}>{T.wordShow}</Text>
          </Tip>
        )
      ) : null}
      {got.status === "ready" && standing === null ? (
        <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: space(2) }}>
          <Tip onPress={() => void add()} disabled={adding === "busy"} label={T.wordAdd} tint={false} style={pillStyle}>
            <View style={{ width: 10, height: 10, borderRadius: 5, borderWidth: 1.5, borderColor: color.dim }} />
            <Text style={{ color: color.text, fontFamily: font.medium, ...type.body }}>{adding === "busy" ? T.wordAdding : T.wordAdd}</Text>
          </Tip>
          {adding === "failed" ? <Text style={{ color: color.attention, fontFamily: font.regular, ...type.sub }}>{T.wordAddFailed}</Text> : null}
        </View>
      ) : null}
    </View>
  );
}

/** The one small popup of a tapped word, over the whole app, near the tap. A tap anywhere else or back closes it. */
export function WordPopupHost() {
  const opened = useOpened();
  const screen = useWindowDimensions();
  const [measured, setSize] = useState<{ n: number; w: number; h: number } | null>(null);
  const n = opened?.n ?? 0;
  const size = measured?.n === n ? measured : null;
  useEffect(() => {
    if (!opened) return;
    if (Platform.OS === "web") {
      const key = (e: KeyboardEvent) => e.key === "Escape" && popup.close();
      window.addEventListener("keydown", key);
      return () => window.removeEventListener("keydown", key);
    }
    const sub = BackHandler.addEventListener("hardwareBackPress", () => popup.close());
    return () => sub.remove();
  }, [opened]);
  if (!opened) return null;
  const width = Math.min(WIDTH, screen.width - space(6));
  const at = size ? place(opened.tap, size, { w: screen.width, h: screen.height }) : { left: 0, top: 0 };
  return (
    <View pointerEvents="box-none" style={{ position: "absolute", left: 0, top: 0, right: 0, bottom: 0, zIndex: 50 }}>
      <Pressable onPress={() => popup.close()} accessibilityRole="button" accessibilityLabel={T.wordClose} style={{ position: "absolute", left: 0, top: 0, right: 0, bottom: 0 }} />
      <View
        key={n}
        onLayout={(e) => setSize({ n, w: e.nativeEvent.layout.width, h: e.nativeEvent.layout.height })}
        style={{
          position: "absolute",
          left: at.left,
          top: at.top,
          width,
          opacity: size ? 1 : 0,
          padding: space(4),
          borderRadius: radius.card,
          backgroundColor: color.raised,
          borderWidth: 1,
          borderColor: color.hisLine,
          elevation: 12,
          shadowColor: "#000",
          shadowOpacity: 0.45,
          shadowRadius: 20,
          shadowOffset: { width: 0, height: 8 },
        }}
      >
        <Card cut={opened.cut} />
      </View>
    </View>
  );
}
