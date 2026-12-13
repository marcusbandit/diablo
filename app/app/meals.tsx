import { router, useFocusEffect } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useCallback, useEffect, useRef, useState } from "react";
import { BackHandler, Image, Platform, Pressable, ScrollView, Text, TextInput, View, useWindowDimensions } from "react-native";
import { useReanimatedKeyboardAnimation } from "react-native-keyboard-controller";
import Animated, { FadeIn, FadeOut, useAnimatedStyle } from "react-native-reanimated";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { health } from "../modules/diablo-health";
import { doing, needsYou } from "../src/engine/derive";
import { HubError } from "../src/engine/hub";
import { cause } from "../src/engine/hubload";
import { newClientId } from "../src/engine/store";
import {
  type Amounts,
  amount,
  byDay,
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
  type Meals,
  readDraft,
  readMeals,
  reestimateAct,
  removeAct,
  REST,
  split,
  totals,
  unitOf,
} from "../src/meals";
import { mood } from "../src/mood";
import { MoodBlock } from "../src/MoodBlock";
import { pickPhotos } from "../src/pick";
import { S } from "../src/strings";
import { color, font, macro, radius, space, tone, type } from "../src/tokens";
import { Cross, Picture, Plus } from "../src/ui/Icon";
import { Group, Line as SettingLine } from "../src/ui/SettingsRows";
import { useStored } from "../src/ui/Stored";
import { engine, useEngine } from "../src/useEngine";

const SECTION = "meals";
const WIDE = 600;
const ROW = 56;
const MAX = 980;
/** The hub gives the estimate a minute, so a log waits a little longer than that. */
const LOG_MS = 120_000;
const T = S.meals;

type Sheet = {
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

const label = (k: Key) => T.nutrients[k] ?? k;
const clock = (ts: number) => new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });

function dayName(offset: number, start: number) {
  if (offset === 0) return T.today;
  if (offset === 1) return T.yesterday;
  return new Date(start * 1000).toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "short" });
}

function macroLine(n: Amounts | null) {
  if (!n) return "";
  return MACROS.filter((k) => n[k] !== undefined)
    .map((k) => `${amount(n[k])} g ${label(k).toLowerCase()}`)
    .join(", ");
}

function Heading({ children, big = false }: { children: string; big?: boolean }) {
  return big ? (
    <Text style={{ color: color.text, fontFamily: font.display, ...type.title }}>{children}</Text>
  ) : (
    <Text style={{ color: color.dim, fontFamily: font.medium, ...type.small, letterSpacing: 0.2 }}>{children}</Text>
  );
}

function Chip({ label: text, onPress, ink = color.text }: { label: string; onPress: () => void; ink?: string }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      style={({ pressed }) => ({ alignSelf: "flex-start", backgroundColor: color.raised, opacity: pressed ? 0.7 : 1, borderRadius: radius.control, paddingHorizontal: space(3), paddingVertical: space(2) })}
    >
      <Text style={{ color: ink, fontFamily: font.medium, ...type.sub }}>{text}</Text>
    </Pressable>
  );
}

function Button({ text, onPress, kind = "plain", disabled = false }: { text: string; onPress: () => void; kind?: "primary" | "plain" | "danger"; disabled?: boolean }) {
  const bg = kind === "primary" ? color.text : color.raised;
  const ink = kind === "primary" ? color.bg : kind === "danger" ? tone.fail : color.text;
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="button"
      style={({ pressed }) => ({ flexGrow: 1, alignItems: "center", backgroundColor: bg, opacity: disabled ? 0.4 : pressed ? 0.8 : 1, borderRadius: radius.field, paddingVertical: space(3), paddingHorizontal: space(4) })}
    >
      <Text style={{ color: ink, fontFamily: font.heavy, ...type.body }}>{text}</Text>
    </Pressable>
  );
}

/** Where the day's energy came from: one bar split by protein, carbs and fat, their grams under it. */
function MacroBar({ n }: { n: Amounts }) {
  const parts = split(n);
  return (
    <View style={{ gap: space(3) }}>
      <View style={{ flexDirection: "row", height: 10, borderRadius: 5, overflow: "hidden", backgroundColor: color.raised, gap: parts ? 2 : 0 }}>
        {parts ? MACROS.map((k) => (parts[k] > 0 ? <View key={k} style={{ flex: parts[k], backgroundColor: macro[k] }} /> : null)) : null}
      </View>
      <View style={{ flexDirection: "row", gap: space(3) }}>
        {MACROS.map((k) => (
          <View key={k} style={{ flex: 1, minWidth: 0, gap: space(0.5) }}>
            <View style={{ flexDirection: "row", alignItems: "center", gap: space(1.5) }}>
              <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: macro[k] }} />
              <Text numberOfLines={1} style={{ color: color.sub, fontFamily: font.medium, ...type.sub }}>{label(k)}</Text>
            </View>
            <Text style={{ color: color.text, fontFamily: font.display, ...type.title }}>
              {n[k] !== undefined ? amount(n[k]) : "0"}
              <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub }}> g</Text>
            </Text>
          </View>
        ))}
      </View>
    </View>
  );
}

/** The rest of the day's nutrients in a grid of small tiles. */
function Rest({ n, columns }: { n: Amounts; columns: number }) {
  const shown = REST.filter((k) => n[k] !== undefined);
  if (!shown.length) return null;
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(2) }}>
      {shown.map((k) => (
        <View key={k} style={{ flexBasis: `${100 / columns - 3}%`, flexGrow: 1, minWidth: 0, backgroundColor: color.raised, borderRadius: radius.field, paddingHorizontal: space(3), paddingVertical: space(2.5) }}>
          <Text numberOfLines={1} style={{ color: color.dim, fontFamily: font.medium, ...type.small }}>{label(k)}</Text>
          <Text style={{ color: color.text, fontFamily: font.medium, ...type.row }}>
            {amount(n[k])}
            <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub }}>{` ${unitOf(k)}`}</Text>
          </Text>
        </View>
      ))}
    </View>
  );
}

function MealRow({ m, onPress, onReestimate, busy }: { m: Meal; onPress: () => void; onReestimate: () => void; busy: boolean }) {
  const line = macroLine(m.nutrients);
  return (
    <View style={{ borderBottomWidth: 1, borderBottomColor: color.line, paddingVertical: space(2.5), gap: space(2) }}>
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
          {m.kcal !== null ? m.kcal : ""}
          {m.kcal !== null ? <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub }}> kcal</Text> : null}
        </Text>
      </Pressable>
      {(!m.nutrients && !m.app) || m.partial ? (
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
          accessibilityLabel={`${line.name} ${T.grams}`}
          style={[field, { width: 64, textAlign: "right", paddingRight: space(1) }]}
        />
        <Text style={{ color: color.dim, fontFamily: font.regular, ...type.body }}>{T.grams}</Text>
      </View>
      <Text style={{ width: 52, textAlign: "right", color: f.kcal === null ? color.dim : color.sub, fontFamily: font.medium, ...type.sub }}>{f.kcal === null ? "" : `${f.kcal}`}</Text>
      <Pressable onPress={onRemove} accessibilityRole="button" accessibilityLabel={`${T.remove} ${line.name}`} hitSlop={space(2)} style={({ pressed }) => ({ width: 32, height: 40, alignItems: "center", justifyContent: "center", opacity: pressed ? 0.5 : 1 })}>
        <Cross ink={color.dim} size={12} />
      </Pressable>
    </View>
  );
}

function SheetView({ sheet, set, onSave, onKeep, onRemove, onCancel, inset }: { sheet: Sheet; set: (s: Sheet) => void; onSave: () => void; onKeep: () => void; onRemove: () => void; onCancel: () => void; inset: number }) {
  const foods = sheet.lines.map(lineFood);
  const sum = totals(foods);
  const setLine = (key: string, l: Line) => set({ ...sheet, lines: sheet.lines.map((x) => (x.key === key ? l : x)) });
  return (
    <Animated.View entering={FadeIn.duration(160)} exiting={FadeOut.duration(120)} style={{ position: "absolute", left: 0, right: 0, top: 0, bottom: 0, backgroundColor: color.scrim }}>
      <Pressable style={{ flex: 1 }} onPress={onCancel} accessibilityRole="button" accessibilityLabel={T.cancel} />
      <View style={{ maxHeight: "92%", backgroundColor: color.surface, borderTopLeftRadius: 24, borderTopRightRadius: 24, width: "100%", maxWidth: 720, alignSelf: "center" }}>
        <ScrollView contentContainerStyle={{ padding: space(4), paddingBottom: space(4) + inset, gap: space(4) }} keyboardShouldPersistTaps="handled">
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
        </ScrollView>
      </View>
    </Animated.View>
  );
}

export default function MealsRoom() {
  const insets = useSafeAreaInsets();
  const { width: windowWidth } = useWindowDimensions();
  const [width, setWidth] = useState(windowWidth);
  const wide = width >= WIDE;
  const s = useEngine((x) => x);
  const now = doing(s, false);
  const m = mood(now, needsYou(s), s.link, cause(s.hubWatch, Date.now()));
  const tick = s.panelTick[SECTION] ?? 0;

  const [data, setData] = useState<Meals | null>(null);
  const [failed, setFailed] = useState(false);
  const [error, setError] = useState("");
  const [text, setText] = useState("");
  const [pending, setPending] = useState<Pending[]>([]);
  const [busyIds, setBusyIds] = useState<number[]>([]);
  const [sheet, setSheet] = useState<Sheet | null>(null);
  const running = useRef(0);
  const taps = useRef(0);
  const looking = useRef(0);
  const retry = useRef<{ text: string; key: string } | null>(null);

  const [synced, setSynced] = useState<boolean | null>(null);
  useFocusEffect(
    useCallback(() => {
      if (health.available) void health.status().then((x) => setSynced(x.mealsWrite && x.mealsRead), () => undefined);
    }, []),
  );

  const load = useCallback(() => {
    const at = taps.current;
    void engine.panel(SECTION).then((got) => {
      if (running.current > 0 || at !== taps.current) return;
      const read = readMeals(got);
      if (read) setData(read);
      setFailed(!read);
    });
  }, []);
  useEffect(load, [load, tick, s.link]);

  const send = async (act: Record<string, unknown>): Promise<boolean> => {
    running.current += 1;
    taps.current += 1;
    setError("");
    const out = await engine.act(act, SECTION, LOG_MS);
    running.current -= 1;
    if ("error" in out) {
      setError(out.error);
      if (running.current === 0) load();
      return false;
    }
    const read = readMeals(out.panel);
    if (read) setData(read);
    else if (running.current === 0) load();
    return true;
  };

  const logText = () => {
    const said = text.trim();
    if (!said) return;
    setText("");
    const key = retry.current?.text === said ? retry.current.key : newClientId("meal");
    retry.current = null;
    const p = { key, what: said.charAt(0).toUpperCase() + said.slice(1) };
    setPending((cur) => [p, ...cur]);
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
    const update = (patch: Partial<Sheet>) => setSheet((cur) => (cur && cur.mode === "photo" && looking.current === ticket ? { ...cur, ...patch } : cur));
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
    void send(logItemsAct(kept.lines, kept.what, kept.photo, kept.clientId)).then((ok) => {
      setPending((cur) => cur.filter((x) => x.key !== p.key));
      if (!ok) setSheet((cur) => cur ?? kept);
    });
  };

  const remove = () => {
    const meal = sheet?.meal;
    if (!meal) return;
    close();
    setData((cur) => (cur ? { ...cur, meals: cur.meals.filter((x) => x.id !== meal.id) } : cur));
    void send(removeAct(meal.id));
  };

  const keep = () => {
    const meal = sheet?.meal;
    if (!meal) return;
    close();
    setData((cur) => (cur ? { ...cur, meals: cur.meals.map((x) => (x.id === meal.id ? { ...x, twin: null } : x)) } : cur));
    void send(keepAct(meal.id));
  };

  const reestimate = (id: number) => {
    setBusyIds((cur) => [...cur, id]);
    void send(reestimateAct(id)).then(() => setBusyIds((cur) => cur.filter((x) => x !== id)));
  };

  useFocusEffect(
    useCallback(() => {
      if (Platform.OS === "web") return;
      const sub = BackHandler.addEventListener("hardwareBackPress", () => {
        if (sheet) return close(), true;
        if (text) return setText(""), true;
        if (router.canGoBack()) return false;
        router.replace("/");
        return true;
      });
      return () => sub.remove();
    }, [sheet, text]),
  );

  const keyboard = useReanimatedKeyboardAnimation();
  const pad = space(3.5);
  const inset = insets.bottom;
  const lift = useAnimatedStyle(() => ({ paddingBottom: -keyboard.height.value }));
  const bar = useAnimatedStyle(() => ({ paddingBottom: pad + inset * (1 - keyboard.progress.value) }));

  const today = data?.today;
  const days = data ? byDay(data.meals, data.dayStart) : [];
  if (pending.length && !days.some((d) => d.offset === 0)) days.unshift({ offset: 0, start: data?.dayStart ?? 0, meals: [] });

  const summary = (
    <View style={{ gap: space(6) }}>
      <View>
        <Text style={{ color: color.text, fontFamily: font.display, ...type.big, letterSpacing: -1 }}>{today?.kcal ?? 0}</Text>
        <Text style={{ color: color.sub, fontFamily: font.medium, ...type.body }}>{T.kcalToday}</Text>
      </View>
      {failed ? (
        <Pressable onPress={load} accessibilityRole="button">
          <Text style={{ color: color.attention, fontFamily: font.regular, ...type.body }}>{T.offline}</Text>
        </Pressable>
      ) : null}
      {error ? <Text style={{ color: color.attention, fontFamily: font.regular, ...type.body }}>{error}</Text> : null}
      {today ? <MacroBar n={today.nutrients} /> : null}
      {today ? <Rest n={today.nutrients} columns={2} /> : null}
      <Group>
        <SettingLine label={S.rooms.taste} onPress={() => router.push("/taste")} />
        {synced === null ? null : <SettingLine label={T.sync} value={synced ? T.syncOn : T.syncOff} onPress={() => router.push("/mealsync")} />}
      </Group>
    </View>
  );

  const list = data ? (
    <View style={{ gap: space(6) }}>
      {!days.length ? <Text style={{ color: color.sub, fontFamily: font.regular, ...type.body }}>{T.empty}</Text> : null}
      {days.map((d) => (
        <View key={d.offset} style={{ gap: space(1) }}>
          <Heading big>{dayName(d.offset, d.start)}</Heading>
          {d.offset === 0 ? pending.map((p) => <PendingRow key={p.key} p={p} />) : null}
          {d.meals.map((meal) => (
            <MealRow key={meal.id} m={meal} onPress={() => openMeal(meal)} onReestimate={() => reestimate(meal.id)} busy={busyIds.includes(meal.id)} />
          ))}
        </View>
      ))}
    </View>
  ) : null;

  return (
    <Animated.View style={[{ flex: 1, backgroundColor: color.bg }, lift]} onLayout={(e) => setWidth(e.nativeEvent.layout.width)}>
      <StatusBar style={m.fill === color.attention ? "dark" : "light"} />
      <MoodBlock mood={{ ...m, headline: S.rooms.meals }} label={S.state[now]} height={118} inset={insets.top} onBack={() => (router.canGoBack() ? router.back() : router.replace("/"))} backLabel={S.back} />
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: space(3.5), paddingBottom: space(6), width: "100%", maxWidth: MAX, alignSelf: "center" }} keyboardShouldPersistTaps="handled">
        {wide ? (
          <View style={{ flexDirection: "row", gap: space(8) }}>
            <View style={{ flex: 1, minWidth: 0 }}>{summary}</View>
            <View style={{ flex: 1.2, minWidth: 0, paddingTop: space(2) }}>{list}</View>
          </View>
        ) : (
          <View style={{ gap: space(8) }}>
            {summary}
            {list}
          </View>
        )}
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
      {sheet ? <SheetView sheet={sheet} set={setSheet} onSave={save} onKeep={keep} onRemove={remove} onCancel={close} inset={inset} /> : null}
    </Animated.View>
  );
}
