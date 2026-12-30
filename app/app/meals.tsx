import { router, useFocusEffect, useIsFocused } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { type ComponentRef, type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { BackHandler, Image, Keyboard, Platform, Pressable, ScrollView, Text, TextInput, View, useWindowDimensions } from "react-native";
import Animated from "react-native-reanimated";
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
  PHOTO_RULES,
  readDraft,
  reestimateAct,
  removeAct,
  totals,
} from "../src/meals";
import type { GoalKey } from "../src/goals";
import { readMealHistory } from "../src/mealdays";
import { MoodBlock } from "../src/MoodBlock";
import { addDays, rangeOf } from "../src/periods";
import type { Picked } from "../src/drafts";
import { pickPhotos, shrinkPhoto, takePhoto } from "../src/pick";
import { forget, gather, roomFor, sendAll, type Shot, withIds, without } from "../src/plate";
import { useSplit } from "../src/layout";
import { S } from "../src/strings";
import { color, font, radius, space, type } from "../src/tokens";
import { Card, SpanSwitch, Stepper } from "../src/ui/Charts";
import { Barcode, Camera, Cross, Picture, Plus } from "../src/ui/Icon";
import { MenuLayer, useDock } from "../src/ui/Dock";
import { DayGoals, FocusLine, GapLine, PeriodGoals } from "../src/ui/Goals";
import { BodySheet, GoalSheet } from "../src/ui/GoalSheet";
import { count, DayCreatine, DayEnergy, EnergyTrend, FatLoss } from "../src/ui/MealCharts";
import { Group, Line as SettingLine } from "../src/ui/SettingsRows";
import { Button, Sheet } from "../src/ui/Sheet";
import { Composer } from "../src/ui/Composer";
import { RoomTalk } from "../src/ui/RoomTalk";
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
/** The long edge of a photo as it goes up; the hub looks at them no bigger than this. */
const SHOT_EDGE = 1568;
const THUMB = 84;
const T = S.meals;

/**
 * The sheet: `gather` while he takes and picks the photos of one meal, `photo` once the hub has said what is
 * on them, `edit` for a logged meal. `shots` are the photos on the phone, `photos` the hub's copies.
 */
type Editing = {
  mode: "gather" | "photo" | "edit";
  meal: Meal | null;
  shots: Shot[];
  photos: string[];
  note: string;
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

function Photo({ uri, stored, size }: { uri: string | null; stored: string | null; size: number | null }) {
  const kept = useStored(uri ? null : stored);
  const source = uri ? { uri } : kept.source;
  if (!source) return null;
  const box = size === null ? { width: "100%" as const, height: 190 } : { width: size, height: size };
  return <Image source={source} onLoad={kept.onLoad} resizeMode="cover" accessibilityIgnoresInvertColors style={{ ...box, borderRadius: radius.card, backgroundColor: color.raised }} />;
}

/** The photos of the meal: one wide, several in a row he can scroll. */
function Photos({ shots, stored }: { shots: Shot[]; stored: string[] }) {
  const all = shots.length ? shots.map((x) => ({ key: x.key, uri: x.uri, id: x.id })) : stored.map((id) => ({ key: id, uri: null, id }));
  if (!all.length) return null;
  if (all.length === 1) return <Photo uri={all[0].uri} stored={all[0].id} size={null} />;
  return (
    <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space(2) }}>
      {all.map((x) => (
        <Photo key={x.key} uri={x.uri} stored={x.id} size={120} />
      ))}
    </ScrollView>
  );
}

function Tray({ sheet, set, most, shrinking, onTake, onChoose, onLook, onCancel, inset }: { sheet: Editing; set: (s: Editing) => void; most: number; shrinking: boolean; onTake: () => void; onChoose: () => void; onLook: () => void; onCancel: () => void; inset: number }) {
  const room = roomFor(sheet.shots, most) > 0;
  return (
    <Sheet onClose={onCancel} inset={inset}>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(2) }}>
        {sheet.shots.map((x, i) => (
          <View key={x.key} style={{ width: THUMB, height: THUMB }}>
            <Image source={{ uri: x.uri ?? undefined }} resizeMode="cover" accessibilityIgnoresInvertColors style={{ width: THUMB, height: THUMB, borderRadius: radius.field, backgroundColor: color.raised }} />
            {sheet.looking ? null : (
              <Pressable
                onPress={() => set({ ...sheet, shots: without(sheet.shots, x.key), error: "" })}
                accessibilityRole="button"
                accessibilityLabel={T.removePhoto(i + 1)}
                hitSlop={space(1.5)}
                style={({ pressed }) => ({ position: "absolute", top: space(1), right: space(1), width: 26, height: 26, borderRadius: 13, alignItems: "center", justifyContent: "center", backgroundColor: color.bg, opacity: pressed ? 0.6 : 0.9 })}
              >
                <Cross ink={color.text} size={10} />
              </Pressable>
            )}
          </View>
        ))}
      </View>
      {sheet.looking ? (
        <Text style={{ color: color.sub, fontFamily: font.medium, ...type.body }}>{T.looking}</Text>
      ) : (
        <>
          {room ? (
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(2) }}>
              <Button text={T.takePhoto} onPress={onTake} />
              <Button text={T.choosePhotos} onPress={onChoose} />
            </View>
          ) : null}
          <TextInput
            value={sheet.note}
            onChangeText={(note) => set({ ...sheet, note })}
            placeholder={T.note}
            placeholderTextColor={color.dim}
            accessibilityLabel={T.note}
            autoCapitalize="sentences"
            multiline
            style={{ backgroundColor: color.raised, borderRadius: radius.field, paddingHorizontal: space(3), paddingVertical: space(2.5), color: color.text, fontFamily: font.regular, ...type.body }}
          />
        </>
      )}
      {sheet.error ? <Text style={{ color: color.attention, fontFamily: font.regular, ...type.body }}>{sheet.error}</Text> : null}
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(2) }}>
        <Button text={T.cancel} onPress={onCancel} />
        <Button text={T.look} kind="primary" onPress={onLook} disabled={sheet.looking || shrinking || !sheet.shots.length} />
      </View>
    </Sheet>
  );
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
          <Photos shots={sheet.mode === "photo" ? sheet.shots : []} stored={sheet.photos} />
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
  const typing = useRef("");
  typing.current = text;
  const split = useSplit();
  const focused = useIsFocused();
  /** The chat a line without food opened here. Unfolded, Talk stands beside the page and has it. */
  const [talk, setTalk] = useState<"none" | "open" | "shut">("none");
  const talking = !split && talk === "open";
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
    else if (out.chat) {
      const { chat } = out;
      void engine.send(chat.text, chat.section, undefined, undefined, chat.where, undefined, chat.agent);
      // A next meal he has begun to type keeps the field and the keyboard.
      if (typing.current.trim()) setTalk("shut");
      else {
        Keyboard.dismiss();
        setTalk("open");
      }
      return true;
    }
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

  const rules = data?.photos ?? PHOTO_RULES;
  const shotKey = useRef(0);
  const gathering = (cur: Editing | null): Editing =>
    cur && cur.mode === "gather" ? cur : { mode: "gather", meal: null, shots: [], photos: [], note: "", looking: false, error: "", what: "", lines: [], clientId: newClientId("meal") };
  const tooMany = T.tooMany(rules.most);

  /** A word for him about the photos: in the tray when it is open, else over the log. */
  const tellPhotos = (said: string) => {
    if (sheet?.mode === "gather") setSheet((cur) => (cur && cur.mode === "gather" ? { ...cur, error: said } : cur));
    else setError(said);
  };

  /** Photos still being made smaller; nothing is sent until they are in, so none is left behind. */
  const [shrinking, setShrinking] = useState(0);
  const addShots = async (picked: Picked[]) => {
    if (!picked.length) return;
    setShrinking((n) => n + 1);
    const small = await Promise.all(picked.map((x) => shrinkPhoto(x, SHOT_EDGE))).finally(() => setShrinking((n) => n - 1));
    setError("");
    setSheet((cur) => {
      const base = gathering(cur);
      const out = gather(base.shots, small, rules.most, () => `s${++shotKey.current}`);
      return { ...base, shots: out.shots, error: out.refused === "many" ? tooMany : out.refused === "big" ? T.tooBig : "" };
    });
  };

  const have = sheet?.mode === "gather" ? sheet.shots.length : 0;

  const takeShot = async () => {
    if (have >= rules.most) return tellPhotos(tooMany);
    const out = await takePhoto();
    if (out === "refused") tellPhotos(S.attach.cameraRefused);
    else if (out === "failed") tellPhotos(S.attach.cameraFailed);
    else if (out) await addShots([out]);
  };

  const chooseShots = async () => {
    const room = rules.most - have;
    if (room <= 0) return tellPhotos(tooMany);
    await addShots(await pickPhotos(room).catch(() => []));
  };

  const lookAtShots = async () => {
    const at = sheet;
    if (!at || at.mode !== "gather" || !at.shots.length || at.looking || shrinking) return;
    const ticket = ++looking.current;
    const change = (next: (cur: Editing) => Partial<Editing>) => setSheet((cur) => (cur && cur.mode === "gather" && looking.current === ticket ? { ...cur, ...next(cur) } : cur));
    const update = (patch: Partial<Editing>) => change(() => patch);
    update({ looking: true, error: "" });
    const sent = await sendAll(at.shots, async (x) => (await engine.upload(x.name, x.type, await x.read())).id, (ids) => change((cur) => ({ shots: withIds(cur.shots, ids) })));
    if ("failed" in sent) return update({ looking: false, error: sent.failed instanceof HubError && sent.failed.status === 0 ? T.offline : T.uploadFailed });
    const { ids } = sent;
    try {
      const draft: Draft | null = readDraft(await engine.mealPhoto(ids, at.note));
      if (!draft) throw new HubError(422, "no food");
      update({ mode: "photo", looking: false, photos: draft.photos, what: draft.what, lines: draft.items.map(lineOf) });
    } catch (e) {
      const status = e instanceof HubError ? e.status : -1;
      const why = e instanceof Error ? e.message : "";
      if (status === 422 && /food/i.test(why)) return update({ mode: "photo", looking: false, photos: ids, error: T.noFood, lines: [lineOf(null)] });
      if (status === 403) void load();
      if (status === 422) change((cur) => ({ shots: forget(cur.shots) }));
      update({ looking: false, error: status === 403 ? T.photosOff : status === 413 ? (/at most/i.test(why) ? tooMany : T.tooBig) : status === 0 ? T.offline : T.photoFailed });
    }
  };

  const openMeal = (meal: Meal) =>
    setSheet({
      mode: "edit",
      meal,
      shots: [],
      photos: meal.photos,
      note: "",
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
    void send(logItemsAct(kept.lines, kept.what, kept.photos, kept.clientId)).then((ok) => {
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
        if (talking) return setTalk("shut"), true;
        if (opened) return setOpened(null), true;
        if (body) return setBody(false), true;
        if (text) return setText(""), true;
        if (undo()) return true;
        if (router.canGoBack()) return false;
        router.replace("/");
        return true;
      });
      return () => sub.remove();
    }, [sheet, talking, opened, body, text, undo]),
  );

  const dock = useDock(space(3.5));
  const inset = insets.bottom;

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
    <Animated.View style={[{ flex: 1, backgroundColor: color.bg }, dock.lift]} onLayout={(e) => setWidth(e.nativeEvent.layout.width)}>
      <MenuLayer dock={dock} side={space(3.5)} column={MAX}>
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
      <Animated.View style={[{ gap: space(2), paddingHorizontal: space(3.5), paddingTop: space(2), width: "100%", maxWidth: MAX, alignSelf: "center" }, dock.bar]}>
        {split || talk === "none" ? null : <RoomTalk section={SECTION} open={talking} seeing={focused} onOpen={() => setTalk("open")} onClose={() => setTalk("shut")} />}
        {talking ? (
          <Composer section={SECTION} placeholder={S.talkAbout(S.rooms.meals)} />
        ) : (
          <View style={{ flexDirection: "row", gap: space(2) }}>
            {rules.on ? (
              <>
                <Pressable
                  onPress={() => void takeShot()}
                  accessibilityRole="button"
                  accessibilityLabel={T.takePhoto}
                  style={({ pressed }) => ({ width: 48, alignItems: "center", justifyContent: "center", backgroundColor: color.raised, borderRadius: radius.field, opacity: pressed ? 0.7 : 1 })}
                >
                  <Camera ink={color.text} />
                </Pressable>
                <Pressable
                  onPress={() => void chooseShots()}
                  accessibilityRole="button"
                  accessibilityLabel={T.choosePhotos}
                  style={({ pressed }) => ({ width: 48, alignItems: "center", justifyContent: "center", backgroundColor: color.raised, borderRadius: radius.field, opacity: pressed ? 0.7 : 1 })}
                >
                  <Picture ink={color.text} />
                </Pressable>
              </>
            ) : null}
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
          </View>
        )}
      </Animated.View>
      </MenuLayer>
      {sheet?.mode === "gather" ? (
        <Tray sheet={sheet} set={setSheet} most={rules.most} shrinking={shrinking > 0} onTake={() => void takeShot()} onChoose={() => void chooseShots()} onLook={() => void lookAtShots()} onCancel={close} inset={inset} />
      ) : sheet ? (
        <MealSheet sheet={sheet} set={setSheet} onSave={save} onKeep={keep} onRemove={remove} onCancel={close} inset={inset} />
      ) : null}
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
