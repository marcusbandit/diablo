import { useState } from "react";
import { Text, View } from "react-native";
import Svg, { Circle, Polyline } from "react-native-svg";

import { S } from "../strings";
import { color, font, space, state, type } from "../tokens";
import { beats, type Point, runs, span, steps, type Tone } from "../tone";

const RISE = 46;
const ROOM = 34;
const PLOT = RISE + 2 * ROOM;
const GAP = 18;
const WIDEST = 64;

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

function Key({ label, ink }: { label: string; ink: string }) {
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: space(1.5) }}>
      <View style={{ width: 16, height: 3, borderRadius: 2, backgroundColor: ink }} />
      <Text style={{ color: color.sub, fontFamily: font.medium, ...type.small }}>{label}</Text>
    </View>
  );
}

/** His voice over the steps a line should take, mora by mora, with the morae that went wrong marked. A second try has the
 * first one behind it. */
export function ToneGraph({ tone, ink }: { tone: Tone; ink: string }) {
  const [room, setRoom] = useState(0);
  const { phrases, kind, before } = tone;
  const good = tone.result === "better" || tone.result === "right";
  const mark = good ? state.speaking : state.trouble;
  const each = room ? Math.min(WIDEST, (room - GAP * (phrases.length - 1)) / phrases.reduce((sum, one) => sum + span(one), 0)) : 0;
  const at = (points: Point[]): Point[] => points.map(([x, height]) => [x * each, ROOM + (1 - height) * RISE]);
  const label = toneLabel(tone);
  return (
    <View onLayout={(e) => setRoom(e.nativeEvent.layout.width)} accessible accessibilityLabel={[label, ...phrases.map((p) => p.off.map((n) => p.moras[n]?.[0]).join(" "))].join(" ")} style={{ gap: space(3) }}>
      {label ? <Text style={{ color: mark, fontFamily: font.heavy, ...type.body }}>{label}</Text> : null}
      {each ? (
        <View style={{ flexDirection: "row", gap: GAP }}>
          {phrases.map((phrase, number) => {
            const width = span(phrase) * each;
            const held = beats(kind, phrase);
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
                  {phrase.moras.map(([kana], n) => {
                    const tint = phrase.off.includes(n) ? state.trouble : null;
                    return (
                      <View key={n} style={{ width: each, alignItems: "center", gap: space(1) }}>
                        <Text numberOfLines={1} style={{ color: tint ?? color.text, fontFamily: font.medium, ...type.title }}>{kana}</Text>
                        {held.length ? <View style={{ width: Math.max(0, each - 12) * held[n], height: 4, borderRadius: 2, backgroundColor: tint ?? color.dim }} /> : null}
                      </View>
                    );
                  })}
                </View>
              </View>
            );
          })}
        </View>
      ) : (
        <View style={{ height: PLOT }} />
      )}
      <View style={{ flexDirection: "row", flexWrap: "wrap", columnGap: space(4), rowGap: space(1) }}>
        <Key label={T.him} ink={color.text} />
        <Key label={T.target} ink={ink} />
      </View>
    </View>
  );
}
