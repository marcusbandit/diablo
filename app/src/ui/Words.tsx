import { useEffect, useMemo, useState } from "react";
import { BackHandler, type GestureResponderEvent, Platform, Pressable, Text, useWindowDimensions, View, type TextStyle } from "react-native";

import type { Piece } from "../furigana";
import { type Cut, place, splitPieces } from "../lookup";
import { S } from "../strings";
import { color, font, radius, space, type } from "../tokens";
import { popup, useDetail, useOpened } from "../useWords";
import { PitchSteps } from "./PitchSteps";
import { Ruby } from "./Ruby";

const T = S.practice.io;
const WIDTH = 300;

function Pieces({ pieces, style, onPress }: { pieces: Piece[]; style: TextStyle; onPress?: (e: GestureResponderEvent) => void }) {
  return (
    <>
      {pieces.map((p, k) => ("base" in p ? <Ruby key={k} base={p.base} ruby={p.ruby} style={style} onPress={onPress} /> : p.text))}
    </>
  );
}

/** Text a person is selecting is not a tap: a click that ends a drag over words must not open one. */
const selecting = () => Platform.OS === "web" && typeof window !== "undefined" && !!window.getSelection?.()?.toString();

function Word({ cut, pieces, style }: { cut: Cut; pieces: Piece[]; style: TextStyle }) {
  const open = (e: GestureResponderEvent) => {
    if (selecting()) return;
    const n = e.nativeEvent;
    popup.open(cut, { x: n.pageX ?? n.locationX ?? 0, y: n.pageY ?? n.locationY ?? 0 });
  };
  return (
    <Text onPress={open} suppressHighlighting>
      <Pieces pieces={pieces} style={style} onPress={Platform.OS === "web" ? undefined : open} />
    </Text>
  );
}

/** The pieces of a text, with each word that can be opened a tap target. Without the words it is the pieces. */
export function Parts({ pieces, cuts, style }: { pieces: Piece[]; cuts: Cut[] | null; style: TextStyle }) {
  const groups = useMemo(() => splitPieces(pieces, cuts), [pieces, cuts]);
  return (
    <>
      {groups.map((g, i) => (g.cut ? <Word key={i} cut={g.cut} pieces={g.pieces} style={style} /> : <Pieces key={i} pieces={g.pieces} style={style} />))}
    </>
  );
}

function Card({ cut }: { cut: Cut }) {
  const got = useDetail(cut);
  const [shown, setShown] = useState(false);
  const d = got.detail;
  const reading = d.reading && d.reading !== cut.surface ? d.reading : "";
  return (
    <View style={{ gap: space(3) }}>
      <View style={{ gap: space(0.5) }}>
        <Text style={{ color: color.text, fontFamily: font.medium, fontSize: 30, lineHeight: 38 }}>{cut.surface}</Text>
        {reading ? (
          <Text style={{ color: color.sub, fontFamily: font.medium, ...type.body }}>{reading}</Text>
        ) : !d.reading ? (
          <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub }}>{got.status === "loading" ? T.wordLoading : T.wordNoReading}</Text>
        ) : null}
      </View>
      {got.status === "failed" ? <Text style={{ color: color.attention, fontFamily: font.regular, ...type.sub }}>{T.wordLookupFailed}</Text> : null}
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
            <Pressable onPress={() => setShown(false)} accessibilityRole="button" style={({ pressed }) => ({ alignSelf: "flex-start", minHeight: 40, justifyContent: "center", paddingHorizontal: space(3.5), borderRadius: radius.control, backgroundColor: pressed ? color.hisLine : color.press })}>
              <Text style={{ color: color.text, fontFamily: font.medium, ...type.body }}>{T.wordHide}</Text>
            </Pressable>
          </View>
        ) : (
          <Pressable onPress={() => setShown(true)} accessibilityRole="button" style={({ pressed }) => ({ alignSelf: "flex-start", minHeight: 40, justifyContent: "center", paddingHorizontal: space(3.5), borderRadius: radius.control, backgroundColor: pressed ? color.hisLine : color.press })}>
            <Text style={{ color: color.text, fontFamily: font.medium, ...type.body }}>{T.wordShow}</Text>
          </Pressable>
        )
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
