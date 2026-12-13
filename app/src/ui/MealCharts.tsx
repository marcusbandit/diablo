import { useState } from "react";
import { Pressable, Text, View } from "react-native";

import { balanceMean, burnedMean, counts, kcalMean, lacking, type MealDay, type MealHistory, nutrientMean } from "../mealdays";
import { amount as plain, type Key, KEYS, MACROS, split, unitOf } from "../meals";
import { addDays, dateOf, dayTitle, daysIn, mean, type Range, type Span, weekdayOf, weekdayShort } from "../periods";
import { S } from "../strings";
import { color, energy, font, macro, radius, space, state, type } from "../tokens";
import { before } from "../usePeriod";
import { type Bar, Bars, Card, EMPTY, Figure, Legend, Meter, Pointer } from "./Charts";

const T = S.meals;
const P = S.periods;
const PLAIN = "#9aa1aa";
/** The line of a target he set, apart from the average's white and every series. */
const GOAL = state.speaking;
const tabular = { fontVariant: ["tabular-nums" as const] };

export const count = (n: number) => String(Math.round(Math.abs(n))).replace(/\B(?=(\d{3})+$)/g, ",");
const signed = (n: number) => (Math.round(n) === 0 ? "0" : `${n > 0 ? "+" : "-"}${count(n)}`);
/** A nutrient's amount, with thousands marked the way calories are. */
const amount = (n: number | undefined) => (n !== undefined && n >= 1000 ? count(n) : plain(n));
const label = (k: Key) => T.nutrients[k] ?? k;
const inkOf = (k: Key) => (k in macro ? macro[k as keyof typeof macro] : PLAIN);
const clock = (ts: number) => new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
const byDay = (h: MealHistory) => new Map(h.days.map((d) => [d.day, d]));

/** What stands under a bar: every weekday in a week, the date once a week in a month. */
export const axisLabel = (span: Span, day: string) => (span === "week" ? weekdayShort(day) : dateOf(day) % 7 === 1 ? String(dateOf(day)) : "");

function direction(v: number) {
  const n = Math.round(v);
  return n === 0 ? null : { up: n > 0, ink: n > 0 ? energy.surplus : energy.deficit, word: n > 0 ? T.surplus : T.deficit };
}

/** The energy of some food as bar parts: split by macro when its nutrients are known, else one plain part. */
function energyParts(kcal: number, d: MealDay) {
  const parts = split(d.nutrients);
  const whole = parts ? MACROS.reduce((n, k) => n + parts[k], 0) : 0;
  if (!parts || whole <= 0 || lacking(d, "protein_g") > 0) return [{ ink: PLAIN, value: kcal }];
  return MACROS.map((k) => ({ ink: macro[k], value: (kcal * parts[k]) / whole }));
}

/** The macros in grams; a plus where some food had no number, so the true one is higher. */
function Grams({ value, short }: { value: Partial<Record<Key, number>>; short: (k: Key) => boolean }) {
  return (
    <View style={{ flexDirection: "row", gap: space(3) }}>
      {MACROS.map((k) => (
        <View key={k} style={{ flex: 1, minWidth: 0, gap: space(0.5) }}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: space(1.5) }}>
            <View style={{ width: 10, height: 10, borderRadius: 3, backgroundColor: macro[k] }} />
            <Text numberOfLines={1} style={{ flexShrink: 1, color: color.sub, fontFamily: font.regular, ...type.sub }}>{label(k)}</Text>
          </View>
          <Text style={{ color: color.text, fontFamily: font.display, ...type.title, ...tabular }}>
            {value[k] !== undefined ? `${amount(value[k])}${short(k) ? "+" : ""}` : P.none}
            {value[k] !== undefined ? <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub }}> g</Text> : null}
          </Text>
        </View>
      ))}
    </View>
  );
}

function Length({ name, value, of, parts }: { name?: string; value?: string; of: number; parts: { ink: string; value: number }[] }) {
  return (
    <View style={{ gap: space(1.5) }}>
      {name ? (
        <View style={{ flexDirection: "row", justifyContent: "space-between", gap: space(3) }}>
          <Text style={{ flexShrink: 1, color: color.sub, fontFamily: font.regular, ...type.sub }}>{name}</Text>
          <Text style={{ color: color.text, fontFamily: font.medium, ...type.sub, ...tabular }}>{value}</Text>
        </View>
      ) : null}
      <View style={{ height: 14, flexDirection: "row", gap: 2, borderRadius: 4, overflow: "hidden", backgroundColor: color.press }}>
        {parts.filter((p) => p.value > 0).map((p, i) => (
          <View key={i} style={{ width: `${(p.value / of) * 100}%`, backgroundColor: p.ink }} />
        ))}
      </View>
    </View>
  );
}

/** One day's energy: what he ate by macro, against what he burned, and which way that went. */
export function DayEnergy({ d, history }: { d: MealDay; history: MealHistory }) {
  const target = history.targets.kcal;
  const running = d.state === "running";
  const top = Math.max(d.kcal ?? 0, d.burned?.kcal ?? 0, target ?? 0, 1);
  const way = d.balance === null ? null : direction(d.balance);
  const burnedName = d.burned?.state === "running" ? T.burnedBy(clock(d.burned.until)) : d.burned?.state === "part" ? T.burnedPart : T.burned;
  return (
    <Card title={T.calories}>
      <Figure
        value={d.kcal === null ? P.noData : count(d.kcal)}
        unit={d.kcal === null ? undefined : running ? `${T.eatenUnit} ${P.soFar}` : T.eatenUnit}
        side={[target !== undefined && `${P.target} ${count(target)}`, d.without_kcal > 0 && T.missingKcal(d.without_kcal), d.state === "part" && d.without_kcal === 0 && P.unfinished]}
      />
      {d.kcal !== null || d.burned ? (
        <View style={{ gap: space(3) }}>
          {d.kcal === null ? null : <Length of={top} parts={energyParts(d.kcal, d)} />}
          <Length name={burnedName} value={d.burned ? `${count(d.burned.kcal)} ${T.kcal}` : P.noData} of={top} parts={d.burned ? [{ ink: PLAIN, value: d.burned.kcal }] : []} />
        </View>
      ) : null}
      {d.balance !== null ? (
        <View style={{ flexDirection: "row", alignItems: "center", gap: space(2), borderTopWidth: 1, borderTopColor: color.hisLine, paddingTop: space(3) }}>
          {way ? <Pointer up={way.up} ink={way.ink} size={14} /> : null}
          <Text style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.medium, ...type.row, ...tabular }}>
            {way ? `${count(d.balance)} ${T.kcal} ${way.word}${running ? ` ${P.soFar}` : ""}` : T.even}
          </Text>
        </View>
      ) : null}
      {d.kcal !== null ? <Grams value={d.nutrients} short={(k) => lacking(d, k) > 0} /> : null}
    </Card>
  );
}

/** Every other nutrient that day, against a target he set or else his own average of the 30 days before. */
export function DayNutrients({ d, history }: { d: MealDay; history: MealHistory }) {
  const past = history.days.filter((x) => x.day < d.day);
  const rows = KEYS.filter((k) => d.nutrients[k] !== undefined);
  if (!rows.length) return d.entries ? <Card title={T.nutrientsTitle}><Text style={{ color: color.sub, fontFamily: font.regular, ...type.body }}>{T.noNutrients}</Text></Card> : null;
  const usual = new Map(rows.map((k) => [k, nutrientMean(past, k)]));
  const enough = (k: Key) => (usual.get(k)?.over ?? 0) >= 3;
  const legend = [
    ...(rows.some((k) => history.targets[k] !== undefined) ? [{ label: P.target, ink: color.text, mark: "tick" as const }] : []),
    ...(rows.some((k) => history.targets[k] === undefined && enough(k)) ? [{ label: T.average30, ink: color.dim, mark: "tick" as const }] : []),
  ];
  return (
    <Card title={T.nutrientsTitle}>
      <Legend items={legend} />
      <View style={{ gap: space(3) }}>
        {rows.map((k) => {
          const value = d.nutrients[k] ?? 0;
          const target = history.targets[k];
          const mark = target ?? (enough(k) ? usual.get(k)!.value : null);
          const top = Math.max(value, (mark ?? 0) * 1.25, 1e-9);
          const gone = lacking(d, k);
          return (
            <View key={k} style={{ gap: space(0.5) }}>
              <View style={{ flexDirection: "row", alignItems: "baseline", gap: space(2) }}>
                <Text style={{ flex: 1, minWidth: 0, color: color.sub, fontFamily: font.regular, ...type.body }}>
                  {label(k)}
                  {gone ? <Text style={{ color: color.dim, ...type.small }}>{`  ${T.ofEntries(d.entries - gone, d.entries)}`}</Text> : null}
                </Text>
                <Text style={{ color: color.text, fontFamily: font.medium, ...type.body, ...tabular }}>
                  {`${amount(value)}${gone ? "+" : ""}`}
                  <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub }}>{target !== undefined ? ` / ${amount(target)} ${unitOf(k)}` : ` ${unitOf(k)}`}</Text>
                </Text>
              </View>
              <Meter share={mark === null ? 1 : value / top} tick={mark === null ? null : mark / top} tickInk={target !== undefined ? color.text : color.sub} ink={inkOf(k)} />
            </View>
          );
        })}
      </View>
    </Card>
  );
}

type Plot = { history: MealHistory; range: Range; span: "week" | "month"; onPick: (day: string) => void };

const status = (bars: Bar[]) => [
  ...(bars.some((b) => b.open) ? [{ label: P.unfinished, ink: PLAIN, mark: "open" as const }] : []),
  ...(bars.some((b) => b.blank) ? [{ label: P.noData, ink: EMPTY, mark: "blank" as const }] : []),
];

const inRange = (history: MealHistory, range: Range) => history.days.filter((d) => range.since <= d.day && d.day <= range.until);

function plotDays({ history, range, span }: Plot, draw: (d: MealDay) => Pick<Bar, "parts" | "below" | "value" | "open"> & { words: string } | null): Bar[] {
  const days = byDay(history);
  return daysIn(range).map((day) => {
    const d = days.get(day);
    const base = { key: day, label: axisLabel(span, day), strong: day === history.today };
    const name = dayTitle(day, history.today);
    if (day > history.today) return { ...base, parts: [], says: name, ahead: true };
    const found = d ? draw(d) : null;
    if (!d || !found) return { ...base, parts: [], says: P.says(name, P.noData), blank: true };
    const { words, ...bar } = found;
    return { ...base, ...bar, says: P.says(name, `${words}${d.state === "running" ? ` ${P.soFar}` : bar.open ? `, ${P.unfinished.toLowerCase()}` : ""}`) };
  });
}

/** Whether a chart has anything to draw: a frame of empty slots says less than the words over it. */
const any = (bars: Bar[]) => bars.some((b) => !b.blank && !b.ahead);
const beforeLine = (span: "week" | "month", v: { value: number } | null) => (v ? P.before[span](count(v.value)) : null);

/** Calories a day, split by macro, with the average of the finished days and the target when he set one. */
export function CalorieTrend(p: Plot) {
  const { history, range, span } = p;
  const days = inRange(history, range);
  const avg = kcalMean(days);
  const past = kcalMean(inRange(history, before(range, span)));
  const target = history.targets.kcal;
  const bars = plotDays(p, (d) => d.kcal === null ? null : { parts: energyParts(d.kcal, d), open: !counts(d), value: span === "week" ? count(d.kcal) : undefined, words: `${count(d.kcal)} ${T.kcal}` });
  const plain = days.some((d) => d.kcal !== null && energyParts(d.kcal, d).length === 1);
  const grams = Object.fromEntries(MACROS.map((k) => [k, nutrientMean(days, k)?.value])) as Partial<Record<Key, number>>;
  const split_ = days.some((d) => d.kcal !== null && energyParts(d.kcal, d).length > 1);
  return (
    <Card title={T.calories}>
      <Figure value={avg ? count(avg.value) : any(bars) ? P.noFullDays : P.noData} unit={avg ? T.aDay : undefined} side={[avg && P.overDays(avg.over), beforeLine(span, past)]} />
      {any(bars) ? (
        <>
          <Bars bars={bars} format={count} onPick={p.onPick} line={[...(avg ? [{ value: avg.value }] : []), ...(target ? [{ value: target, ink: GOAL }] : [])]} />
          <Legend items={[
            ...(avg ? [{ label: P.average, ink: color.text, mark: "line" as const }] : []),
            ...(target ? [{ label: `${P.target} ${count(target)}`, ink: GOAL, mark: "line" as const }] : []),
            ...(plain ? [{ label: T.unsplit, ink: PLAIN }] : []),
            ...status(bars),
          ]} />
        </>
      ) : null}
      {split_ ? <Grams value={grams} short={(k) => nutrientMean(days, k)?.short ?? false} /> : null}
    </Card>
  );
}

/** Eaten minus burned around zero. A day shows only when both sides are known for the same time. */
export function BalanceTrend(p: Plot) {
  const { history, range, span } = p;
  const days = inRange(history, range);
  const avg = balanceMean(days);
  const burned = burnedMean(days);
  const way = avg ? direction(avg.value) : null;
  const bars = plotDays(p, (d) => {
    if (d.balance === null) return null;
    const to = direction(d.balance);
    return {
      parts: [{ ink: to?.ink ?? PLAIN, value: Math.abs(d.balance) }], below: !!to && !to.up, open: !counts(d), value: span === "week" ? signed(d.balance) : undefined,
      words: to ? `${count(d.balance)} ${T.kcal} ${to.word}` : T.even,
    };
  });
  return (
    <Card title={T.balance}>
      <Figure
        value={avg ? (way ? count(avg.value) : T.even) : any(bars) ? P.noFullDays : P.noData}
        unit={way ? `${T.aDay} ${way.word}` : undefined}
        mark={way ? <Pointer up={way.up} ink={way.ink} size={16} /> : null}
        side={[avg && P.overDays(avg.over), burned && `${T.burned} ${count(burned.value)}`]}
      />
      {any(bars) ? (
        <>
          <Bars signed bars={bars} height={170} format={signed} onPick={p.onPick} line={avg ? [{ value: avg.value }] : []} />
          <Legend items={[
            { label: T.surplusLegend, ink: energy.surplus, mark: "up" },
            { label: T.deficitLegend, ink: energy.deficit, mark: "down" },
            ...(avg ? [{ label: P.average, ink: color.text, mark: "line" as const }] : []),
            ...status(bars),
          ]} />
        </>
      ) : null}
    </Card>
  );
}

/** A nutrient's days in a strip too small for numbers. */
function Spark({ days, k, range }: { days: Map<string, MealDay>; k: Key; range: Range }) {
  const all = daysIn(range).map((day) => days.get(day)?.nutrients[k] ?? null);
  const top = Math.max(...all.map((v) => v ?? 0), 1e-9);
  return (
    <View style={{ width: 88, height: 22, flexDirection: "row", alignItems: "flex-end", gap: all.length > 10 ? 1 : 3 }}>
      {all.map((v, i) => (
        <View key={i} style={{ flex: 1, height: v === null ? 2 : Math.max(2, (v / top) * 22), borderRadius: 1.5, backgroundColor: v === null ? color.press : inkOf(k) }} />
      ))}
    </View>
  );
}

/** One nutrient drawn large, and every nutrient under it to choose from with its own days and average. */
export function NutrientTrend(p: Plot) {
  const { history, range, span } = p;
  const days = inRange(history, range);
  const map = byDay({ ...history, days });
  const rows = KEYS.filter((k) => days.some((d) => d.nutrients[k] !== undefined));
  const [chosen, setChosen] = useState<Key>("protein_g");
  if (!rows.length) return null;
  const key = rows.includes(chosen) ? chosen : rows[0];
  const avg = nutrientMean(days, key);
  const target = history.targets[key];
  const plus = (m: { short: boolean } | null) => (m?.short ? "+" : "");
  const bars = plotDays(p, (d) => {
    const v = d.nutrients[key];
    if (v === undefined) return null;
    const gone = lacking(d, key) > 0;
    return { parts: [{ ink: inkOf(key), value: v }], open: !counts(d) || gone, value: span === "week" ? `${amount(v)}${gone ? "+" : ""}` : undefined, words: `${amount(v)}${gone ? "+" : ""} ${unitOf(key)}` };
  });
  return (
    <Card title={T.nutrientsTitle}>
      <Figure value={avg ? `${amount(avg.value)}${plus(avg)}` : P.noFullDays} unit={avg ? T.aDayOf(`${unitOf(key)} ${label(key).charAt(0).toLowerCase()}${label(key).slice(1)}`) : label(key)} side={[avg && P.overDays(avg.over)]} />
      <Bars bars={bars} format={(n) => amount(n)} onPick={p.onPick} line={[...(avg ? [{ value: avg.value }] : []), ...(target !== undefined ? [{ value: target, ink: GOAL }] : [])]} />
      <Legend items={[
        ...(avg ? [{ label: P.average, ink: color.text, mark: "line" as const }] : []),
        ...(target !== undefined ? [{ label: `${P.target} ${amount(target)}`, ink: GOAL, mark: "line" as const }] : []),
        ...status(bars),
      ]} />
      <View accessibilityRole="radiogroup" style={{ marginHorizontal: -space(2) }}>
        {rows.map((k) => {
          const m = nutrientMean(days, k);
          const on = k === key;
          return (
            <Pressable
              key={k}
              onPress={() => setChosen(k)}
              accessibilityRole="radio"
              accessibilityState={{ checked: on }}
              aria-checked={on}
              style={({ pressed }) => ({ minHeight: 48, flexDirection: "row", alignItems: "center", gap: space(3), paddingHorizontal: space(2), borderRadius: radius.field, backgroundColor: on || pressed ? color.press : "transparent" })}
            >
              <Text numberOfLines={1} style={{ flex: 1, minWidth: 0, color: on ? color.text : color.sub, fontFamily: on ? font.medium : font.regular, ...type.body }}>{label(k)}</Text>
              <Spark days={map} k={k} range={range} />
              <Text style={{ width: 84, textAlign: "right", color: color.text, fontFamily: font.medium, ...type.body, ...tabular }}>
                {m ? `${amount(m.value)}${plus(m)}` : P.none}
                {m ? <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub }}>{` ${unitOf(k)}`}</Text> : null}
              </Text>
            </Pressable>
          );
        })}
      </View>
    </Card>
  );
}
