import { router } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useCallback, useEffect, useState } from "react";
import { Pressable, ScrollView, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { asOf, bar, type Calendar, coming, type Course, type CourseState, dayText, type Entry, planOf, type Plan, readCalendar, type Term, within } from "../src/calendar";
import { MoodBlock } from "../src/MoodBlock";
import { localDay } from "../src/periods";
import { S } from "../src/strings";
import { color, font, learned, radius, space, state as hue, tone, type } from "../src/tokens";
import { engine, useEngine } from "../src/useEngine";
import { useDoing, useMood } from "../src/useMood";
import { useRoom } from "../src/useRoom";
import { useWhere } from "../src/where";

const SECTION = "calendar";
const MAX = 720;
const DOT = 9;
/** The rail's line runs through the middle of the terms' dots. */
const RAIL = 22;
const T = S.calendar;
const tabular = { fontVariant: ["tabular-nums"] } as const;
const DATED = learned.yellow;

/** Colour says how a course stands and nothing else. */
const STAND: Record<CourseState, string> = {
  passed: hue.speaking,
  enrolled: hue.listening,
  planned: color.dim,
  failed: tone.fail,
  unplaced: color.attention,
};

const back = () => (router.canGoBack() ? router.back() : router.replace("/"));

function Heading({ children, side }: { children: string; side?: string }) {
  return (
    <View style={{ flexDirection: "row", alignItems: "baseline", gap: space(3) }}>
      <Text style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.display, ...type.title }}>{children}</Text>
      {side ? <Text style={{ color: color.dim, fontFamily: font.medium, ...type.sub, ...tabular }}>{side}</Text> : null}
    </View>
  );
}

function Line({ dot, ring, title, marks, warning, side, sideInk }: { dot: string; ring?: boolean; title: string; marks: string[]; warning?: string; side: string; sideInk?: string }) {
  return (
    <View accessible style={{ flexDirection: "row", gap: space(2.5), paddingVertical: space(2) }}>
      <View style={{ width: DOT, height: DOT, borderRadius: DOT / 2, marginTop: (type.body.lineHeight - DOT) / 2, backgroundColor: ring ? "transparent" : dot, borderWidth: ring ? 2 : 0, borderColor: dot }} />
      <View style={{ flex: 1, minWidth: 0 }}>
        <Text style={{ color: color.text, fontFamily: font.medium, ...type.body }}>{title}</Text>
        {marks.length ? <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub }}>{marks.join(S.live.sep)}</Text> : null}
        {warning ? <Text style={{ color: color.attention, fontFamily: font.regular, ...type.sub }}>{warning}</Text> : null}
      </View>
      <Text style={{ maxWidth: "45%", textAlign: "right", color: sideInk ?? color.sub, fontFamily: font.medium, ...type.body, ...tabular }}>{side}</Text>
    </View>
  );
}

function CourseLine({ c }: { c: Course }) {
  const marks = [
    c.code,
    c.state === "passed" || c.state === "failed" ? (c.grade ? T.grade(c.grade) : T.states[c.state]) : T.states[c.state],
    c.period ? T.periods[c.period] : "",
    c.tries && c.state !== "passed" ? T.retake : "",
    c.unconfirmed ? T.unconfirmed : "",
    c.note,
  ].filter(Boolean);
  return <Line dot={STAND[c.state]} title={c.name} marks={marks} warning={c.warning} side={String(c.ects)} />;
}

function EntryLine({ e, today }: { e: Entry; today: string }) {
  const marks = [T.kinds[e.kind] ?? "", e.unconfirmed ? T.unconfirmed : "", e.note].filter(Boolean);
  return <Line dot={DATED} ring title={e.title} marks={marks} side={dayText(e, today, S.days.month)} sideInk={DATED} />;
}

/** One term on the rail: its dot filled while it runs, its courses, then its dated items. */
function TermBlock({ t, entries, today, last }: { t: Term; entries: Entry[]; today: string; last: boolean }) {
  return (
    <View style={{ flexDirection: "row", gap: space(2) }}>
      <View style={{ width: RAIL, alignItems: "center" }}>
        {last ? null : <View style={{ position: "absolute", top: type.title.lineHeight / 2, bottom: -type.title.lineHeight / 2, width: 2, backgroundColor: color.line }} />}
        <View style={{ width: 14, height: 14, borderRadius: 7, marginTop: (type.title.lineHeight - 14) / 2, borderWidth: 2, borderColor: t.now ? hue.listening : color.dim, backgroundColor: t.now ? hue.listening : color.bg }} />
      </View>
      <View style={{ flex: 1, minWidth: 0, paddingBottom: space(6) }}>
        <Heading side={T.ects(t.ects)}>{t.name}</Heading>
        {t.courses.map((c) => (
          <CourseLine key={c.key} c={c} />
        ))}
        {entries.map((e) => (
          <EntryLine key={e.id} e={e} today={today} />
        ))}
      </View>
    </View>
  );
}

function Sums({ p }: { p: Plan }) {
  const t = p.totals;
  const keys = [
    ["passed", t.passed],
    ["enrolled", t.enrolled],
    ["planned", t.planned],
    ["unplaced", t.unplaced],
  ] as const;
  return (
    <View style={{ gap: space(3) }}>
      <View>
        <Text style={{ color: color.text, fontFamily: font.display, ...type.big, letterSpacing: -1 }}>{t.passed}</Text>
        <Text style={{ color: color.sub, fontFamily: font.medium, ...type.body }}>{T.passedOf(t.total)}</Text>
      </View>
      <View style={{ flexDirection: "row", gap: 2, height: 12, borderRadius: 6, overflow: "hidden", backgroundColor: color.raised }}>
        {bar(t).map((x) => (
          <View key={x.state} style={{ width: `${x.share * 100}%`, backgroundColor: STAND[x.state] }} />
        ))}
      </View>
      <View style={{ flexDirection: "row", flexWrap: "wrap", columnGap: space(5), rowGap: space(1) }}>
        {keys
          .filter(([, n]) => n > 0)
          .map(([k, n]) => (
            <View key={k} style={{ flexDirection: "row", alignItems: "center", gap: space(1.5) }}>
              <View style={{ width: DOT, height: DOT, borderRadius: DOT / 2, backgroundColor: STAND[k] }} />
              <Text style={{ color: color.sub, fontFamily: font.medium, ...type.sub, ...tabular }}>{`${n} ${T.sums[k]}`}</Text>
            </View>
          ))}
        {t.short > 0 ? <Text style={{ color: color.sub, fontFamily: font.medium, ...type.sub, ...tabular }}>{`${t.short} ${T.sums.short}`}</Text> : null}
      </View>
    </View>
  );
}

function Plans({ plans, shown, onPick }: { plans: Plan[]; shown: Plan; onPick: (id: number) => void }) {
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(2) }}>
      {plans.map((p) => {
        const on = p.id === shown.id;
        return (
          <Pressable
            key={p.id}
            onPress={() => onPick(p.id)}
            accessibilityRole="radio"
            accessibilityState={{ selected: on }}
            style={({ pressed }) => ({ minHeight: 44, maxWidth: "100%", justifyContent: "center", paddingHorizontal: space(4), borderRadius: radius.control, backgroundColor: on ? color.text : color.raised, opacity: pressed ? 0.7 : 1 })}
          >
            <Text style={{ color: on ? color.bg : color.text, fontFamily: font.medium, ...type.body }}>{p.real ? T.real : p.name}</Text>
          </Pressable>
        );
      })}
    </View>
  );
}

function Group({ title, side, courses }: { title: string; side?: string; courses: Course[] }) {
  if (!courses.length) return null;
  return (
    <View>
      <Heading side={side}>{title}</Heading>
      {courses.map((c) => (
        <CourseLine key={c.key} c={c} />
      ))}
    </View>
  );
}

/**
 * The calendar: what is dated and coming, and the study plan as a timeline of terms, the real plan
 * or one of the what-ifs beside it. Changing it is said to Diablo.
 */
export default function CalendarRoom() {
  const insets = useSafeAreaInsets();
  const s = useEngine(({ link }) => ({ link }));
  const now = useDoing();
  const m = useMood();
  const tick = useEngine((x) => x.panelTick[SECTION] ?? 0);

  const [got, setC] = useRoom<Calendar>(`panel:${SECTION}`, readCalendar);
  const [failed, setFailed] = useState(false);
  const [picked, setPicked] = useState(0);

  const load = useCallback(() => {
    void engine.panel(SECTION).then((got) => {
      const read = readCalendar(got);
      if (read) setC(read);
      setFailed(!read);
    });
  }, []);
  useEffect(load, [load, tick, s.link]);

  const c = got && asOf(got, localDay(0));
  const plan = c ? planOf(c, picked) : null;
  const named = plan && !plan.real ? plan.name : "";
  // A line he sends from here says which what-if he is looking at, so a change lands in that one.
  useWhere(SECTION, [S.rooms.calendar, named ? `What-if ${named}` : ""]);

  const soon = c ? coming(c) : [];

  return (
    <View style={{ flex: 1, backgroundColor: color.bg }}>
      <StatusBar style={m.fill === color.attention ? "dark" : "light"} />
      <MoodBlock mood={{ ...m, headline: S.rooms.calendar }} label={S.state[now]} height={118} inset={insets.top} onBack={back} backLabel={S.back} />
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: space(3.5), paddingBottom: space(6) + insets.bottom, gap: space(6), width: "100%", maxWidth: MAX, alignSelf: "center" }}>
        {failed && s.link !== "starting" ? (
          <Pressable onPress={load} accessibilityRole="button">
            <Text style={{ color: color.attention, fontFamily: font.regular, ...type.body }}>{T.offline}</Text>
          </Pressable>
        ) : null}
        {c && !plan && !soon.length ? <Text style={{ color: color.sub, fontFamily: font.regular, ...type.body }}>{T.empty}</Text> : null}
        {c && plan && c.plans.length > 1 ? <Plans plans={c.plans} shown={plan} onPick={setPicked} /> : null}
        {plan ? <Sums p={plan} /> : null}
        {c && soon.length ? (
          <View>
            <Heading>{T.coming}</Heading>
            {soon.map((e) => (
              <EntryLine key={e.id} e={e} today={c.today} />
            ))}
          </View>
        ) : null}
        {c && plan ? (
          <>
            <Group title={T.loose} courses={plan.loose} />
            {plan.terms.length ? (
              <View>
                {plan.terms.map((t, i) => (
                  <TermBlock key={t.key} t={t} entries={within(c, t)} today={c.today} last={i === plan.terms.length - 1} />
                ))}
              </View>
            ) : null}
            <Group title={T.owed} side={T.ects(plan.totals.unplaced)} courses={plan.owed} />
            <Group title={T.optional} side={T.ects(plan.totals.optional)} courses={plan.optional} />
          </>
        ) : null}
      </ScrollView>
    </View>
  );
}
