import { memo, useMemo, useState } from "react";
import { Text, View } from "react-native";
import { Gesture, GestureDetector } from "react-native-gesture-handler";
import { runOnJS } from "react-native-reanimated";
import Svg, { Circle, Line, Path } from "react-native-svg";

import { S } from "../strings";
import { color, font, radius, service as tint, space, type } from "../tokens";
import { across, type Chart, type Counted, heightOn, logScale, runs, type Service, type Slot, slots, slotText, ticks } from "../usage";

const FOOT = 24;
const TOP = 10;
const GUTTER = 50;
const EDGE = 6;
const CARD = 172;
const WIDE_CARD = 204;
const TICK = 64;
const DAY_TICK = 40;
const BLANK = 72;
const tabular = { fontVariant: ["tabular-nums"] } as const;

export const tintOf = (id: string) => tint[id] ?? color.sub;

function Reading({ slot, metric, width, left, right }: { slot: Slot; metric: Counted; width: number; left?: number; right?: number }) {
  return (
    <View pointerEvents="none" style={{ position: "absolute", top: 0, left, right, width, padding: space(2.5), gap: space(1), borderRadius: radius.field, backgroundColor: color.press }}>
      <View style={{ flexDirection: "row", alignItems: "baseline", gap: space(2) }}>
        <Text style={{ flex: 1, minWidth: 0, color: color.sub, fontFamily: font.medium, ...type.sub }}>{slot.name}</Text>
        {slot.parts.length === 1 ? null : <Text style={{ color: color.text, fontFamily: font.medium, ...type.sub, ...tabular }}>{slot.parts.length ? slotText(slot.total, slot.state !== "exact", metric) : S.usage.nothing}</Text>}
      </View>
      {slot.parts.map((p) => (
        <View key={p.service.id} style={{ flexDirection: "row", alignItems: "center", gap: space(2) }}>
          <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: tintOf(p.service.id) }} />
          <Text numberOfLines={1} style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.regular, ...type.sub }}>
            {p.service.name}
          </Text>
          <Text style={{ color: color.text, fontFamily: font.medium, ...type.sub, ...tabular }}>{slotText(p.value, p.unpriced, metric)}</Text>
        </View>
      ))}
    </View>
  );
}

export const UsageChart = memo(function UsageChart({ chart, services, metric, height: tall = 200 }: { chart: Chart; services: Service[]; metric: Counted; height?: number }) {
  const [width, setWidth] = useState(0);
  const [picked, setPicked] = useState<number | null>(null);
  const list = useMemo(() => slots(chart, services, metric), [chart, services, metric]);
  const scale = useMemo(() => logScale(list, metric), [list, metric]);
  const plot = Math.max(0, width - GUTTER - EDGE);
  const found = picked === null ? -1 : chart.points.findIndex((p) => p.at === picked);
  const at = found < 0 ? null : found;
  const n = list.length;
  const tick = chart.step === "day" && n <= 7 ? DAY_TICK : TICK;

  const gesture = useMemo(() => {
    const nearest = (x: number) => {
      if (!plot || !n) return null;
      let best = 0;
      for (let i = 1; i < n; i++) if (Math.abs(across(chart, i) * plot - (x - GUTTER)) < Math.abs(across(chart, best) * plot - (x - GUTTER))) best = i;
      return chart.points[best].at;
    };
    const move = (x: number) => setPicked(nearest(x));
    const toggle = (x: number) => setPicked((was) => (was === nearest(x) ? null : nearest(x)));
    const clear = () => setPicked(null);
    const pan = Gesture.Pan()
      .activeOffsetX([-8, 8])
      .failOffsetY([-12, 12])
      .onStart((e) => runOnJS(move)(e.x))
      .onUpdate((e) => runOnJS(move)(e.x));
    const tap = Gesture.Tap().onEnd((e, ok) => {
      if (ok) runOnJS(toggle)(e.x);
    });
    const hover = Gesture.Hover()
      .onUpdate((e) => runOnJS(move)(e.x))
      .onEnd(() => runOnJS(clear)());
    return Gesture.Simultaneous(hover, Gesture.Race(pan, tap));
  }, [chart, plot, n]);

  const x = (i: number) => GUTTER + across(chart, i) * plot;
  const y = (height: number) => TOP + tall * (1 - height);
  const beside = at === null ? 0 : Math.max(x(at) - GUTTER, width - EDGE - x(at)) - space(3);
  const card = Math.max(CARD, Math.min(WIDE_CARD, beside));
  const order = [...services].reverse();

  const said = list.filter((s) => s.parts.length).map((s) => `${s.name} ${slotText(s.total, s.state !== "exact", metric)}`);
  return (
    <GestureDetector gesture={gesture}>
      <View
        accessible
        accessibilityRole="image"
        accessibilityLabel={[S.usage.chart[metric][chart.step], ...(said.length ? said.slice(-8) : [S.usage.nothing])].join(". ")}
        onLayout={(e) => setWidth(e.nativeEvent.layout.width)}
        style={{ height: width && !scale ? BLANK : TOP + tall + FOOT }}
      >
        {width && scale ? (
          <>
            <Svg width={width} height={TOP + tall + FOOT} style={{ position: "absolute" }}>
              {scale.marks.map((m) => (
                <Line key={m.text} x1={GUTTER} x2={width - EDGE} y1={y(m.at)} y2={y(m.at)} stroke={color.line} strokeWidth={1} />
              ))}
              <Line x1={GUTTER} x2={width - EDGE} y1={y(0)} y2={y(0)} stroke={color.hisLine} strokeWidth={1} />
              {at !== null ? <Line x1={x(at)} x2={x(at)} y1={TOP} y2={TOP + tall} stroke={color.dim} strokeWidth={1} /> : null}
              {order.map((s) => {
                const values = chart.points.map((p) => p[metric][s.id] ?? 0);
                const spot = (i: number) => `${x(i).toFixed(1)} ${y(heightOn(values[i], scale)).toFixed(1)}`;
                const d = runs(values)
                  .filter(([from, to]) => to > from)
                  .map(([from, to]) => `M${Array.from({ length: to - from + 1 }, (_, k) => spot(from + k)).join("L")}`)
                  .join("");
                return d ? <Path key={s.id} d={d} fill="none" stroke={tintOf(s.id)} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" /> : null;
              })}
              {order.flatMap((s) =>
                chart.points.map((p, i) => {
                  const value = p[metric][s.id] ?? 0;
                  const on = i === at;
                  const alone = !chart.points[i - 1]?.[metric][s.id] && !chart.points[i + 1]?.[metric][s.id];
                  if (!(value > 0) || (n > 31 && !on && !alone)) return null;
                  return <Circle key={`${s.id}${i}`} cx={x(i)} cy={y(heightOn(value, scale))} r={on ? 5 : 3} fill={tintOf(s.id)} stroke={color.bg} strokeWidth={on ? 2 : 0} />;
                }),
              )}
              {list.map((s, i) => (s.state === "unknown" ? <Circle key={`u${i}`} cx={x(i)} cy={y(0)} r={3.5} fill={color.bg} stroke={color.sub} strokeWidth={1.5} /> : null))}
            </Svg>
            {scale.marks.map((m) => (
              <Text key={m.text} style={{ position: "absolute", left: 0, width: GUTTER - space(2), top: y(m.at) - 8, textAlign: "right", color: color.dim, fontFamily: font.regular, ...type.small, ...tabular }}>
                {m.text}
              </Text>
            ))}
            {ticks(chart, Math.floor(plot / tick)).map((t) => (
              <Text
                key={t.text}
                style={{ position: "absolute", top: TOP + tall + 8, left: Math.max(GUTTER - 4, Math.min(width - tick, GUTTER + t.at * plot - tick / 2)), width: tick, textAlign: t.at * plot > plot - tick / 2 ? "right" : t.at * plot < tick / 2 ? "left" : "center", color: color.dim, fontFamily: font.regular, ...type.small, ...tabular }}
              >
                {t.text}
              </Text>
            ))}
            {at !== null ? <Reading slot={list[at]} metric={metric} width={card} {...(x(at) - GUTTER > plot / 2 ? { left: Math.max(0, Math.min(GUTTER, x(at) - card - space(3))) } : { right: Math.max(0, Math.min(EDGE, width - x(at) - card - space(3))) })} /> : null}
          </>
        ) : width ? (
          <View style={{ flex: 1, alignItems: "center", justifyContent: "center" }}>
            <Text style={{ color: color.dim, fontFamily: font.regular, ...type.body }}>{list.some((s) => s.state === "unknown") ? S.usage.unknown : S.usage.nothing}</Text>
          </View>
        ) : null}
      </View>
    </GestureDetector>
  );
});
