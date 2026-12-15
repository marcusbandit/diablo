import { type ReactNode, useState } from "react";
import { Pressable, ScrollView, Text, View } from "react-native";
import Svg, { Circle, Path } from "react-native-svg";

import { type Span, scaleOf, SPANS } from "../periods";
import { S } from "../strings";
import { color, font, radius, space, type } from "../tokens";
import { Chevron } from "./Icon";

const tabular = { fontVariant: ["tabular-nums" as const] };
/** Room on the right for the scale's numbers. */
const GUTTER = 44;
const AXIS = 22;
/** A day without data: a faint slot, well under every series. */
export const EMPTY = "#303238";

/** Day, week or month: one connected control, the chosen part filled. */
export function SpanSwitch({ span, onChange }: { span: Span; onChange: (s: Span) => void }) {
  return (
    <View accessibilityRole="tablist" style={{ flexDirection: "row", backgroundColor: color.raised, borderRadius: radius.control, padding: space(1) }}>
      {SPANS.map((x) => (
        <Pressable
          key={x}
          onPress={() => onChange(x)}
          accessibilityRole="tab"
          accessibilityState={{ selected: x === span }}
          aria-selected={x === span}
          style={({ pressed }) => ({ flex: 1, alignItems: "center", justifyContent: "center", minHeight: 40, borderRadius: radius.field, backgroundColor: x === span ? color.text : pressed ? color.press : "transparent" })}
        >
          <Text style={{ color: x === span ? color.bg : color.sub, fontFamily: font.medium, ...type.body }}>{S.periods.span[x]}</Text>
        </Pressable>
      ))}
    </View>
  );
}

function Arrow({ dir, label, onPress }: { dir: "back" | "on"; label: string; onPress: (() => void) | null }) {
  return (
    <Pressable
      onPress={onPress ?? undefined}
      disabled={!onPress}
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled: !onPress }}
      style={({ pressed }) => ({ width: 48, height: 48, alignItems: "center", justifyContent: "center", borderRadius: 24, backgroundColor: pressed ? color.press : "transparent", opacity: onPress ? 1 : 0.25 })}
    >
      <View style={dir === "back" ? { transform: [{ rotate: "180deg" }] } : { paddingLeft: 3 }}>
        <Chevron ink={color.text} />
      </View>
    </Pressable>
  );
}

/** The period on screen between a step back and a step on; no step on past today. */
export function Stepper({ title, span, onBack, onNext }: { title: string; span: Span; onBack: (() => void) | null; onNext: (() => void) | null }) {
  return (
    <View style={{ flexDirection: "row", alignItems: "center" }}>
      <Arrow dir="back" label={S.periods.earlier[span]} onPress={onBack} />
      <Text accessibilityLiveRegion="polite" numberOfLines={1} style={{ flex: 1, minWidth: 0, textAlign: "center", color: color.text, fontFamily: font.display, ...type.title }}>{title}</Text>
      <Arrow dir="on" label={S.periods.later[span]} onPress={onNext} />
    </View>
  );
}

export function Card({ title, right, children }: { title?: string; right?: ReactNode; children: ReactNode }) {
  return (
    <View style={{ backgroundColor: color.raised, borderRadius: radius.card, padding: space(4), gap: space(4) }}>
      {title ? (
        <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: space(3) }}>
          <Text accessibilityRole="header" style={{ flexShrink: 1, color: color.text, fontFamily: font.medium, ...type.row }}>{title}</Text>
          {right}
        </View>
      ) : null}
      {children}
    </View>
  );
}

/** A card's main number with its unit, and short facts beside it. */
export function Figure({ value, unit, mark, side }: { value: string; unit?: string; mark?: ReactNode; side?: (string | null | undefined | false)[] }) {
  const facts = (side ?? []).filter((x): x is string => !!x);
  return (
    <View style={{ flexDirection: "row", alignItems: "flex-end", justifyContent: "space-between", gap: space(3) }}>
      <View style={{ flexShrink: 1, flexDirection: "row", alignItems: "center", gap: space(2) }}>
        {mark}
        <Text style={{ flexShrink: 1, color: color.text, fontFamily: font.display, ...type.head, ...tabular }}>
          {value}
          {unit ? <Text style={{ color: color.sub, fontFamily: font.regular, ...type.body }}>{` ${unit}`}</Text> : null}
        </Text>
      </View>
      {facts.length ? (
        <View style={{ flexShrink: 0, alignItems: "flex-end", paddingBottom: space(0.5) }}>
          {facts.map((f) => (
            <Text key={f} style={{ color: color.sub, fontFamily: font.regular, ...type.sub, ...tabular }}>{f}</Text>
          ))}
        </View>
      ) : null}
    </View>
  );
}

/** Which way a balance went, as a shape: down is a deficit, up a surplus. */
export function Pointer({ up, ink, size = 12 }: { up: boolean; ink: string; size?: number }) {
  return (
    <Svg width={size} height={size} viewBox="0 0 12 12">
      <Path d={up ? "M6 1.5 11 10.5H1Z" : "M6 10.5 1 1.5H11Z"} fill={ink} />
    </Svg>
  );
}

/** The key of a chart; the hollow and empty marks appear only when the chart has them. */
export function Legend({ items }: { items: { label: string; ink: string; mark?: "square" | "open" | "blank" | "line" | "tick" | "ring" | "up" | "down" }[] }) {
  if (!items.length) return null;
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", columnGap: space(4), rowGap: space(1.5) }}>
      {items.map(({ label, ink, mark = "square" }) => (
        <View key={label} style={{ flexDirection: "row", alignItems: "center", gap: space(1.5) }}>
          {mark === "line" ? (
            <Dashes ink={ink} width={14} />
          ) : mark === "tick" ? (
            <View style={{ width: 3, height: 12, borderRadius: 1.5, backgroundColor: ink }} />
          ) : mark === "up" || mark === "down" ? (
            <Pointer up={mark === "up"} ink={ink} size={10} />
          ) : mark === "ring" ? (
            <View style={{ width: 9, height: 9, borderRadius: 4.5, borderWidth: 2, borderColor: ink }} />
          ) : (
            <View style={{ width: 10, height: 10, borderRadius: 3, ...(mark === "open" ? { borderWidth: 1.5, borderColor: ink, backgroundColor: `${ink}40` } : { backgroundColor: ink }) }} />
          )}
          <Text style={{ color: color.sub, fontFamily: font.regular, ...type.small }}>{label}</Text>
        </View>
      ))}
    </View>
  );
}

function Dashes({ ink, width }: { ink: string; width: number | "100%" }) {
  return (
    <View style={{ width, height: 2, overflow: "hidden", flexDirection: "row", gap: 4 }}>
      {Array.from({ length: typeof width === "number" ? Math.ceil(width / 9) + 1 : 120 }, (_, i) => (
        <View key={i} style={{ width: 5, height: 2, backgroundColor: ink }} />
      ))}
    </View>
  );
}

export type Bar = {
  key: string;
  /** Under the axis; empty for a bar that has no label of its own. */
  label: string;
  /** Read aloud, and shown while a mouse rests on the bar. */
  says: string;
  /** From zero upwards, in the fixed order of the series. */
  parts: { ink: string; value: number }[];
  /** Below zero instead of above. */
  below?: boolean;
  /** Still counting, or known to miss something: drawn hollow. */
  open?: boolean;
  /** No data, which is not zero: an empty slot the height of the chart. */
  blank?: boolean;
  /** Not yet here. */
  ahead?: boolean;
  /** A ring above the bar. */
  ring?: boolean;
  /** A line across the column at this height, to read the bar against. */
  mark?: number;
  /** Written over the bar. */
  value?: string;
  strong?: boolean;
};

const sum = (b: Bar) => b.parts.reduce((n, p) => n + p.value, 0);
const tip = (b: Bar) => Math.max(sum(b), b.mark ?? 0);

/**
 * Bars around a zero line with a scale on the right. Every column is a button the height of the chart, so
 * a thin bar is still easy to hit. With `signed` the plot goes below zero too, on one scale.
 */
export function Bars({ bars, height = 150, signed = false, whole = false, line, format, onPick }: {
  bars: Bar[]; height?: number; signed?: boolean; whole?: boolean; line?: { value: number; ink?: string }[]; format: (n: number) => string; onPick?: (key: string) => void;
}) {
  const [over, setOver] = useState<string | null>(null);
  const shown = bars.filter((b) => !b.blank && !b.ahead);
  const ups = [0, ...shown.filter((b) => !b.below).map(tip), ...(line ?? []).map((l) => Math.max(0, l.value))];
  const downs = [0, ...shown.filter((b) => b.below).map(sum), ...(line ?? []).map((l) => Math.max(0, -l.value))];
  const peak = Math.max(...ups);
  const dip = Math.max(...downs);
  const { step } = scaleOf(Math.max(peak, dip), signed ? 2 : 3, whole);
  const top = Math.max(step, Math.ceil(peak / step - 1e-9) * step);
  const low = signed ? Math.max(step, Math.ceil(dip / step - 1e-9) * step) : 0;
  /** Room over the tallest bar for its number and the ring. */
  const head = bars.some((b) => b.value || b.ring) ? 18 : 6;
  const foot = signed && bars.some((b) => b.value) ? 18 : 0;
  const plot = height - head - foot;
  const unit = plot / (top + low);
  const zero = head + top * unit;
  const ticks = [];
  for (let v = -low; v <= top + 1e-9; v += step) ticks.push(Math.abs(v) < 1e-9 ? 0 : v);
  const picked = over === null ? null : bars.find((b) => b.key === over);
  const thick = bars.length > 14 ? "72%" : bars.length > 8 ? "64%" : "52%";

  return (
    <View>
      <View style={{ height }}>
        {ticks.map((v) => (
          <View key={v} style={{ position: "absolute", left: 0, right: 0, top: zero - v * unit - 8, height: 16, flexDirection: "row", alignItems: "center" }}>
            <View style={{ flex: 1, height: v === 0 ? 1.5 : 1, backgroundColor: v === 0 ? color.dim : color.hisLine, opacity: v === 0 ? 1 : 0.7 }} />
            <Text numberOfLines={1} style={{ width: GUTTER, textAlign: "right", color: color.dim, fontFamily: font.regular, ...type.small, ...tabular }}>{format(v)}</Text>
          </View>
        ))}
        <View style={{ position: "absolute", left: 0, right: GUTTER, top: 0, bottom: 0, flexDirection: "row" }}>
          {bars.map((b) => {
            const tall = sum(b) * unit;
            const parts = b.parts.filter((p) => p.value > 0);
            const stack = b.below ? parts : [...parts].reverse();
            const ends = b.below ? { borderBottomLeftRadius: 4, borderBottomRightRadius: 4 } : { borderTopLeftRadius: 4, borderTopRightRadius: 4 };
            return (
              <Pressable
                key={b.key}
                disabled={b.ahead || !onPick}
                onPress={() => onPick?.(b.key)}
                onHoverIn={() => setOver(b.ahead ? null : b.key)}
                onHoverOut={() => setOver((x) => (x === b.key ? null : x))}
                accessibilityRole="button"
                accessibilityLabel={b.says}
                style={({ pressed }) => ({ flex: 1, minWidth: 0, alignItems: "center", borderRadius: 6, backgroundColor: pressed || over === b.key ? color.press : "transparent" })}
              >
                {b.ahead ? null : b.blank ? (
                  <View style={{ position: "absolute", top: head, bottom: foot, width: thick, maxWidth: 24, borderRadius: 4, backgroundColor: EMPTY }} />
                ) : (
                  <>
                    {b.ring ? <View style={{ position: "absolute", top: zero - tall - 13, width: 8, height: 8, borderRadius: 4, borderWidth: 2, borderColor: color.text }} /> : null}
                    {tall > 0 ? (
                      <View style={{ position: "absolute", top: b.below ? zero : zero - Math.max(2, tall), height: Math.max(2, tall), width: thick, maxWidth: 24, overflow: "hidden", gap: 2, ...ends }}>
                        {stack.map((p, i) => (
                          <View key={i} style={{ flex: p.value, backgroundColor: b.open ? `${p.ink}40` : p.ink, ...(b.open ? { borderWidth: 1.5, borderColor: p.ink, borderRadius: 3 } : null) }} />
                        ))}
                      </View>
                    ) : null}
                    {b.mark ? <View style={{ position: "absolute", top: zero - b.mark * unit - 1, height: 2, width: "84%", maxWidth: 32, borderRadius: 1, backgroundColor: color.text }} /> : null}
                  </>
                )}
              </Pressable>
            );
          })}
        </View>
        {(line ?? []).map((l, i) => (
          <View key={i} pointerEvents="none" style={{ position: "absolute", left: 0, right: GUTTER, top: zero - l.value * unit - 1 }}>
            <Dashes ink={l.ink ?? color.text} width="100%" />
          </View>
        ))}
        {/* The numbers come last, on the card's colour, so a line behind them never strikes one through. */}
        <View pointerEvents="none" style={{ position: "absolute", left: 0, right: GUTTER, top: 0, bottom: 0, flexDirection: "row" }}>
          {bars.map((b) => (
            <View key={b.key} style={{ flex: 1, minWidth: 0 }}>
              {b.value && !b.blank && !b.ahead ? <Over top={b.below ? zero + sum(b) * unit + 2 : zero - tip(b) * unit - 17} text={b.value} strong={b.strong} filled /> : null}
            </View>
          ))}
        </View>
      </View>
      <View style={{ height: AXIS, flexDirection: "row", paddingRight: GUTTER, alignItems: "flex-end" }}>
        {bars.map((b) => (
          <View key={b.key} style={{ flex: 1, minWidth: 0, height: type.small.lineHeight }}>
            {b.label ? <Over top={0} text={b.label} strong={b.strong} /> : null}
          </View>
        ))}
      </View>
      {picked ? <Tip text={picked.says} at={(bars.indexOf(picked) + 0.5) / bars.length} /> : null}
    </View>
  );
}

/** A short label centred on its column, free to be wider than it. */
function Over({ top, text, strong, filled }: { top: number; text: string; strong?: boolean; filled?: boolean }) {
  return (
    <View style={{ position: "absolute", top, left: "50%", width: 72, marginLeft: -36, alignItems: "center" }}>
      <Text numberOfLines={1} style={{ color: strong ? color.text : color.sub, fontFamily: strong ? font.medium : font.regular, ...type.small, ...tabular, ...(filled ? { backgroundColor: color.raised, paddingHorizontal: 2, borderRadius: 3 } : null) }}>{text}</Text>
    </View>
  );
}

/** What the mouse rests on, in words, over the top of the chart. */
function Tip({ text, at }: { text: string; at: number }) {
  return (
    <View pointerEvents="none" style={{ position: "absolute", top: -14, left: 0, right: GUTTER, flexDirection: "row" }}>
      <View style={{ flexGrow: at, flexBasis: 0, flexShrink: 1 }} />
      <View style={{ flexShrink: 0, backgroundColor: color.text, borderRadius: 8, paddingHorizontal: space(2), paddingVertical: space(1) }}>
        <Text style={{ color: color.bg, fontFamily: font.medium, ...type.small, ...tabular }}>{text}</Text>
      </View>
      <View style={{ flexGrow: 1 - at, flexBasis: 0, flexShrink: 1 }} />
    </View>
  );
}

export type Dot = { key: string; at: number; value: number; says: string };

/** One series over time. `at` runs from 0 to 1 across the width; the columns between the dots are the buttons. */
export function Trend({ dots, ink, labels, height = 130, whole = true, format, onPick }: {
  dots: Dot[]; ink: string; labels: { at: number; text: string }[]; height?: number; whole?: boolean; format: (n: number) => string; onPick?: (key: string) => void;
}) {
  const [width, setWidth] = useState(0);
  const [over, setOver] = useState<string | null>(null);
  const max = Math.max(...dots.map((d) => d.value), 0);
  const { top, step } = scaleOf(max, 3, whole);
  const head = 10;
  const plot = height - head - 1;
  const inner = Math.max(0, width - GUTTER - 12);
  const x = (d: { at: number }) => 6 + d.at * inner;
  const y = (v: number) => head + plot - (v / top) * plot;
  const ticks = [];
  for (let v = 0; v <= top + 1e-9; v += step) ticks.push(v);
  const picked = dots.find((d) => d.key === over);
  const last = dots[dots.length - 1];
  const edges = dots.map((d, i) => (i ? (x(dots[i - 1]) + x(d)) / 2 : 0));
  return (
    <View onLayout={(e) => setWidth(e.nativeEvent.layout.width)}>
      <View style={{ height }}>
        {ticks.map((v) => (
          <View key={v} style={{ position: "absolute", left: 0, right: 0, top: y(v) - 8, height: 16, flexDirection: "row", alignItems: "center" }}>
            <View style={{ flex: 1, height: v === 0 ? 1.5 : 1, backgroundColor: v === 0 ? color.dim : color.hisLine, opacity: v === 0 ? 1 : 0.7 }} />
            <Text numberOfLines={1} style={{ width: GUTTER, textAlign: "right", color: color.dim, fontFamily: font.regular, ...type.small, ...tabular }}>{format(v)}</Text>
          </View>
        ))}
        {width > 0 ? (
          <Svg width={width} height={height} style={{ position: "absolute", left: 0, top: 0 }} pointerEvents="none">
            {dots.length > 1 ? <Path d={dots.map((d, i) => `${i ? "L" : "M"}${x(d).toFixed(1)} ${y(d.value).toFixed(1)}`).join(" ")} stroke={ink} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" fill="none" /> : null}
            {dots.map((d) => (
              <Circle key={d.key} cx={x(d)} cy={y(d.value)} r={d === last || d.key === over ? 5 : dots.length > 24 ? 2.5 : 4} fill={ink} stroke={color.raised} strokeWidth={2} />
            ))}
          </Svg>
        ) : null}
        {width > 0
          ? dots.map((d, i) => (
              <Pressable
                key={d.key}
                onPress={() => onPick?.(d.key)}
                disabled={!onPick}
                onHoverIn={() => setOver(d.key)}
                onHoverOut={() => setOver((k) => (k === d.key ? null : k))}
                accessibilityRole="button"
                accessibilityLabel={d.says}
                style={{ position: "absolute", top: 0, bottom: 0, left: edges[i], width: (edges[i + 1] ?? width - GUTTER) - edges[i] }}
              />
            ))
          : null}
      </View>
      <View style={{ height: AXIS }}>
        {width > 0
          ? labels.map((l) => (
              <Text key={l.text} numberOfLines={1} style={{ position: "absolute", bottom: 0, left: Math.max(0, Math.min(width - GUTTER - 52, x(l) - 26)), width: 52, textAlign: l.at < 0.05 ? "left" : "center", color: color.dim, fontFamily: font.regular, ...type.small, ...tabular }}>{l.text}</Text>
            ))
          : null}
      </View>
      {picked ? <Tip text={picked.says} at={picked.at} /> : null}
    </View>
  );
}

/** A length against a full track, with an optional tick where it usually stands or should stand. fromRight fills it from its end, and track colours what is behind. */
export function Meter({ share, fromRight = false, track, tick, tickInk = color.text, tickEdge, edge, ink, height = 8 }: { share: number; fromRight?: boolean; track?: string | null; tick?: number | null; tickInk?: string; tickEdge?: string; edge?: string | null; ink: string; height?: number }) {
  return (
    <View style={{ height: height + 6, justifyContent: "center" }}>
      <View style={{ height, borderRadius: height / 2, backgroundColor: track ?? color.press, overflow: "hidden" }}>
        <View style={{ alignSelf: fromRight ? "flex-end" : "flex-start", minWidth: fromRight ? height : 0, width: `${Math.max(0, Math.min(1, share)) * 100}%`, height, borderRadius: height / 2, backgroundColor: ink }} />
      </View>
      {edge ? <View pointerEvents="none" style={{ position: "absolute", left: 0, right: 0, top: 3, height, borderRadius: height / 2, borderWidth: 2, borderColor: edge }} /> : null}
      {tick !== null && tick !== undefined ? <View style={{ position: "absolute", left: `${Math.max(0, Math.min(1, tick)) * 100}%`, marginLeft: tickEdge ? -2.5 : -1.5, width: tickEdge ? 5 : 3, top: 0, bottom: 0, borderRadius: 2.5, backgroundColor: tickInk, borderWidth: tickEdge ? 1 : 0, borderColor: tickEdge ?? undefined }} /> : null}
    </View>
  );
}

/** A row that scrolls sideways to the card's edges. */
export function Strip({ children, bleed = space(4) }: { children: ReactNode; bleed?: number }) {
  return (
    <ScrollView horizontal showsHorizontalScrollIndicator={false} keyboardShouldPersistTaps="handled" style={{ marginHorizontal: -bleed, flexGrow: 0 }} contentContainerStyle={{ paddingHorizontal: bleed, gap: space(1) }}>
      {children}
    </ScrollView>
  );
}
