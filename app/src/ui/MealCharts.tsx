import { router } from "expo-router";
import type { ReactNode } from "react";
import { Pressable, Text, View } from "react-native";

import type { Average, Pace } from "../goals";
import { type Creatine, gapIn, type MealDay, type MealHistory } from "../mealdays";
import { dateOf, dayTitle, daysIn, type Range, shortDate, type Span, weekdayShort } from "../periods";
import { S } from "../strings";
import { color, energy, font, space, type } from "../tokens";
import { localDay } from "../usePeriod";
import { type Counts } from "../workoutdays";
import { type Bar, Bars, Card, EMPTY, Figure, Legend, Pointer } from "./Charts";
import { Chevron } from "./Icon";

const T = S.meals;
const E = S.deficit;
const P = S.periods;
const PLAIN = "#9aa1aa";
const tabular = { fontVariant: ["tabular-nums" as const] };

export const count = (n: number) => String(Math.round(Math.abs(n))).replace(/\B(?=(\d{3})+$)/g, ",");
/** A measure as he typed it, to a tenth. */
const tenth = (n: number) => String(Math.round(n * 10) / 10);
const signed = (n: number) => (Math.round(n) === 0 ? "0" : `${n > 0 ? "+" : "-"}${count(n)}`);
const clock = (ts: number) => new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });

/** What stands under a bar: every weekday in a week, the date once a week in a month. */
export const axisLabel = (span: Span, day: string) => (span === "week" ? weekdayShort(day) : dateOf(day) % 7 === 1 ? String(dateOf(day)) : "");

/** Which way a difference went, in a word, a colour and an arrow. */
function direction(v: number) {
  const n = Math.round(v);
  return n === 0 ? null : { up: n > 0, ink: n > 0 ? energy.surplus : energy.deficit, word: n > 0 ? E.surplus : E.deficit };
}

function Column({ mark, name, value, quiet }: { mark: ReactNode; name: string; value: string; quiet?: boolean }) {
  return (
    <View style={{ flex: 1, minWidth: 0, gap: space(0.5) }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space(1.5), minHeight: 19 }}>
        {mark}
        <Text numberOfLines={1} style={{ flexShrink: 1, color: color.sub, fontFamily: font.regular, ...type.sub }}>{name}</Text>
      </View>
      <Text numberOfLines={1} style={{ color: quiet ? color.sub : color.text, fontFamily: font.display, ...type.title, ...tabular }}>{value}</Text>
    </View>
  );
}

/** Eaten, burned and the difference side by side, which is also the key of every chart that draws them. */
function Sums({ eaten, burned, balance, soFar }: { eaten: number | null; burned: number | null; balance: number | null; soFar?: boolean }) {
  const way = balance === null ? null : direction(balance);
  const name = balance === null ? E.difference : way ? way.word : E.even;
  return (
    <View style={{ flexDirection: "row", gap: space(3) }}>
      <Column mark={<View style={{ width: 10, height: 10, borderRadius: 3, backgroundColor: PLAIN }} />} name={E.eaten} value={eaten === null ? P.none : count(eaten)} />
      <Column mark={<View style={{ width: 12, height: 2, borderRadius: 1, backgroundColor: color.text }} />} name={E.burned} value={burned === null ? P.none : count(burned)} />
      <Column mark={way ? <Pointer up={way.up} ink={soFar ? color.dim : way.ink} size={11} /> : null} name={soFar && way ? E.soFar(name) : name} value={balance === null ? P.none : count(balance)} quiet={soFar || balance === null} />
    </View>
  );
}

/** Eaten along a line with burned marked on it; what lies between them is the difference. A running day shows no difference yet. */
function EnergyLine({ eaten, burned, open }: { eaten: number; burned: number | null; open: boolean }) {
  const top = Math.max(eaten, burned ?? 0, 1);
  const gap = burned === null || open ? 0 : burned - eaten;
  const pct = (n: number) => `${(n / top) * 100}%` as const;
  return (
    <View style={{ height: 22, justifyContent: "center" }}>
      <View style={{ height: 14, borderRadius: 5, overflow: "hidden", backgroundColor: color.press }}>
        <View style={{ position: "absolute", left: 0, top: 0, bottom: 0, width: pct(gap < 0 ? (burned ?? 0) : eaten), backgroundColor: PLAIN }} />
        {gap ? <View style={{ position: "absolute", top: 0, bottom: 0, left: pct(Math.min(eaten, burned ?? 0)), width: pct(Math.abs(gap)), backgroundColor: gap > 0 ? energy.deficit : energy.surplus }} /> : null}
      </View>
      {burned !== null ? <View style={{ position: "absolute", left: pct(burned), marginLeft: burned >= top ? -2 : -1, width: 2, top: 0, bottom: 0, borderRadius: 1, backgroundColor: color.text }} /> : null}
    </View>
  );
}

/** The day's creatine: the powder with its ml, what the food held and the total, all estimates. Nothing to show draws nothing. */
export function DayCreatine({ c }: { c: Creatine | null }) {
  const K = T.creatine;
  if (!c || (!c.ml && !c.foodG)) return null;
  const grams = (g: number) => `${K.about} ${tenth(g)} g`;
  return (
    <Card title={K.title} right={<Text style={{ color: color.sub, fontFamily: font.regular, ...type.sub }}>{K.estimated}</Text>}>
      <View style={{ flexDirection: "row", gap: space(3) }}>
        <Column mark={null} name={c.ml ? `${K.powder}, ${tenth(c.ml)} ${K.ml}` : K.powder} value={grams(c.supplementG)} quiet={!c.ml} />
        <Column mark={null} name={K.food} value={grams(c.foodG)} quiet={!c.foodG} />
        <Column mark={null} name={K.total} value={grams(c.totalG)} />
      </View>
    </Card>
  );
}

/** One day's energy. Today is called so far and draws no difference, since he eats in the evening. */
export function DayEnergy({ d }: { d: MealDay }) {
  const running = d.state === "running";
  const gap = gapIn(d);
  const note = d.burned?.state === "running" ? E.burnedBy(clock(d.burned.until)) : gap === "burned" ? E.gap.burned : null;
  if (d.kcal === null && !d.burned) return null;
  return (
    <Card title={running ? E.today : E.title} right={note ? <Text style={{ flexShrink: 1, textAlign: "right", color: color.sub, fontFamily: font.regular, ...type.sub }}>{note}</Text> : null}>
      <Sums eaten={d.kcal} burned={d.burned?.kcal ?? null} balance={d.balance} soFar={running} />
      {d.kcal !== null ? <EnergyLine eaten={d.kcal} burned={d.burned?.kcal ?? null} open={d.balance === null || running} /> : null}
    </Card>
  );
}

/** Every day's eaten against burned: the bar is what he ate, the line what he burned, the colour between them the difference. */
export function EnergyTrend({ history, range, span, average, onPick }: { history: MealHistory; range: Range; span: "week" | "month"; average: Average | null; onPick: (day: string) => void }) {
  const days = new Map(history.days.map((d) => [d.day, d]));
  const bars = daysIn(range).map((day): Bar => {
    const d = days.get(day);
    const base = { key: day, label: axisLabel(span, day), strong: day === history.today };
    const name = dayTitle(day, history.today);
    if (day > history.today) return { ...base, parts: [], says: name, ahead: true };
    if (!d || !d.entries) return { ...base, parts: [], says: P.says(name, E.gap.none), blank: true };
    const burned = d.burned?.kcal;
    if (d.kcal === null) return { ...base, parts: [], mark: burned, says: P.says(name, E.gap.kcal) };
    const whole = d.state === "whole" && d.balance !== null;
    const way = whole ? direction(d.balance ?? 0) : null;
    const said = [E.ate(count(d.kcal)), burned !== undefined && E.burnt(count(burned)), way && `${count(d.balance ?? 0)} ${way.word.toLowerCase()}`, !whole && (d.state === "running" ? P.soFar : P.unfinished.toLowerCase())];
    return {
      ...base,
      parts: whole && burned !== undefined ? [{ ink: PLAIN, value: Math.min(d.kcal, burned) }, { ink: way?.ink ?? PLAIN, value: Math.abs(d.balance ?? 0) }] : [{ ink: PLAIN, value: d.kcal }],
      open: !whole,
      mark: burned,
      value: span === "week" && whole ? signed(d.balance ?? 0) : undefined,
      says: P.says(name, said.filter(Boolean).join(", ")),
    };
  });
  const drawn = bars.some((b) => !b.blank && !b.ahead);
  const e = average?.energy ?? null;
  if (!drawn && !e) return null;
  return (
    <Card title={e ? E.average(e.days) : P.noFullDays}>
      {e ? <Sums eaten={e.eaten} burned={e.burned} balance={e.balance} /> : null}
      {drawn ? <Bars bars={bars} height={170} format={count} onPick={onPick} /> : null}
      {drawn ? (
        <Legend items={[
          ...(e ? [] : [{ label: E.eaten, ink: PLAIN }, { label: E.burned, ink: color.text, mark: "line" as const }]),
          ...(bars.some((b) => b.open) ? [{ label: P.unfinished, ink: PLAIN, mark: "open" as const }] : []),
          ...(bars.some((b) => b.blank) ? [{ label: E.gap.none, ink: EMPTY, mark: "blank" as const }] : []),
        ]} />
      ) : null}
    </Card>
  );
}

function Fact({ name, value, onPress }: { name: string; value: string; onPress: () => void }) {
  return (
    <Pressable onPress={onPress} accessibilityRole="button" style={({ pressed }) => ({ minHeight: 48, flexDirection: "row", alignItems: "center", gap: space(3), borderTopWidth: 1, borderTopColor: color.hisLine, opacity: pressed ? 0.6 : 1 })}>
      <Text style={{ flexShrink: 0, color: color.text, fontFamily: font.regular, ...type.body }}>{name}</Text>
      <Text style={{ flex: 1, minWidth: 0, textAlign: "right", color: color.sub, fontFamily: font.regular, ...type.sub, ...tabular }}>{value}</Text>
      <Chevron ink={color.dim} />
    </Pressable>
  );
}

const sinceDay = (ts: number) => shortDate(localDay(4, ts * 1000));

/** Where the finished days lead: the estimated pace, his waist, his training, and a goal only when he set one. */
export function FatLoss({ pace, sets, onBody }: { pace: Pace; sets: Counts | null; onBody: () => void }) {
  const way = pace.kgWeek ? { up: pace.kgWeek > 0, ink: pace.kgWeek > 0 ? energy.surplus : energy.deficit } : null;
  const { waist, weight, goal } = pace;
  const upper = sets ? sets.push + sets.pull : 0;
  const measure = (m: NonNullable<Pace["waist"]>, unit: string) => {
    const changed = m.change !== null && m.since !== null && m.change !== 0 ? `, ${E.changed(tenth(Math.abs(m.change)), m.change < 0, sinceDay(m.since))}` : "";
    return `${tenth(m.value)} ${unit}${changed}`;
  };
  return (
    <Card title={E.fatLoss} right={pace.kgWeek !== null ? <Text style={{ color: color.sub, fontFamily: font.regular, ...type.sub }}>{pace.rough ? E.rough : E.estimate}</Text> : null}>
      <View style={{ gap: space(1) }}>
        <Figure value={pace.kgWeek === null ? P.noFullDays : pace.kgWeek ? E.about(tenth(Math.abs(pace.kgWeek))) : E.steady} unit={pace.kgWeek ? (pace.kgWeek < 0 ? E.lost : E.gained) : undefined} mark={way ? <Pointer up={way.up} ink={way.ink} size={16} /> : null} />
        {pace.balance !== null ? (
          <Text style={{ color: color.sub, fontFamily: font.regular, ...type.sub, ...tabular }}>{E.rests(`${count(pace.balance)} kcal ${(direction(pace.balance)?.word ?? E.even).toLowerCase()}`, pace.days)}</Text>
        ) : null}
      </View>
      <View style={{ marginBottom: -space(3) }}>
        <Fact name={E.waist} value={waist ? measure(waist, "cm") : E.add} onPress={onBody} />
        {weight ? <Fact name={E.weight} value={measure(weight, "kg")} onPress={onBody} /> : null}
        {goal ? <Fact name={E.toLose(tenth(goal.left))} value={goal.left <= 0 ? E.reached : goal.takes ? E.takes[goal.takes.unit](goal.takes.n) : pace.kgWeek === null ? "" : E.never} onPress={onBody} /> : null}
        {sets ? <Fact name={E.training} value={E.sets(upper, sets.legs)} onPress={() => router.push("/workout")} /> : null}
      </View>
    </Card>
  );
}
