import { useState } from "react";
import { Platform, Pressable, Text, View } from "react-native";
import Svg, { Circle, Polyline } from "react-native-svg";

import { S } from "../strings";
import { color, font, radius, space, state, type } from "../tokens";
import { beats, fit, type Point, runs, span, steps, type Tone } from "../tone";
import { Play, Stop } from "./Icon";
import { Bubble } from "./Tip";

const RISE = 46;
const ROOM = 34;
const PLOT = RISE + 2 * ROOM;
const GAP = 18;

const T = S.practice.tone;

/** The heading of a drawing: what came of a second try, else what went wrong. */
const toneLabel = (tone: Tone) => T.result[tone.result] ?? T.kind[tone.kind] ?? "";

function Voice({ points, stroke }: { points: Point[]; stroke: string }) {
  return points.length > 1 ? (
    <Polyline points={points.map((p) => p.join(",")).join(" ")} fill="none" stroke={stroke} strokeWidth={3} strokeLinejoin="round" strokeLinecap="round" />
  ) : (
    <Circle cx={points[0][0]} cy={points[0][1]} r={3} fill={stroke} />
  );
}

/** A line of the legend: its stroke and its name, and a play button for what it draws when there is a recording of it. */
function Key({ label, ink, play, playing, tip }: { label: string; ink: string; play?: () => void; playing?: boolean; tip?: string }) {
  const [over, setOver] = useState(false);
  const inside = (
    <>
      {play ? <View style={{ width: 20, alignItems: "center" }}>{playing ? <Stop ink={color.bg} /> : <Play ink={ink} />}</View> : null}
      <View style={{ width: 16, height: 3, borderRadius: 2, backgroundColor: playing ? color.bg : ink }} />
      <Text style={{ color: playing ? color.bg : color.sub, fontFamily: font.medium, ...type.small }}>{label}</Text>
    </>
  );
  if (!play) return <View style={{ flexDirection: "row", alignItems: "center", gap: space(1.5) }}>{inside}</View>;
  return (
    <Pressable
      onPress={play}
      onHoverIn={() => setOver(true)}
      onHoverOut={() => setOver(false)}
      accessibilityRole="button"
      accessibilityLabel={tip}
      style={({ pressed }) => ({ minHeight: 36, flexDirection: "row", alignItems: "center", gap: space(1.5), paddingLeft: space(1.5), paddingRight: space(3), borderRadius: radius.control, backgroundColor: playing ? color.text : pressed || over ? color.hisLine : color.press })}
    >
      {inside}
      {over && Platform.OS === "web" && tip ? <Bubble text={tip} /> : null}
    </Pressable>
  );
}

/** What the graph can play: his try and the model reading, whole or one mora, and which of them plays now. */
export type TonePlay = { playing: string | null; play: (which: "take" | "model", mora?: number) => void };

/** The key a sound of the graph plays under, so the button that started it shows it playing. */
export const toneKey = (tone: Tone, which: "take" | "model", mora?: number) => `tone:${which}:${which === "take" ? tone.take : tone.model}${mora == null ? "" : `:${mora}`}`;

/** His voice over the steps a line should take, mora by mora, with the morae that went wrong marked. A second try has the
 * first one behind it. With play, the legend plays his try and the model, and a tap on a kana plays the model's mora. */
export function ToneGraph({ tone, ink, target = T.target, play }: { tone: Tone; ink: string; target?: string; play?: TonePlay }) {
  const [room, setRoom] = useState(0);
  const { phrases, kind, before } = tone;
  const good = tone.result === "better" || tone.result === "right";
  const mark = good ? state.speaking : state.trouble;
  const { each, kana: size } = fit(phrases, room, GAP);
  const at = (points: Point[]): Point[] => points.map(([x, height]) => [x * each, ROOM + (1 - height) * RISE]);
  const label = toneLabel(tone);
  return (
    <View onLayout={(e) => setRoom(e.nativeEvent.layout.width)} accessible accessibilityLabel={[label, ...phrases.map((p) => p.off.map((n) => p.moras[n]?.[0]).join(" "))].join(" ")} style={{ gap: space(3) }}>
      {label ? <Text style={{ color: mark, fontFamily: font.heavy, ...type.body }}>{label}</Text> : null}
      {room ? (
        <View style={{ flexDirection: "row", flexWrap: "wrap", columnGap: GAP, rowGap: GAP }}>
          {phrases.map((phrase, number) => {
            const width = span(phrase) * each;
            const held = beats(kind, phrase);
            const first = phrases.slice(0, number).reduce((sum, one) => sum + one.moras.length, 0);
            return (
              <View key={number} style={{ width }}>
                {phrase.off.map((n) => (
                  <View key={n} style={{ position: "absolute", left: n * each + 1, top: 0, bottom: 0, width: each - 2, borderRadius: 6, backgroundColor: state.trouble, opacity: 0.16 }} />
                ))}
                <Svg width={width} height={PLOT}>
                  <Polyline points={at(steps(phrase)).map((p) => p.join(",")).join(" ")} fill="none" stroke={ink} strokeWidth={4} />
                  {runs(before[number] ?? []).map((run, i) => (
                    <Voice key={`b${i}`} points={at(run)} stroke={color.dim} />
                  ))}
                  {runs(phrase.his).map((run, i) => (
                    <Voice key={i} points={at(run)} stroke={color.text} />
                  ))}
                </Svg>
                <View style={{ flexDirection: "row", paddingBottom: space(1) }}>
                  {phrase.moras.map(([kana], n) => (
                    <Mora key={n} kana={kana} each={each} size={size} tint={phrase.off.includes(n) ? state.trouble : null} held={held.length ? held[n] : null}
                      playing={!!play && play.playing === toneKey(tone, "model", first + n)} onPress={play && tone.model ? () => play.play("model", first + n) : undefined} />
                  ))}
                </View>
              </View>
            );
          })}
        </View>
      ) : (
        <View style={{ height: PLOT }} />
      )}
      <View style={{ flexDirection: "row", flexWrap: "wrap", columnGap: space(4), rowGap: space(1) }}>
        <Key label={T.him} ink={color.text} tip={T.playTake} play={play && tone.take ? () => play.play("take") : undefined} playing={play?.playing === toneKey(tone, "take")} />
        <Key label={target} ink={ink} tip={T.playModel} play={play && tone.model ? () => play.play("model") : undefined} playing={play?.playing === toneKey(tone, "model")} />
      </View>
    </View>
  );
}

/** One kana under the graph, a button that plays its mora when the model can be heard. */
function Mora({ kana, each, size, tint, held, playing, onPress }: { kana: string; each: number; size: number; tint: string | null; held: number | null; playing: boolean; onPress?: () => void }) {
  const [over, setOver] = useState(false);
  const inside = (
    <>
      <Text numberOfLines={1} style={{ color: playing ? color.bg : (tint ?? color.text), fontFamily: font.medium, ...type.title, fontSize: size }}>{kana}</Text>
      {held != null ? <View style={{ width: Math.max(0, each - 12) * held, height: 4, borderRadius: 2, backgroundColor: tint ?? color.dim }} /> : null}
    </>
  );
  const box = { width: each, alignItems: "center", gap: space(1), borderRadius: 8 } as const;
  if (!onPress) return <View style={box}>{inside}</View>;
  return (
    <Pressable
      onPress={onPress}
      onHoverIn={() => setOver(true)}
      onHoverOut={() => setOver(false)}
      accessibilityRole="button"
      accessibilityLabel={T.playMora(kana)}
      style={({ pressed }) => ({ ...box, backgroundColor: playing ? color.text : pressed || over ? color.hisLine : "transparent" })}
    >
      {inside}
      {over && Platform.OS === "web" ? <Bubble text={T.playMora(kana)} below /> : null}
    </Pressable>
  );
}
