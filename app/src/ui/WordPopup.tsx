import { useEffect, useRef, useState } from "react";
import { BackHandler, Platform, Pressable, ScrollView, Text, useWindowDimensions, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useSplit } from "../layout";
import { type Cut, place, type Standing } from "../lookup";
import type { Colour } from "../paint";
import { useChosenPersona } from "../persona";
import { ears } from "../practiceVoice";
import { standingOf } from "../practiceWords";
import type { Played } from "../replay";
import { S } from "../strings";
import { color, font, learned, learnedInk, radius, space, type } from "../tokens";
import { reloadPracticeWords, usePracticeWords } from "../usePracticeWords";
import { engine } from "../useEngine";
import { popup, remember, useDetail, useOpened } from "../useWords";
import { ClipButtons, type Clips, CouldNot, Examples, wouldNot } from "./Examples";
import { Speaker, Stop } from "./Icon";
import { PitchSteps } from "./PitchSteps";
import { Tip } from "./Tip";

const T = S.practice.io;
const WIDTH = 320;
const DOT: Record<Colour, string> = { ...learned, new: color.dim };

/** Where the word stands in his practice: its colour, and for yellow and red the days it has of those it needs for green. */
function Standing({ of }: { of: Standing }) {
  const bars = (of.colour === "yellow" || of.colour === "red") && of.need > 0;
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: space(2) }}>
      <View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: DOT[of.colour] }} />
      <Text style={{ color: learnedInk[of.colour], fontFamily: font.heavy, ...type.sub }}>{S.practice.colour[of.colour]}</Text>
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
  const [playing, setPlaying] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [adding, setAdding] = useState<"no" | "busy" | "failed">("no");
  const persona = useChosenPersona();
  const d = got.detail;
  // His list as it is now outranks what the hub said when the word was first opened: the card keeps no colour from back then.
  const live = standingOf(usePracticeWords(), cut);
  const standing = live ?? d.practice;
  const ink = standing ? learnedInk[standing.colour] : null;
  const reading = d.reading && d.reading !== cut.surface ? d.reading : "";
  const play = (key: string, sound: () => Promise<Played>) => {
    if (playing === key) return ears.hush();
    setFailed(null);
    setPlaying(key);
    void sound()
      .catch((): Played => "failed")
      .then((how) => {
        setPlaying((now) => (now === key ? null : now));
        if (how === "failed") setFailed(key);
      });
  };
  const clips: Clips | null = ears.can.say ? { playing, failed, play: (path) => play(path, () => ears.recording(path)) } : null;
  const sounding = useRef(false);
  sounding.current = playing !== null;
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
          <Text style={{ flex: 1, minWidth: 0, color: ink ?? color.text, fontFamily: font.medium, fontSize: 30, lineHeight: 38 }}>{cut.surface}</Text>
          {clips && d.taught?.audio ? (
            <ClipButtons text={cut.surface} of={d.taught} clips={clips} />
          ) : clips ? (
            <Tip
              onPress={() => play("", () => ears.replay(cut.surface, persona))}
              label={T.wordPlay}
              tip={T.wordPlay}
              tint={false}
              style={({ pressed, hovered }) => ({ width: 44, height: 44, borderRadius: 22, alignItems: "center", justifyContent: "center", backgroundColor: playing === "" ? color.text : pressed || hovered ? color.hisLine : color.press })}
            >
              {playing === "" ? <Stop ink={color.bg} /> : <Speaker ink={color.sub} />}
            </Tip>
          ) : null}
        </View>
        {d.taught && wouldNot(d.taught, clips) ? <CouldNot /> : null}
        {reading ? (
          <Text style={{ color: ink ?? color.sub, fontFamily: font.medium, ...type.body }}>{reading}</Text>
        ) : !d.reading ? (
          <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub }}>{got.status === "loading" ? T.wordLoading : T.wordNoReading}</Text>
        ) : null}
      </View>
      {got.status === "failed" ? <Text style={{ color: color.attention, fontFamily: font.regular, ...type.sub }}>{T.wordLookupFailed}</Text> : null}
      {standing ? <Standing of={standing} /> : null}
      {got.status === "ready" ? (
        d.pitch ? (
          <PitchSteps phrases={d.pitch} ink={ink ?? color.sub} label={T.wordPitch} room={WIDTH - space(10)} size={16} />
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
      {d.taught ? <Examples list={d.taught.examples} clips={clips} covered={!shown} /> : null}
    </View>
  );
}

/** The one small popup of a tapped word, over the whole app, near the tap. A tap anywhere else or back closes it. */
export function WordPopupHost() {
  const opened = useOpened();
  const screen = useWindowDimensions();
  const insets = useSafeAreaInsets();
  const split = useSplit();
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
  // Split, it stays in the half the word is in, so it never lies over the hinge.
  const area = { w: split ? screen.width / 2 : screen.width, h: screen.height - insets.top - insets.bottom };
  const left = split && opened.tap.x >= area.w ? area.w : 0;
  const width = Math.min(WIDTH, area.w - space(6));
  const at = size ? place({ x: opened.tap.x - left, y: opened.tap.y - insets.top }, size, area) : { left: 0, top: 0 };
  return (
    <View pointerEvents="box-none" style={{ position: "absolute", left: 0, top: 0, right: 0, bottom: 0, zIndex: 50 }}>
      <Pressable onPress={() => popup.close()} accessibilityRole="button" accessibilityLabel={T.wordClose} style={{ position: "absolute", left: 0, top: 0, right: 0, bottom: 0 }} />
      <View
        key={n}
        onLayout={(e) => setSize({ n, w: e.nativeEvent.layout.width, h: e.nativeEvent.layout.height })}
        style={{
          position: "absolute",
          left: left + at.left,
          top: insets.top + at.top,
          width,
          opacity: size ? 1 : 0,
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
        <ScrollView style={{ flexGrow: 0, maxHeight: area.h - space(6), borderRadius: radius.card }} contentContainerStyle={{ padding: space(4) }} keyboardShouldPersistTaps="handled">
          <Card cut={opened.cut} />
        </ScrollView>
      </View>
    </View>
  );
}
