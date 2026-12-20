import { Pressable, Text, View } from "react-native";
import Svg, { Circle, Path } from "react-native-svg";

import { type Average, type Focus, type Goal, type GoalKey, lineOfGoal, type Mark, type Stand } from "../goals";
import { gapIn, type MealDay, type MealHistory, valueOn } from "../mealdays";
import { amount as plain } from "../meals";
import { dayTitle, daysIn, type Range, weekdayLetter } from "../periods";
import { S } from "../strings";
import { color, energy, font, radius, space, state, type } from "../tokens";
import { Card } from "./Charts";
import { count } from "./MealCharts";

const T = S.meals;
const G = S.goals;
const tabular = { fontVariant: ["tabular-nums" as const] };
const FILL = "#9aa1aa";
const MISSED = energy.surplus;
const CELL = 20;
const AVERAGE = { week: 78, month: 108 };

export const nameOf = (k: GoalKey) => (k === "kcal" ? T.calories : (T.nutrients[k] ?? k));
/** A number of calories or of a nutrient, thousands marked. */
export const fig = (n: number) => (n >= 1000 ? count(n) : plain(n));
const inkOf: Record<Stand, string> = { hit: state.speaking, over: MISSED, short: MISSED, open: color.dim, room: color.dim, unknown: color.dim };

/** How a value stands, as a shape before it is a colour: a tick, up for over, down for short, a ring while the day runs, a dash for not known. */
export function StandMark({ stand, size = 16 }: { stand: Stand; size?: number }) {
  const ink = inkOf[stand];
  return (
    <Svg width={size} height={size} viewBox="0 0 16 16">
      {stand === "hit" ? (
        <>
          <Circle cx={8} cy={8} r={7} fill={ink} />
          <Path d="M4.8 8.3 7.1 10.6 11.3 5.9" stroke={color.bg} strokeWidth={1.9} strokeLinecap="round" strokeLinejoin="round" fill="none" />
        </>
      ) : stand === "over" ? (
        <Path d="M8 2 14.5 13.5H1.5Z" fill={ink} />
      ) : stand === "short" ? (
        <Path d="M8 14 1.5 2.5H14.5Z" fill={ink} />
      ) : stand === "unknown" ? (
        <Path d="M4.5 8H11.5" stroke={ink} strokeWidth={2} strokeLinecap="round" />
      ) : (
        <Circle cx={8} cy={8} r={5.6} stroke={ink} strokeWidth={1.8} fill="none" />
      )}
    </Svg>
  );
}

/** "At least 120 g", "At most 5 g", "1,900 to 2,200 kcal". */
export function bounds(g: Pick<Goal, "kind" | "low" | "high" | "unit">) {
  if (g.kind === "floor") return G.atLeast(`${fig(g.low ?? 0)} ${g.unit}`);
  if (g.kind === "ceiling") return G.atMost(`${fig(g.high ?? 0)} ${g.unit}`);
  return G.between(fig(g.low ?? 0), `${fig(g.high ?? 0)} ${g.unit}`);
}

/** "80 g to go", "1.2 g over", or the plain word for it. */
export function stands(g: Pick<Goal, "kind" | "unit">, m: Mark) {
  const by = `${fig(m.by ?? 0)} ${g.unit}`;
  if (m.state === "hit") return g.kind === "floor" ? G.hit : g.kind === "ceiling" ? G.under : G.inside;
  return m.state === "unknown" ? G.unknown : G[m.state](by);
}

/** The target as a place on a line: a tick for one number, a band for two, always at the same spot so rows can be read down. */
export function GoalLine({ goal, value, stand }: { goal: Goal; value: number; stand: Stand }) {
  const at = lineOfGoal(goal, value);
  const pct = (n: number) => `${n * 100}%` as const;
  const ink = stand === "open" || stand === "room" || stand === "unknown" ? FILL : inkOf[stand];
  const tick = (n: number) => <View key={n} style={{ position: "absolute", left: pct(n), marginLeft: -1, width: 2, top: 0, bottom: 0, borderRadius: 1, backgroundColor: color.text }} />;
  return (
    <View style={{ height: 14, justifyContent: "center" }}>
      <View style={{ height: 8, borderRadius: 4, overflow: "hidden", backgroundColor: color.press }}>
        {at.low !== null && at.high !== null ? <View style={{ position: "absolute", top: 0, bottom: 0, left: pct(at.low), width: pct(at.high - at.low), backgroundColor: "#4b4f57" }} /> : null}
        <View style={{ position: "absolute", left: 0, top: 0, bottom: 0, width: pct(at.value), borderRadius: 4, backgroundColor: ink }} />
      </View>
      {[at.low, at.high].filter((n): n is number => n !== null).map(tick)}
    </View>
  );
}

function GoalRow({ goal, d, onPress }: { goal: Goal; d: MealDay; onPress: () => void }) {
  const had = valueOn(d, goal.key);
  const mark: Mark = d.marks[goal.key] ?? { state: "unknown", by: null };
  const judged = d.state === "running" || d.state === "whole";
  const words = judged ? stands(goal, mark) : "";
  const value = had ? `${fig(had.value)}${had.short ? "+" : ""}` : S.periods.none;
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={`${nameOf(goal.key)}, ${value} ${goal.unit}, ${bounds(goal)}${words ? `, ${words}` : ""}`}
      style={({ pressed }) => ({ marginHorizontal: -space(2), paddingHorizontal: space(2), paddingVertical: space(2), borderRadius: radius.field, gap: space(0.5), backgroundColor: pressed ? color.press : "transparent" })}
    >
      <View style={{ flexDirection: "row", alignItems: "baseline", gap: space(3) }}>
        <Text style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.medium, ...type.body }}>{nameOf(goal.key)}</Text>
        <Text style={{ color: color.text, fontFamily: font.medium, ...type.body, ...tabular }}>
          {value}
          {had ? <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub }}>{` ${goal.unit}`}</Text> : null}
        </Text>
      </View>
      <GoalLine goal={goal} value={had?.value ?? 0} stand={mark.state} />
      <View style={{ flexDirection: "row", alignItems: "center", gap: space(1.5) }}>
        <Text style={{ flex: 1, minWidth: 0, color: color.dim, fontFamily: font.regular, ...type.sub, ...tabular }}>{bounds(goal)}</Text>
        {words ? <StandMark stand={mark.state} size={13} /> : null}
        {words ? <Text style={{ color: mark.state === "unknown" ? color.dim : color.text, fontFamily: font.regular, ...type.sub, ...tabular }}>{words}</Text> : null}
      </View>
    </Pressable>
  );
}

/** One day against the main targets or the rest of them. */
export function DayGoals({ d, goals, title, onOpen }: { d: MealDay; goals: Goal[]; title: string; onOpen: (k: GoalKey) => void }) {
  return (
    <Card title={title}>
      <View style={{ marginVertical: -space(2) }}>
        {goals.map((g) => <GoalRow key={g.key} goal={g} d={d} onPress={() => onOpen(g.key)} />)}
      </View>
    </Card>
  );
}

function Lead({ stand, text, quiet, onPress }: { stand: Stand; text: string; quiet?: boolean; onPress?: () => void }) {
  return (
    <Pressable onPress={onPress} disabled={!onPress} accessibilityRole={onPress ? "button" : undefined} style={({ pressed }) => ({ flexDirection: "row", alignItems: "center", gap: space(3), paddingHorizontal: space(1), paddingVertical: space(1), opacity: pressed ? 0.6 : 1 })}>
      <StandMark stand={stand} size={22} />
      <Text accessibilityRole="header" style={{ flex: 1, minWidth: 0, color: quiet ? color.sub : color.text, fontFamily: font.display, ...type.title, ...tabular }}>{text}</Text>
    </Pressable>
  );
}

/** Why a day is not judged, in place of what mattered most on it. */
export function GapLine({ d }: { d: MealDay }) {
  const gap = gapIn(d);
  return d.state === "part" && gap ? <Lead stand="unknown" text={S.deficit.gap[gap]} quiet /> : null;
}

/** The one thing that matters most, in a sentence. */
export function FocusLine({ focus, goals, when, onOpen }: { focus: Focus; goals: Goal[]; when: "now" | "day" | "average"; onOpen: (k: GoalKey) => void }) {
  const goal = goals.find((g) => g.key === focus.key);
  const name = goal ? nameOf(goal.key) : "";
  const words = goal ? stands(goal, focus) : "";
  const text = !goal ? G.allHit[when] : when === "now" && focus.state === "over" ? G.focus.over(name, words) : G.focus[when](name, words);
  return <Lead stand={focus.state} text={text} onPress={goal ? () => onOpen(goal.key) : undefined} />;
}

function Key({ stands: shown }: { stands: Stand[] }) {
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", columnGap: space(4), rowGap: space(1.5) }}>
      {shown.map((s) => (
        <View key={s} style={{ flexDirection: "row", alignItems: "center", gap: space(1.5) }}>
          <StandMark stand={s} size={12} />
          <Text style={{ color: color.sub, fontFamily: font.regular, ...type.small }}>{G.key[s]}</Text>
        </View>
      ))}
    </View>
  );
}

/** Hit or missed per target: a mark a day in a week, how many days in a month, and the average of the full days beside it. */
export function PeriodGoals({ history, goals, average, range, span, title, onOpen, onPick }: {
  history: MealHistory; goals: Goal[]; average: Average; range: Range; span: "week" | "month"; title: string; onOpen: (k: GoalKey) => void; onPick: (day: string) => void;
}) {
  const days = daysIn(range);
  const by = new Map(history.days.map((d) => [d.day, d]));
  const on = (day: string, k: GoalKey): Stand | null => (day > history.today ? null : (by.get(day)?.marks[k]?.state ?? "unknown"));
  const seen = span === "week" ? (["hit", "over", "short", "open", "unknown"] as Stand[]).filter((s) => goals.some((g) => days.some((day) => (on(day, g.key) === "room" ? "open" : on(day, g.key)) === s))) : [];
  const head = { color: color.dim, fontFamily: font.regular, ...type.small } as const;
  return (
    <Card title={title}>
      <View style={{ marginVertical: -space(1) }}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: space(2), minHeight: 32 }}>
          <View style={{ flex: 1, minWidth: 0 }} />
          {span === "week" ? (
            <View style={{ flexDirection: "row" }}>
              {days.map((day) => (
                <Pressable key={day} disabled={day > history.today} onPress={() => onPick(day)} accessibilityRole="button" accessibilityLabel={dayTitle(day, history.today)} hitSlop={{ top: 8, bottom: 4 }} style={{ width: CELL, height: 32, alignItems: "center", justifyContent: "center" }}>
                  <Text style={{ ...head, ...(day === history.today ? { color: color.text, fontFamily: font.medium } : null) }}>{weekdayLetter(day)}</Text>
                </Pressable>
              ))}
            </View>
          ) : <Text style={{ ...head, width: 64, textAlign: "right" }}>{G.daysHit}</Text>}
          <Text style={{ ...head, width: AVERAGE[span], textAlign: "right" }}>{S.periods.average}</Text>
        </View>
        {goals.map((g) => {
          const mean = average.values[g.key];
          const hits = average.hits[g.key];
          const mark = average.marks[g.key];
          return (
            <Pressable
              key={g.key}
              onPress={() => onOpen(g.key)}
              accessibilityRole="button"
              accessibilityLabel={[nameOf(g.key), hits?.of ? `${G.daysHit} ${G.of(hits.hit, hits.of)}` : "", mean ? `${S.periods.average} ${fig(mean.value)} ${g.unit}` : "", mark ? stands(g, mark) : ""].filter(Boolean).join(", ")}
              style={({ pressed }) => ({ flexDirection: "row", alignItems: "center", gap: space(2), minHeight: 44, marginHorizontal: -space(2), paddingHorizontal: space(2), borderRadius: radius.field, backgroundColor: pressed ? color.press : "transparent" })}
            >
              <Text numberOfLines={2} style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.regular, ...type.sub }}>{nameOf(g.key)}</Text>
              {span === "week" ? (
                <View style={{ flexDirection: "row" }}>
                  {days.map((day) => {
                    const s = on(day, g.key);
                    return <View key={day} style={{ width: CELL, alignItems: "center" }}>{s ? <StandMark stand={s} size={14} /> : null}</View>;
                  })}
                </View>
              ) : <Text style={{ width: 64, textAlign: "right", color: color.text, fontFamily: font.regular, ...type.sub, ...tabular }}>{hits?.of ? G.of(hits.hit, hits.of) : S.periods.none}</Text>}
              <View style={{ width: AVERAGE[span], flexDirection: "row", alignItems: "center", justifyContent: "flex-end", gap: space(1.5) }}>
                {span === "month" && mark ? <StandMark stand={mark.state} size={13} /> : null}
                <Text numberOfLines={1} style={{ color: color.text, fontFamily: font.medium, ...type.sub, ...tabular }}>
                  {mean ? `${fig(mean.value)}${mean.short ? "+" : ""}` : S.periods.none}
                  {mean ? <Text style={head}>{` ${g.unit}`}</Text> : null}
                </Text>
              </View>
            </Pressable>
          );
        })}
      </View>
      {seen.length ? <Key stands={seen} /> : null}
    </Card>
  );
}
