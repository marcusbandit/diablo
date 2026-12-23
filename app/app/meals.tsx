import { router, useFocusEffect } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { type ComponentRef, type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { BackHandler, Image, Platform, Pressable, ScrollView, Text, TextInput, View, useWindowDimensions } from "react-native";
import { useReanimatedKeyboardAnimation } from "react-native-keyboard-controller";
import Animated, { useAnimatedStyle } from "react-native-reanimated";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { health } from "../modules/diablo-health";
import { HubError } from "../src/engine/hub";
import { newClientId } from "../src/engine/store";
import {
  type Amounts,
  amount,
  canSave,
  type Draft,
  editAct,
  keepAct,
  type Key,
  type Line,
  lineFood,
  lineOf,
  logItemsAct,
  logTextAct,
  MACROS,
  type Meal,
  readDraft,
  reestimateAct,
  removeAct,
  totals,
} from "../src/meals";
import type { GoalKey } from "../src/goals";
import { readMealHistory } from "../src/mealdays";
import { MoodBlock } from "../src/MoodBlock";
import { addDays, rangeOf } from "../src/periods";
import { pickPhotos } from "../src/pick";
import { S } from "../src/strings";
import { color, font, radius, space, type } from "../src/tokens";
import { Card, SpanSwitch, Stepper } from "../src/ui/Charts";
import { Barcode, Cross, Picture, Plus } from "../src/ui/Icon";
import { DayGoals, FocusLine, GapLine, PeriodGoals } from "../src/ui/Goals";
import { BodySheet, GoalSheet } from "../src/ui/GoalSheet";
import { count, DayCreatine, DayEnergy, EnergyTrend, FatLoss } from "../src/ui/MealCharts";
import { Group, Line as SettingLine } from "../src/ui/SettingsRows";
import { Button, Sheet } from "../src/ui/Sheet";
import { useStored } from "../src/ui/Stored";
import { engine, useEngine } from "../src/useEngine";
import { useDoing, useMood } from "../src/useMood";
import { useProducts } from "../src/useProducts";
import { recall, remember } from "../src/useRoom";
import { localDay, useHeld, useLogDay, usePeriod, type View as PeriodView } from "../src/usePeriod";
import { type Counts, readWorkoutHistory, setsByGroup } from "../src/workoutdays";

const SECTION = "meals";
/** Two columns of cards from here, each still wide enough for a month of bars. */
const WIDE = 720;
/** The meal day rolls over at this hour, as on the hub. */
const DAY_ROLL = 4;
/** The training day rolls over at this one. */
const TRAIN_ROLL = 7;
const ROW = 56;
const MAX = 980;
/** The hub gives the estimate a minute, so a log waits a little longer than that. */
const LOG_MS = 120_000;
const T = S.meals;

type Editing = {
  mode: "photo" | "edit";
  meal: Meal | null;
  uri: string | null;
  photo: string | null;
  looking: boolean;
  error: string;
  what: string;
  lines: Line[];
  /** Kept across a retry, so a log whose answer was lost is not stored twice. */
  clientId: string;
};

type Pending = { key: string; what: string };

/** A day comes with its entries and what matters most on it, a week or month with its averages. */
async function readHistory(view: PeriodView, today: string) {
  const { span, day } = view;
  const { since, until } = rangeOf(span, day, today);
  return readMealHistory(remember("meals", view, await engine.mealDays(since, until, span === "day" ? { detail: day } : { average: since })));
}

/** His sets of the last seven training days by muscle group, for the fat loss card. */
async function readSets() {
  const today = localDay(TRAIN_ROLL);
  const history = readWorkoutHistory(await engine.workoutDays(addDays(today, -6), today));
  return history && setsByGroup(history.days);
}

const lastHistory = recall("meals", readMealHistory, true);

const hasNutrients = (n: Amounts | null) => !!n && Object.keys(n).some((k) => k !== "creatine_g");
const label = (k: Key) => T.nutrients[k] ?? k;
const clock = (ts: number) => new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });

function macroLine(n: Amounts | null) {
  if (!n) return "";
  return MACROS.filter((k) => n[k] !== undefined)
    .map((k) => `${amount(n[k])} g ${label(k).toLowerCase()}`)
    .join(", ");
}

function Heading({ children }: { children: string }) {
  return <Text style={{ color: color.dim, fontFamily: font.medium, ...type.small, letterSpacing: 0.2 }}>{children}</Text>;
}

function Chip({ label: text, onPress, ink = color.text }: { label: string; onPress: () => void; ink?: string }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      style={({ pressed }) => ({ alignSelf: "flex-start", backgroundColor: color.press, opacity: pressed ? 0.7 : 1, borderRadius: radius.control, paddingHorizontal: space(3), paddingVertical: space(2) })}
    >
      <Text style={{ color: ink, fontFamily: font.medium, ...type.sub }}>{text}</Text>
    </Pressable>
  );
}

function MealRow({ m, last, onPress, onReestimate, busy }: { m: Meal; last: boolean; onPress: () => void; onReestimate: () => void; busy: boolean }) {
  const line = macroLine(m.nutrients);
  return (
    <View style={{ borderBottomWidth: last ? 0 : 1, borderBottomColor: color.hisLine, paddingVertical: space(2.5), gap: space(2) }}>
      <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={m.what} style={({ pressed }) => ({ flexDirection: "row", alignItems: "flex-start", gap: space(3), opacity: pressed ? 0.6 : 1 })}>
        <Text style={{ width: 44, color: color.dim, fontFamily: font.medium, ...type.sub, paddingTop: 1 }}>{clock(m.ts)}</Text>
        <View style={{ flex: 1, minWidth: 0, gap: space(0.5) }}>
          <Text style={{ color: color.text, fontFamily: font.medium, ...type.body }}>{m.what}</Text>
          {line ? <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub }}>{line}</Text> : null}
          {m.app ? (
            <Text style={{ color: color.sub, fontFamily: font.medium, ...type.sub }}>
              {m.app}
              {m.twin !== null ? <Text style={{ color: color.attention }}>{` · ${T.twin}`}</Text> : null}
            </Text>
          ) : null}
        </View>
        <Text style={{ color: color.text, fontFamily: font.medium, ...type.body }}>
          {m.kcal !== null ? count(m.kcal) : ""}
          {m.kcal !== null ? <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub }}> kcal</Text> : null}
        </Text>
      </Pressable>
      {(!hasNutrients(m.nutrients) && !m.app) || m.partial ? (
        <View style={{ paddingLeft: 44 + space(3) }}>
          {busy ? <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub }}>{T.estimating}</Text> : <Chip label={T.reestimate} onPress={onReestimate} />}
        </View>
      ) : null}
    </View>
  );
}

function PendingRow({ p }: { p: Pending }) {
  return (
    <View style={{ minHeight: ROW, flexDirection: "row", alignItems: "center", gap: space(3), borderBottomWidth: 1, borderBottomColor: color.line, paddingVertical: space(2.5) }}>
      <Text style={{ width: 44, color: color.dim, fontFamily: font.medium, ...type.sub }}>{clock(Date.now() / 1000)}</Text>
      <Text style={{ flex: 1, minWidth: 0, color: color.sub, fontFamily: font.medium, ...type.body }}>{p.what}</Text>
      <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub }}>{T.estimating}</Text>
    </View>
  );
}

function Photo({ uri, stored }: { uri: string | null; stored: string | null }) {
  const kept = useStored(uri ? null : stored);
  const source = uri ? { uri } : kept.source;
  if (!source) return null;
  return <Image source={source} onLoad={kept.onLoad} resizeMode="cover" accessibilityIgnoresInvertColors style={{ width: "100%", height: 190, borderRadius: radius.card, backgroundColor: color.raised }} />;
}

function FoodLine({ line, set, onRemove }: { line: Line; set: (l: Line) => void; onRemove: () => void }) {
  const f = lineFood(line);
  const field = { backgroundColor: color.raised, borderRadius: radius.field, paddingHorizontal: space(3), paddingVertical: space(2.5), color: color.text, fontFamily: font.regular, ...type.body } as const;
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: space(2) }}>
      <TextInput
        value={line.name}
        onChangeText={(name) => set({ ...line, name })}
        placeholder={T.foodName}
        placeholderTextColor={color.dim}
        accessibilityLabel={T.foodName}
        autoCapitalize="sentences"
        style={[field, { flex: 1, minWidth: 0 }]}
      />
      <View style={{ flexDirection: "row", alignItems: "center", backgroundColor: color.raised, borderRadius: radius.field, paddingRight: space(3) }}>
        <TextInput
          value={line.grams}
          onChangeText={(grams) => set({ ...line, grams: grams.replace(/[^0-9.,]/g, "") })}
          keyboardType="number-pad"
          accessibilityLabel={`${line.name} ${line.base?.unit ?? T.grams}`}
          style={[field, { width: 64, textAlign: "right", paddingRight: space(1) }]}
        />
        <Text style={{ color: color.dim, fontFamily: font.regular, ...type.body }}>{line.base?.unit ?? T.grams}</Text>
      </View>
      <Text style={{ width: 52, textAlign: "right", color: f.kcal === null ? color.dim : color.sub, fontFamily: font.medium, ...type.sub }}>{f.kcal === null ? "" : `${f.kcal}`}</Text>
      <Pressable onPress={onRemove} accessibilityRole="button" accessibilityLabel={`${T.remove} ${line.name}`} hitSlop={space(2)} style={({ pressed }) => ({ width: 32, height: 40, alignItems: "center", justifyContent: "center", opacity: pressed ? 0.5 : 1 })}>
        <Cross ink={color.dim} size={12} />
      </Pressable>
    </View>
  );
}

function MealSheet({ sheet, set, onSave, onKeep, onRemove, onCancel, inset }: { sheet: Editing; set: (s: Editing) => void; onSave: () => void; onKeep: () => void; onRemove: () => void; onCancel: () => void; inset: number }) {
  const foods = sheet.lines.map(lineFood);
  const sum = totals(foods);
  const setLine = (key: string, l: Line) => set({ ...sheet, lines: sheet.lines.map((x) => (x.key === key ? l : x)) });
  return (
    <Sheet onClose={onCancel} inset={inset}>
          <Photo uri={sheet.uri} stored={sheet.photo} />
          {sheet.looking ? (
            <Text style={{ color: color.sub, fontFamily: font.medium, ...type.body }}>{T.looking}</Text>
          ) : (
            <>
              {sheet.error ? <Text style={{ color: color.attention, fontFamily: font.regular, ...type.body }}>{sheet.error}</Text> : null}
              <View style={{ gap: space(1.5) }}>
                <Heading>{T.what}</Heading>
                <TextInput
                  value={sheet.what}
                  onChangeText={(what) => set({ ...sheet, what })}
                  accessibilityLabel={T.what}
                  autoCapitalize="sentences"
                  style={{ backgroundColor: color.raised, borderRadius: radius.field, paddingHorizontal: space(3), paddingVertical: space(2.5), color: color.text, fontFamily: font.medium, ...type.body }}
                />
              </View>
              <View style={{ gap: space(2) }}>
                <Heading>{T.foods}</Heading>
                {sheet.lines.map((l) => (
                  <FoodLine key={l.key} line={l} set={(x) => setLine(l.key, x)} onRemove={() => set({ ...sheet, lines: sheet.lines.filter((x) => x.key !== l.key) })} />
                ))}
                <Pressable
                  onPress={() => set({ ...sheet, lines: [...sheet.lines, lineOf(null)] })}
                  accessibilityRole="button"
                  style={({ pressed }) => ({ flexDirection: "row", alignItems: "center", gap: space(2), alignSelf: "flex-start", paddingVertical: space(2), opacity: pressed ? 0.6 : 1 })}
                >
                  <Plus ink={color.sub} size={14} />
                  <Text style={{ color: color.sub, fontFamily: font.medium, ...type.body }}>{T.addFood}</Text>
                </Pressable>
              </View>
              <View style={{ gap: space(1), paddingTop: space(1), borderTopWidth: 1, borderTopColor: color.line }}>
                <View style={{ flexDirection: "row", alignItems: "baseline", justifyContent: "space-between", paddingTop: space(2) }}>
                  <Text style={{ color: color.text, fontFamily: font.medium, ...type.body }}>{T.total}</Text>
                  {sum.kcal !== null ? (
                    <Text style={{ color: color.text, fontFamily: font.display, ...type.title }}>
                      {sum.unknown ? `${sum.kcal}+` : sum.kcal}
                      <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub }}> kcal</Text>
                    </Text>
                  ) : null}
                </View>
                {macroLine(sum.n) ? <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub }}>{macroLine(sum.n)}</Text> : null}
              </View>
            </>
          )}
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(2) }}>
            {sheet.mode === "edit" ? <Button text={T.remove} kind="danger" onPress={onRemove} /> : null}
            {sheet.meal && sheet.meal.twin !== null ? <Button text={T.keepBoth} onPress={onKeep} /> : null}
            <Button text={T.cancel} onPress={onCancel} />
            <Button text={sheet.mode === "edit" ? T.save : T.logIt} kind="primary" onPress={onSave} disabled={sheet.looking || !canSave(sheet.lines)} />
          </View>
    </Sheet>
  );
}

export default function MealsRoom() {
  const insets = useSafeAreaInsets();
  const { width: windowWidth } = useWindowDimensions();
  const [width, setWidth] = useState(windowWidth);
  const wide = width >= WIDE;
  const s = useEngine(({ link }) => ({ link }));
  const now = useDoing();
  const m = useMood();
  const tick = useEngine((x) => x.panelTick[SECTION] ?? 0);

  const known = useLogDay(DAY_ROLL);
  const period = usePeriod("day", known.today, known.first, true);
  const { span, day } = period;
  const held = useHeld({ span, day }, (view) => readHistory(view, known.today), `${tick}/${s.link}`, (view) => lastHistory(view, known.today));
  const data = held.data;
  useEffect(() => {
    if (held.fresh) known.hear(held.fresh);
  }, [held.fresh]);
  /** Entries he just removed, or said are two meals, until the hub's answer is read again. */
  const [removed, setRemoved] = useState<number[]>([]);
  const [settled, setSettled] = useState<number[]>([]);
  const [error, setError] = useState("");
  const [text, setText] = useState("");
  const [pending, setPending] = useState<Pending[]>([]);
  const [busyIds, setBusyIds] = useState<number[]>([]);
  const [sheet, setSheet] = useState<Editing | null>(null);
  const looking = useRef(0);
  const retry = useRef<{ text: string; key: string } | null>(null);

  const [synced, setSynced] = useState<boolean | null>(null);
  useFocusEffect(
    useCallback(() => {
      if (health.available) void health.status().then((x) => setSynced(x.mealsWrite && x.mealsRead), () => undefined);
    }, []),
  );

  const [opened, setOpened] = useState<GoalKey | null>(null);
  const [body, setBody] = useState(false);
  const [sets, setSets] = useState<Counts | null>(null);
  useFocusEffect(
    useCallback(() => {
      if (s.link === "online") void readSets().then((x) => x && setSets(x));
    }, [s.link]),
  );

  const load = held.reload;
  const scans = useProducts().module?.on === true;

  const send = async (act: Record<string, unknown>): Promise<boolean> => {
    setError("");
    const out = await engine.act(act, SECTION, LOG_MS);
    if ("error" in out) setError(out.error);
    await load();
    return !("error" in out);
  };

  /** The newest entry is always today's, so that is the page to see it on. */
  const showToday = () => {
    if (span !== "day" || day !== known.today) period.home();
  };

  const logText = () => {
    const said = text.trim();
    if (!said) return;
    setText("");
    const key = retry.current?.text === said ? retry.current.key : newClientId("meal");
    retry.current = null;
    const p = { key, what: said.charAt(0).toUpperCase() + said.slice(1) };
    setPending((cur) => [p, ...cur]);
    showToday();
    void send(logTextAct(said, key)).then((ok) => {
      setPending((cur) => cur.filter((x) => x.key !== key));
      if (ok) return;
      retry.current = { text: said, key };
      setText((cur) => cur || said);
    });
  };

  const fromPhoto = async () => {
    const [picked] = await pickPhotos(1).catch(() => []);
    if (!picked) return;
    const ticket = ++looking.current;
    setSheet({ mode: "photo", meal: null, uri: picked.uri, photo: null, looking: true, error: "", what: "", lines: [], clientId: newClientId("meal") });
    const update = (patch: Partial<Editing>) => setSheet((cur) => (cur && cur.mode === "photo" && looking.current === ticket ? { ...cur, ...patch } : cur));
    let photo: string | null = null;
    try {
      photo = (await engine.upload(picked.name, picked.type, await picked.read())).id;
      const draft: Draft | null = readDraft(await engine.mealPhoto(photo));
      if (!draft) throw new HubError(422, "no food");
      update({ looking: false, photo, what: draft.what, lines: draft.items.map(lineOf) });
    } catch (e) {
      const none = e instanceof HubError && e.status === 422 && /food/i.test(e.message);
      update({ looking: false, photo, error: none ? T.noFood : T.photoFailed, lines: [lineOf(null)] });
    }
  };

  const openMeal = (meal: Meal) =>
    setSheet({
      mode: "edit",
      meal,
      uri: null,
      photo: meal.photo,
      looking: false,
      error: "",
      what: meal.what,
      lines: meal.items.length ? meal.items.map(lineOf) : [{ ...lineOf(null), name: meal.what }],
      clientId: "",
    });

  const close = () => {
    looking.current += 1;
    setSheet(null);
  };

  const save = () => {
    if (!sheet || !canSave(sheet.lines)) return;
    const kept = sheet;
    close();
    if (kept.mode === "edit" && kept.meal) {
      const id = kept.meal.id;
      setBusyIds((cur) => [...cur, id]);
      void send(editAct(id, kept.lines, kept.what)).then((ok) => {
        setBusyIds((cur) => cur.filter((x) => x !== id));
        if (!ok) setSheet((cur) => cur ?? kept);
      });
      return;
    }
    const p = { key: kept.clientId, what: kept.what.trim() || kept.lines.map((l) => l.name.trim()).filter(Boolean).join(", ") };
    setPending((cur) => [p, ...cur]);
    showToday();
    void send(logItemsAct(kept.lines, kept.what, kept.photo, kept.clientId)).then((ok) => {
      setPending((cur) => cur.filter((x) => x.key !== p.key));
      if (!ok) setSheet((cur) => cur ?? kept);
    });
  };

  const remove = () => {
    const meal = sheet?.meal;
    if (!meal) return;
    close();
    setRemoved((cur) => [...cur, meal.id]);
    void send(removeAct(meal.id)).then(() => setRemoved((cur) => cur.filter((x) => x !== meal.id)));
  };

  const keep = () => {
    const meal = sheet?.meal;
    if (!meal) return;
    close();
    setSettled((cur) => [...cur, meal.id]);
    void send(keepAct(meal.id)).then(() => setSettled((cur) => cur.filter((x) => x !== meal.id)));
  };

  const reestimate = (id: number) => {
    setBusyIds((cur) => [...cur, id]);
    void send(reestimateAct(id)).then(() => setBusyIds((cur) => cur.filter((x) => x !== id)));
  };

  const { undo } = period;
  const leave = () => {
    if (undo()) return;
    if (router.canGoBack()) router.back();
    else router.replace("/");
  };
  const scroller = useRef<ComponentRef<typeof ScrollView>>(null);
  useEffect(() => scroller.current?.scrollTo({ y: 0, animated: false }), [span]);

  useFocusEffect(
    useCallback(() => {
      if (Platform.OS === "web") return;
      const sub = BackHandler.addEventListener("hardwareBackPress", () => {
        if (sheet) return close(), true;
        if (opened) return setOpened(null), true;
        if (body) return setBody(false), true;
        if (text) return setText(""), true;
        if (undo()) return true;
        if (router.canGoBack()) return false;
        router.replace("/");
        return true;
      });
      return () => sub.remove();
    }, [sheet, opened, body, text, undo]),
  );

  const keyboard = useReanimatedKeyboardAnimation();
  const pad = space(3.5);
  const inset = insets.bottom;
  const lift = useAnimatedStyle(() => ({ paddingBottom: -keyboard.height.value }));
  const bar = useAnimatedStyle(() => ({ paddingBottom: pad + inset * (1 - keyboard.progress.value) }));

  const at = held.view;
  const range = rangeOf(at.span, at.day, known.today);
  const shown = data?.days.find((d) => d.day === at.day) ?? null;
  const entries = (data?.detail?.day === at.day ? data.detail.meals : []).filter((x) => !removed.includes(x.id)).map((x) => (settled.includes(x.id) ? { ...x, twin: null } : x));
  const waiting = data && at.day === data.today ? pending : [];

  const links = (
    <Group>
      <SettingLine label={S.rooms.taste} onPress={() => router.push("/taste")} />
      {synced === null ? null : <SettingLine label={T.sync} value={synced ? T.syncOn : T.syncOff} onPress={() => router.push("/mealsync")} />}
    </Group>
  );

  const list = (
    <Card title={T.entriesTitle}>
      <View style={{ marginVertical: -space(2.5) }}>
        {waiting.map((p) => <PendingRow key={p.key} p={p} />)}
        {entries.map((meal, i) => (
          <MealRow key={meal.id} m={meal} last={i === entries.length - 1} onPress={() => openMeal(meal)} onReestimate={() => reestimate(meal.id)} busy={busyIds.includes(meal.id)} />
        ))}
        {!entries.length && !waiting.length ? <Text style={{ color: color.sub, fontFamily: font.regular, ...type.body, paddingVertical: space(2.5) }}>{T.emptyDay}</Text> : null}
      </View>
    </Card>
  );

  const goals = data?.goals ?? [];
  const main = goals.filter((g) => g.main);
  const rest = goals.filter((g) => !g.main);
  const goal = goals.find((g) => g.key === opened);
  const pace = data?.pace ? <FatLoss pace={data.pace} sets={sets} onBody={() => (setError(""), setBody(true))} /> : null;
  const saved = async (act: Record<string, unknown>) => {
    if (!(await send(act))) return;
    setOpened(null);
    setBody(false);
  };
  const openGoal = (key: GoalKey) => (setError(""), setOpened(key));

  let lead: ReactNode = null;
  let left: ReactNode = null;
  let right: ReactNode = null;
  if (data && at.span === "day") {
    const focus = data.detail?.day === at.day ? data.detail.focus : null;
    const logged = !!shown && shown.state !== "none";
    const other = logged && shown.entries > 0 && rest.length ? <DayGoals d={shown} goals={rest} title={S.goals.rest} onOpen={openGoal} /> : null;
    lead = focus ? <FocusLine focus={focus} goals={goals} when={at.day === data.today ? "now" : "day"} onOpen={openGoal} /> : shown ? <GapLine d={shown} /> : null;
    left = (
      <>
        {logged && main.length ? <DayGoals d={shown} goals={main} title={shown.state === "running" ? S.goals.today : S.goals.day} onOpen={openGoal} /> : null}
        {wide ? other : null}
        {wide && !logged ? list : null}
      </>
    );
    right = (
      <>
        {shown ? <DayEnergy d={shown} /> : null}
        {data.detail?.day === at.day ? <DayCreatine c={data.detail.creatine} /> : null}
        {wide && !logged ? null : list}
        {pace}
        {wide ? null : other}
        {links}
      </>
    );
  } else if (data && at.span !== "day") {
    const plot = { history: data, range, span: at.span, average: data.average };
    const table = data.average ? { ...plot, average: data.average, onOpen: openGoal, onPick: period.open } : null;
    lead = data.average?.focus ? <FocusLine focus={data.average.focus} goals={goals} when="average" onOpen={openGoal} /> : null;
    left = (
      <>
        {table && main.length ? <PeriodGoals {...table} goals={main} title={S.goals.week} /> : null}
        {wide && table && table.average.days && rest.length ? <PeriodGoals {...table} goals={rest} title={S.goals.rest} /> : null}
      </>
    );
    right = (
      <>
        <EnergyTrend {...plot} onPick={period.open} />
        {pace}
        {!wide && table && table.average.days && rest.length ? <PeriodGoals {...table} goals={rest} title={S.goals.rest} /> : null}
        {links}
      </>
    );
  }

  return (
    <Animated.View style={[{ flex: 1, backgroundColor: color.bg }, lift]} onLayout={(e) => setWidth(e.nativeEvent.layout.width)}>
      <StatusBar style={m.fill === color.attention ? "dark" : "light"} />
      <MoodBlock mood={{ ...m, headline: S.rooms.meals }} label={S.state[now]} height={118} inset={insets.top} onBack={leave} backLabel={S.back} />
      <ScrollView ref={scroller} style={{ flex: 1 }} contentContainerStyle={{ padding: space(3.5), paddingBottom: space(6), gap: space(3), width: "100%", maxWidth: MAX, alignSelf: "center" }} keyboardShouldPersistTaps="handled">
        <View style={{ width: "100%", maxWidth: 480, alignSelf: "center" }}>
          <SpanSwitch span={span} onChange={period.choose} />
          <Stepper title={period.title} span={span} onBack={period.back} onNext={period.next} />
        </View>
        {held.failed && s.link !== "starting" ? (
          <Pressable onPress={() => void load()} accessibilityRole="button" style={{ minHeight: 48, justifyContent: "center" }}>
            <Text style={{ color: color.attention, fontFamily: font.regular, ...type.body }}>{T.offline}</Text>
          </Pressable>
        ) : null}
        {error ? <Text style={{ color: color.attention, fontFamily: font.regular, ...type.body }}>{error}</Text> : null}
        {lead ? <View style={{ opacity: held.stale ? 0.5 : 1 }}>{lead}</View> : null}
        <View style={{ flexDirection: wide ? "row" : "column", gap: space(3), opacity: held.stale ? 0.5 : 1 }}>
          <View style={{ ...(wide ? { flex: 1 } : null), minWidth: 0, gap: space(3) }}>{left}</View>
          <View style={{ ...(wide ? { flex: 1 } : null), minWidth: 0, gap: space(3) }}>{right}</View>
        </View>
      </ScrollView>
      <Animated.View style={[{ flexDirection: "row", gap: space(2), paddingHorizontal: space(3.5), paddingTop: space(2), width: "100%", maxWidth: MAX, alignSelf: "center" }, bar]}>
        <Pressable
          onPress={() => void fromPhoto()}
          accessibilityRole="button"
          accessibilityLabel={T.library}
          style={({ pressed }) => ({ width: 48, alignItems: "center", justifyContent: "center", backgroundColor: color.raised, borderRadius: radius.field, opacity: pressed ? 0.7 : 1 })}
        >
          <Picture ink={color.text} />
        </Pressable>
        {scans ? (
          <Pressable
            onPress={() => router.push("/scan")}
            accessibilityRole="button"
            accessibilityLabel={S.products.scan}
            style={({ pressed }) => ({ width: 48, alignItems: "center", justifyContent: "center", backgroundColor: color.raised, borderRadius: radius.field, opacity: pressed ? 0.7 : 1 })}
          >
            <Barcode ink={color.text} />
          </Pressable>
        ) : null}
        <TextInput
          value={text}
          onChangeText={setText}
          onSubmitEditing={logText}
          submitBehavior="submit"
          returnKeyType="done"
          autoCapitalize="sentences"
          placeholder={T.placeholder}
          placeholderTextColor={color.dim}
          accessibilityLabel={T.placeholder}
          style={{ flex: 1, minWidth: 0, backgroundColor: color.raised, borderRadius: radius.field, paddingHorizontal: space(3), paddingVertical: space(2.5), color: color.text, fontFamily: font.regular, ...type.body }}
        />
        <Pressable
          onPress={logText}
          disabled={!text.trim()}
          accessibilityRole="button"
          style={({ pressed }) => ({ justifyContent: "center", backgroundColor: color.text, opacity: !text.trim() ? 0.4 : pressed ? 0.8 : 1, borderRadius: radius.field, paddingHorizontal: space(4) })}
        >
          <Text style={{ color: color.bg, fontFamily: font.heavy, ...type.body }}>{T.log}</Text>
        </Pressable>
      </Animated.View>
      {sheet ? <MealSheet sheet={sheet} set={setSheet} onSave={save} onKeep={keep} onRemove={remove} onCancel={close} inset={inset} /> : null}
      {goal && data ? (
        <GoalSheet
          key={goal.key}
          goal={goal}
          history={data}
          range={range}
          span={at.span}
          day={at.day}
          inset={inset}
          onPick={(x) => {
            setOpened(null);
            period.open(x);
          }}
          error={error}
          onSave={saved}
          onClose={() => setOpened(null)}
        />
      ) : null}
      {body && data?.pace ? <BodySheet pace={data.pace} inset={inset} error={error} onSave={saved} onClose={() => setBody(false)} /> : null}
    </Animated.View>
  );
}
