import { useState } from "react";
import { Pressable, Text, View } from "react-native";

import { addDays, dayTitle, daysBetween, daysIn, type Range, rangeOf, shortDate, type Span } from "../periods";
import { poseOf } from "../poses";
import { S } from "../strings";
import { color, font, group as groupColor, radius, space, type } from "../tokens";
import { before, type View as PeriodView } from "../usePeriod";
import { amount, formatWeight } from "../workout";
import { exercisesIn, GROUPS, type GroupName, minutesOf, progress, repsOf, setsByGroup, total, trained, type Training, type WorkoutDay, type WorkoutHistory, weekly } from "../workoutdays";
import { type Bar, Bars, Card, EMPTY, Figure, Legend, Meter, Strip, Trend } from "./Charts";
import { ExerciseIcon } from "./ExerciseIcon";
import { axisLabel, count } from "./MealCharts";

const T = S.training;
const P = S.periods;
/** Twelve weeks of every exercise, whatever period is on screen. */
export const WEEKS = 12;
const NEUTRAL: Record<string, string> = { cardio: "#9aa1aa", other: "#6f767e" };
export const groupInk = (g: string | undefined): string => (g ? (groupColor[g as keyof typeof groupColor] ?? NEUTRAL[g]) : undefined) ?? color.dim;
const tabular = { fontVariant: ["tabular-nums" as const] };

/** The days to ask the hub for: the period, the one before it, and the weeks behind the progress lines. */
export function windowOf({ span, day }: PeriodView, today: string): Range {
  const range = rangeOf(span, day);
  const until = range.until < today ? range.until : today;
  const weeks = addDays(rangeOf("week", until).since, -7 * (WEEKS - 1));
  const past = before(range, span).since;
  return { since: past < weeks ? past : weeks, until: range.until };
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <View style={{ flex: 1, minWidth: 0, gap: space(0.5) }}>
      <Text numberOfLines={1} style={{ color: color.sub, fontFamily: font.regular, ...type.sub }}>{label}</Text>
      <Text numberOfLines={1} style={{ color: color.text, fontFamily: font.medium, ...type.row, ...tabular }}>{value}</Text>
    </View>
  );
}

/** Sets by muscle group, each against the busiest; also the key to the colours in the chart over it. */
function Groups({ days }: { days: WorkoutDay[] }) {
  const counts = setsByGroup(days);
  const shown = GROUPS.filter((g) => counts[g] > 0 || g === "push" || g === "pull" || g === "legs" || g === "core");
  const top = Math.max(1, ...shown.map((g) => counts[g]));
  return (
    <View style={{ gap: space(2.5) }}>
      {shown.map((g) => (
        <View key={g} accessible accessibilityLabel={`${T.groups[g]}, ${T.setCount(counts[g])}`} style={{ flexDirection: "row", alignItems: "center", gap: space(3) }}>
          <Text style={{ width: 56, color: color.sub, fontFamily: font.regular, ...type.sub }}>{T.groups[g]}</Text>
          <View style={{ flex: 1 }}>
            <Meter share={counts[g] / top} ink={groupInk(g)} />
          </View>
          <Text style={{ width: 32, textAlign: "right", color: counts[g] ? color.text : color.dim, fontFamily: font.medium, ...type.sub, ...tabular }}>{counts[g]}</Text>
        </View>
      ))}
    </View>
  );
}

function Trainings({ list }: { list: (Training & { day?: string })[] }) {
  return (
    <View>
      {list.map((t, i) => (
        <View key={i} style={{ minHeight: 44, flexDirection: "row", alignItems: "center", gap: space(3), borderTopWidth: i ? 1 : 0, borderTopColor: color.hisLine }}>
          <View style={{ width: 9, height: 9, borderRadius: 4.5, borderWidth: 2, borderColor: color.text }} />
          <Text style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.regular, ...type.body }}>{t.what.charAt(0).toUpperCase() + t.what.slice(1)}</Text>
          {t.day ? <Text style={{ color: color.sub, fontFamily: font.regular, ...type.sub, ...tabular }}>{shortDate(t.day)}</Text> : null}
          {t.effort ? <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub }}>{T.effort[t.effort]}</Text> : null}
          <Text style={{ color: color.text, fontFamily: font.medium, ...type.sub, ...tabular }}>{T.minutes(t.minutes)}</Text>
        </View>
      ))}
    </View>
  );
}

const partsOf = (c: Record<GroupName, number>) => GROUPS.map((g) => ({ ink: groupInk(g), value: c[g] }));

type Props = { history: WorkoutHistory; view: PeriodView; onDay: (day: string) => void; onWeek: (day: string) => void };

/** Sets a day by muscle group, with how many days he trained and what it came to. */
function Period({ history, view, onDay }: Props & { view: { span: "week" | "month"; day: string } }) {
  const { span } = view;
  const range = rangeOf(span, view.day);
  const inside = (r: Range) => history.days.filter((d) => r.since <= d.day && d.day <= r.until && history.first !== null && d.day >= history.first);
  const days = inside(range);
  const current = range.since <= history.today && history.today <= range.until;
  const past = before(range, span);
  const had = history.first !== null && history.first <= past.since ? total(setsByGroup(inside(past))) : null;
  const sets = total(setsByGroup(days));
  const minutes = minutesOf(days);
  const reps = repsOf(days);
  const map = new Map(days.map((d) => [d.day, d]));
  const bars: Bar[] = daysIn(range).map((day) => {
    const base = { key: day, label: axisLabel(span, day), strong: day === history.today };
    const name = dayTitle(day, history.today);
    if (day > history.today) return { ...base, parts: [], says: name, ahead: true };
    const d = map.get(day);
    if (!d) return { ...base, parts: [], says: P.says(name, P.noData), blank: true };
    const counts = setsByGroup([d]);
    const n = total(counts);
    const m = minutesOf([d]);
    const words = [...(n ? [T.setCount(n)] : []), ...d.trainings.map((t) => `${t.what} ${T.minutes(t.minutes)}`)];
    const now = day === history.today;
    return { ...base, parts: partsOf(counts), open: now && n > 0, ring: m > 0, value: span === "week" && n ? String(n) : undefined, says: P.says(name, words.length ? `${words.join(", ")}${now ? ` ${P.soFar}` : ""}` : now ? T.nothingYet : T.restDay) };
  });
  // The ring and the number share the room over a bar, so a week says the number and keeps the ring for days without one.
  const rows = bars.map((b) => (b.value ? { ...b, ring: false } : b));
  const ringed = rows.some((b) => b.ring);
  const list = days.flatMap((d) => d.trainings.map((t) => ({ ...t, day: d.day })));
  return (
    <Card title={T.training}>
      <Figure value={String(sets)} unit={`${T.unit(sets)}${current ? ` ${P.soFar}` : ""}`} side={[had !== null && P.before[span](String(had))]} />
      <Bars whole bars={rows} format={(n) => String(n)} onPick={onDay} />
      <Legend items={[...(ringed ? [{ label: T.whole, ink: color.text, mark: "ring" as const }] : []), ...(bars.some((b) => b.open) ? [{ label: P.unfinished, ink: "#9aa1aa", mark: "open" as const }] : []), ...(bars.some((b) => b.blank) ? [{ label: P.noData, ink: EMPTY, mark: "blank" as const }] : [])]} />
      <View style={{ flexDirection: "row", gap: space(3) }}>
        <Stat label={T.trainedDays} value={T.of(days.filter(trained).length, days.length)} />
        <Stat label={T.reps} value={count(reps)} />
        {minutes ? <Stat label={T.time} value={T.minutes(minutes)} /> : null}
      </View>
      <Groups days={days} />
      {list.length ? <Trainings list={list} /> : null}
    </Card>
  );
}

/** What he did on one day: every exercise with its sets, then the trainings logged as a whole. */
function Day({ history, view }: Props) {
  const d = history.days.find((x) => x.day === view.day);
  if (!d || history.first === null || d.day < history.first) return <Card title={T.training}><Text style={{ color: color.sub, fontFamily: font.regular, ...type.body }}>{P.noData}</Text></Card>;
  const sets = total(setsByGroup([d]));
  if (!trained(d)) return <Card title={T.training}><Text style={{ color: color.sub, fontFamily: font.regular, ...type.body }}>{d.day === history.today ? T.nothingYet : T.restDay}</Text></Card>;
  const reps = repsOf([d]);
  return (
    <Card title={T.training}>
      <Figure value={String(sets)} unit={`${T.unit(sets)}${d.day === history.today ? ` ${P.soFar}` : ""}`} side={[reps > 0 && `${count(reps)} ${T.repsUnit}`]} />
      {d.moves.length ? <Groups days={[d]} /> : null}
      <View>
        {d.moves.map((m, i) => (
          <View key={m.id} style={{ flexDirection: "row", alignItems: "center", gap: space(3), paddingVertical: space(2.5), borderTopWidth: i ? 1 : 0, borderTopColor: color.hisLine }}>
            <ExerciseIcon pose={poseOf(m)} fill={groupInk(m.group)} size={36} />
            <View style={{ flex: 1, minWidth: 0 }}>
              <Text style={{ color: color.text, fontFamily: font.medium, ...type.body }}>{m.name}</Text>
              <Text style={{ color: color.sub, fontFamily: font.regular, ...type.sub, ...tabular }}>
                {m.sets.map((n, k) => [amount(n, m.timed), formatWeight(m.kg[k], m.kinds[k] ?? undefined)].filter(Boolean).join(" at ")).join(", ")}
              </Text>
            </View>
          </View>
        ))}
      </View>
      {d.trainings.length ? <Trainings list={d.trainings} /> : null}
    </Card>
  );
}

/** Sets a week over twelve weeks; a tap opens the week. */
function Weeks({ history, view, onWeek }: Props) {
  const { until } = windowOf(view, history.today);
  const end = until < history.today ? until : history.today;
  const weeks = weekly(history, addDays(end, -7 * (WEEKS - 1)), end);
  const bars: Bar[] = weeks.map(({ from, counts }, i) => {
    const now = from <= history.today && history.today <= addDays(from, 6);
    const name = now ? P.thisWeek : T.weekOf(shortDate(from));
    const base = { key: from, label: (weeks.length - 1 - i) % 4 === 3 || i === weeks.length - 1 ? shortDate(from) : "", strong: now };
    if (!counts) return { ...base, parts: [], says: P.says(name, P.noData), blank: true };
    return { ...base, parts: partsOf(counts), open: now, says: P.says(name, `${T.setCount(total(counts))}${now ? ` ${P.soFar}` : ""}`) };
  });
  return (
    <Card title={T.perWeek}>
      <Bars whole bars={bars} format={(n) => String(n)} onPick={onWeek} />
      <Legend items={[...GROUPS.filter((g) => weeks.some((w) => w.counts && w.counts[g] > 0)).map((g) => ({ label: T.groups[g], ink: groupInk(g) })),
        ...(bars.some((b) => b.open) ? [{ label: P.unfinished, ink: "#9aa1aa", mark: "open" as const }] : []),
        ...(bars.some((b) => b.blank) ? [{ label: P.noData, ink: EMPTY, mark: "blank" as const }] : [])]} />
    </Card>
  );
}

const TILE = 84;

/** One exercise over twelve weeks: its best set on each day he did it, picked from a row of tiles. */
function Progress({ history, view, onDay }: Props) {
  const { until } = windowOf(view, history.today);
  const end = until < history.today ? until : history.today;
  const since = addDays(rangeOf("week", end).since, -7 * (WEEKS - 1));
  const days = history.days.filter((d) => since <= d.day && d.day <= end);
  const list = exercisesIn(days);
  const [chosen, setChosen] = useState<string | null>(null);
  if (!list.length) return null;
  const e = list.find((x) => x.id === chosen) ?? list[0];
  const points = progress(days, e.id);
  const first = points[0];
  const last = points[points.length - 1];
  const change = last.best - first.best;
  // A move the library does not know may be reps or seconds, so its number stands alone.
  const unit = e.timed ? T.secondsUnit : e.group === "other" ? "" : T.repsUnit;
  const from = first.day;
  const length = Math.max(1, daysBetween(from, end));
  const at = (day: string) => daysBetween(from, day) / length;
  const middle = addDays(from, Math.round(length / 2));
  const labels = length < 3 ? [{ at: 0, text: shortDate(from) }] : [{ at: 0, text: shortDate(from) }, ...(length > 20 ? [{ at: at(middle), text: shortDate(middle) }] : []), { at: 1, text: end === history.today ? S.days.today : shortDate(end) }];
  return (
    <Card title={T.progress}>
      <Strip>
        {list.map((x) => {
          const on = x.id === e.id;
          return (
            <Pressable
              key={x.id}
              onPress={() => setChosen(x.id)}
              accessibilityRole="button"
              accessibilityState={{ selected: on }}
              aria-selected={on}
              accessibilityLabel={x.name}
              style={({ pressed }) => ({ width: TILE, alignItems: "center", gap: space(1.5), paddingVertical: space(2), paddingHorizontal: space(1), borderRadius: radius.field, backgroundColor: on || pressed ? color.press : "transparent" })}
            >
              <ExerciseIcon pose={poseOf(x)} fill={groupInk(x.group)} size={44} />
              <Text numberOfLines={2} style={{ color: on ? color.text : color.sub, fontFamily: on ? font.medium : font.regular, ...type.small, textAlign: "center" }}>{x.name}</Text>
            </Pressable>
          );
        })}
      </Strip>
      <Figure
        value={String(last.best)}
        unit={[unit, last.kg ? `at ${formatWeight(last.kg, last.kind ?? undefined)}` : ""].filter(Boolean).join(" ")}
        side={[T.bestSet, points.length > 1 ? T.since(change > 0 ? `+${change}` : String(change), shortDate(from)) : T.once]}
      />
      <Trend
        dots={points.map((p) => ({ key: p.day, at: at(p.day), value: p.best, says: P.says(dayTitle(p.day, history.today), `${p.best}${unit ? ` ${unit}` : ""}${p.kg ? ` at ${formatWeight(p.kg, p.kind ?? undefined)}` : ""}`) }))}
        ink={groupInk(e.group)}
        labels={labels}
        format={(n) => String(n)}
        onPick={onDay}
      />
    </Card>
  );
}

export function TrainingHistory(props: Props) {
  const { view } = props;
  return (
    <View style={{ gap: space(3) }}>
      {view.span === "day" ? <Day {...props} /> : <Period {...props} view={{ span: view.span as Exclude<Span, "day">, day: view.day }} />}
      {view.span === "month" ? <Weeks {...props} /> : null}
      {view.span === "day" ? null : <Progress {...props} />}
    </View>
  );
}

