import { type ReactNode, useEffect, useState } from "react";
import { Linking, Pressable, Text, View } from "react-native";

import { type Body, bodyAct, fine, type Goal, type GoalDetail, type Pace, readGoalDetail, targetAct, typed } from "../goals";
import { counts, type MealHistory, valueOn } from "../mealdays";
import { dayTitle, daysIn, type Range, type Span } from "../periods";
import { S } from "../strings";
import { color, font, macro, space, state, type } from "../tokens";
import { engine } from "../useEngine";
import { type Bar, Bars, EMPTY, Legend, Meter } from "./Charts";
import { bounds, fig, GoalLine, nameOf, StandMark, stands } from "./Goals";
import { axisLabel } from "./MealCharts";
import { Button, NumberField, Sheet } from "./Sheet";

const G = S.goals;
const P = S.periods;
const PLAIN = "#9aa1aa";
const tabular = { fontVariant: ["tabular-nums" as const] };

function Part({ title, children }: { title: string; children: ReactNode }) {
  return (
    <View style={{ gap: space(2) }}>
      <Text accessibilityRole="header" style={{ color: color.sub, fontFamily: font.medium, ...type.sub }}>{title}</Text>
      {children}
    </View>
  );
}

type Save = (act: Record<string, unknown>) => Promise<void>;

/** Saves once at a time; the sheet stays, with what he typed, when the hub says no. */
function useSave(onSave: Save): [boolean, (act: Record<string, unknown>) => void] {
  const [busy, setBusy] = useState(false);
  return [busy, (act) => {
    if (busy) return;
    setBusy(true);
    void onSave(act).finally(() => setBusy(false));
  }];
}

function Trouble({ text }: { text: string }) {
  return <Text accessibilityLiveRegion="polite" style={{ color: color.attention, fontFamily: font.regular, ...type.sub }}>{text.charAt(0).toUpperCase() + text.slice(1)}</Text>;
}

const inkFor = (goal: Goal) => (goal.key in macro ? macro[goal.key as keyof typeof macro] : PLAIN);

function GoalBars({ goal, history, range, span, onPick }: { goal: Goal; history: MealHistory; range: Range; span: "week" | "month"; onPick: (day: string) => void }) {
  const by = new Map(history.days.map((d) => [d.day, d]));
  const bars = daysIn(range).map((day): Bar => {
    const d = by.get(day);
    const base = { key: day, label: axisLabel(span, day), strong: day === history.today };
    const name = dayTitle(day, history.today);
    if (day > history.today) return { ...base, parts: [], says: name, ahead: true };
    const had = d ? valueOn(d, goal.key) : null;
    if (!d || !d.entries) return { ...base, parts: [], says: P.says(name, S.deficit.gap.none), blank: true };
    if (!had) return { ...base, parts: [], says: P.says(name, G.unknown) };
    const plus = had.short ? "+" : "";
    const open = !counts(d) || had.short;
    return { ...base, parts: [{ ink: inkFor(goal), value: had.value }], open, value: span === "week" ? `${fig(had.value)}${plus}` : undefined, says: P.says(name, `${fig(had.value)}${plus} ${goal.unit}${d.state === "running" ? ` ${P.soFar}` : open ? `, ${P.unfinished.toLowerCase()}` : ""}`) };
  });
  if (!bars.some((b) => !b.blank && !b.ahead)) return null;
  const ends = [goal.low, goal.high].filter((n): n is number => n !== null);
  return (
    <View style={{ gap: space(3) }}>
      <Bars bars={bars} format={fig} onPick={onPick} line={ends.map((value) => ({ value, ink: state.speaking }))} />
      <Legend items={[
        { label: bounds(goal), ink: state.speaking, mark: "line" },
        ...(bars.some((b) => b.open) ? [{ label: P.unfinished, ink: PLAIN, mark: "open" as const }] : []),
        ...(bars.some((b) => b.blank) ? [{ label: S.deficit.gap.none, ink: EMPTY, mark: "blank" as const }] : []),
      ]} />
    </View>
  );
}

const asText = (n: number | null) => (n === null ? "" : String(n));

/** One nutrient: how it stands, why its target is what it is, what gave the most of it, and the target itself to change. */
export function GoalSheet({ goal, history, range, span, day, inset, error, onPick, onSave, onClose }: {
  goal: Goal; history: MealHistory; range: Range; span: Span; day: string; inset: number; error: string; onPick: (day: string) => void; onSave: Save; onClose: () => void;
}) {
  const [detail, setDetail] = useState<GoalDetail | null | undefined>(undefined);
  const [low, setLow] = useState(asText(goal.low));
  const [high, setHigh] = useState(asText(goal.high));
  useEffect(() => {
    let here = true;
    void engine.mealGoal(goal.key, range.since, range.until < history.today ? range.until : history.today).then((v) => here && setDetail(readGoalDetail(v)));
    return () => void (here = false);
  }, [goal.key, range.since, range.until, history.today]);

  const d = span === "day" ? history.days.find((x) => x.day === day) : undefined;
  const had = d ? valueOn(d, goal.key) : null;
  const mean = history.average?.values[goal.key];
  const value = span === "day" ? had : (mean ?? null);
  const judged = span === "day" ? d?.marks[goal.key] : history.average?.marks[goal.key];
  const mark = judged ?? { state: "unknown" as const, by: null };
  const changed = (goal.low !== null && low !== asText(goal.low)) || (goal.high !== null && high !== asText(goal.high));
  const lowN = typed(low);
  const highN = typed(high);
  const ok = goal.kind === "range" ? lowN !== null && highN !== null && lowN < highN : goal.kind === "floor" ? lowN !== null : highN !== null;
  const [busy, send] = useSave(onSave);
  const save = () => changed && ok && send(targetAct(goal.key, goal.kind === "ceiling" ? null : lowN, goal.kind === "floor" ? null : highN));
  const top = detail?.foods[0]?.amount ?? 1;
  const source = goal.by !== "him" ? goal.source : null;

  return (
    <Sheet onClose={onClose} inset={inset}>
      <View style={{ gap: space(1.5) }}>
        <View style={{ flexDirection: "row", alignItems: "baseline", gap: space(3) }}>
          <Text accessibilityRole="header" style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.display, ...type.title }}>{nameOf(goal.key)}</Text>
          <Text style={{ color: color.text, fontFamily: font.display, ...type.title, ...tabular }}>
            {value ? `${fig(value.value)}${value.short ? "+" : ""}` : P.none}
            <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub }}>{` ${span === "day" ? goal.unit : S.meals.aDayOf(goal.unit)}`}</Text>
          </Text>
        </View>
        {span === "day" ? <GoalLine goal={goal} value={value?.value ?? 0} stand={mark.state} /> : null}
        <View style={{ flexDirection: "row", alignItems: "center", gap: space(1.5) }}>
          <Text style={{ flex: 1, minWidth: 0, color: color.sub, fontFamily: font.regular, ...type.sub, ...tabular }}>{bounds(goal)}</Text>
          {judged ? <StandMark stand={mark.state} size={13} /> : null}
          {judged ? <Text style={{ color: color.text, fontFamily: font.regular, ...type.sub, ...tabular }}>{stands(goal, mark)}</Text> : null}
        </View>
      </View>
      {span !== "day" ? <GoalBars goal={goal} history={history} range={range} span={span} onPick={onPick} /> : null}
      <Part title={goal.by === "him" ? G.yours : G.why}>
        <Text style={{ color: color.text, fontFamily: font.regular, ...type.body }}>{goal.by === "him" ? G.suggests(bounds({ ...goal, ...goal.suggested })) : goal.why}</Text>
        {source ? (
          <Pressable onPress={() => void Linking.openURL(source.url)} accessibilityRole="link" hitSlop={space(2)} style={({ pressed }) => ({ alignSelf: "flex-start", opacity: pressed ? 0.6 : 1 })}>
            <Text style={{ color: color.sub, fontFamily: font.regular, textDecorationLine: "underline", ...type.sub }}>{G.source(source.name)}</Text>
          </Pressable>
        ) : null}
      </Part>
      {detail === undefined || detail?.foods.length ? (
        <Part title={G.foods}>
          <View style={{ gap: space(2.5), minHeight: 40 }}>
            {detail?.foods.map((f) => (
              <View key={f.name}>
                <View style={{ flexDirection: "row", alignItems: "baseline", gap: space(3) }}>
                  <Text style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.regular, ...type.body }}>{f.times > 1 ? G.times(f.name, f.times) : f.name}</Text>
                  <Text style={{ color: color.text, fontFamily: font.medium, ...type.sub, ...tabular }}>{`${fig(f.amount)} ${goal.unit}`}</Text>
                </View>
                <Meter share={f.amount / top} ink={inkFor(goal)} height={6} />
              </View>
            ))}
          </View>
        </Part>
      ) : null}
      <Part title={G.target}>
        {goal.kind !== "ceiling" ? <NumberField name={goal.kind === "range" ? G.from : G.atLeastName} unit={goal.unit} value={low} onChange={setLow} onSubmit={save} /> : null}
        {goal.kind !== "floor" ? <NumberField name={goal.kind === "range" ? G.to : G.atMostName} unit={goal.unit} value={high} onChange={setHigh} onSubmit={save} /> : null}
      </Part>
      {error ? <Trouble text={error} /> : null}
      <View style={{ flexDirection: "row", gap: space(2) }}>
        {goal.by === "him" && !changed ? <Button text={G.reset} disabled={busy} onPress={() => send(targetAct(goal.key, null, null))} /> : null}
        <Button text={changed ? S.meals.cancel : G.close} onPress={onClose} />
        {changed ? <Button text={S.meals.save} kind="primary" onPress={save} disabled={!ok || busy} /> : null}
      </View>
    </Sheet>
  );
}

/** A waist, a weight and a goal, each only if he wants it. */
export function BodySheet({ pace, inset, error, onSave, onClose }: { pace: Pace; inset: number; error: string; onSave: Save; onClose: () => void }) {
  const was: Body = { waist: asText(pace.waist?.value ?? null), weight: asText(pace.weight?.value ?? null), goal: asText(pace.goal?.kg ?? null) };
  const [now, setNow] = useState(was);
  const act = bodyAct(was, now);
  const changed = Object.keys(act.args).length > 0;
  const ok = fine(now.waist) && fine(now.weight) && fine(now.goal);
  const [busy, send] = useSave(onSave);
  const save = () => changed && ok && send(act);
  const field = (k: keyof Body, name: string, unit: string) => <NumberField name={name} unit={unit} value={now[k]} onChange={(v) => setNow((x) => ({ ...x, [k]: v }))} onSubmit={save} />;
  return (
    <Sheet onClose={onClose} inset={inset}>
      <Text accessibilityRole="header" style={{ color: color.text, fontFamily: font.display, ...type.title }}>{S.deficit.body}</Text>
      <View style={{ gap: space(3) }}>
        {field("waist", S.deficit.waist, "cm")}
        {field("weight", S.deficit.weight, "kg")}
        {field("goal", S.deficit.goalField, "kg")}
      </View>
      {error ? <Trouble text={error} /> : null}
      <View style={{ flexDirection: "row", gap: space(2) }}>
        <Button text={S.meals.cancel} onPress={onClose} />
        <Button text={S.meals.save} kind="primary" onPress={save} disabled={!changed || !ok || busy} />
      </View>
    </Sheet>
  );
}
