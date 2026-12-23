import { router, useFocusEffect } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { ActivityIndicator, BackHandler, Image, Linking, Platform, Pressable, ScrollView, Text, TextInput, View } from "react-native";
import { useReanimatedKeyboardAnimation } from "react-native-keyboard-controller";
import Animated, { useAnimatedStyle } from "react-native-reanimated";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import type { Picked } from "../src/drafts";
import { HubError } from "../src/engine/hub";
import { newClientId } from "../src/engine/store";
import { amount, type Key, MACROS } from "../src/meals";
import { MoodBlock } from "../src/MoodBlock";
import { pickPhotos, takePhoto } from "../src/pick";
import {
  BASES, blankForm, bodyOf, canKeep, eaten, FIELDS, type Form, formOf, gate, labelFrom, pick, type Product, readLabel, readProduct, readScan, rename, setBasis, setValue, type Size,
  startAmount, type Trouble, typedNumber, type Unit,
} from "../src/products";
import { S } from "../src/strings";
import { color, font, radius, space, type } from "../src/tokens";
import { LIVE, Scanner } from "../src/ui/Scanner";
import { Button, NumberField } from "../src/ui/Sheet";
import { useStored } from "../src/ui/Stored";
import { useViewer } from "../src/ui/Viewer";
import { engine } from "../src/useEngine";
import { useMood } from "../src/useMood";

const T = S.products;
const MAX = 560;

type Step =
  | { at: "scan" }
  /** `key` goes with one amount, so sending it again after a lost answer logs it once. */
  | { at: "product"; product: Product; loggedAt: number | null; amount: string; unit: Unit; key: string }
  | { at: "trouble"; why: Trouble; code: string | null; text: string; kind: string }
  | { at: "label"; form: Form; uri: string | null };
type Busy = "code" | "photo" | "label" | "save" | "log";

const words = { color: color.text, fontFamily: font.regular, ...type.body } as const;
const field = { backgroundColor: color.raised, borderRadius: radius.field, paddingHorizontal: space(3), paddingVertical: space(2.5), ...words } as const;
const tabular = { fontVariant: ["tabular-nums"] as "tabular-nums"[] };
const clock = (ts: number) => new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
const nameOf = (key: string) => (key === "kcal" ? T.energy : key === "name" ? T.name : (S.meals.nutrients[key] ?? key));
const unitOf = (key: string) => (key === "kcal" ? "kcal" : key.endsWith("_mg") ? "mg" : "g");
const sizeText = (s: Size) => `${amount(s.amount)} ${s.unit}`;

function productStep(product: Product, loggedAt: number | null): Step {
  const unit = product.units[0] ?? (product.basis === "serving" ? "serving" : product.basis);
  return { at: "product", product, loggedAt, amount: startAmount(product, unit), unit, key: newClientId("product") };
}

function Heading({ children }: { children: string }) {
  return <Text style={{ color: color.dim, fontFamily: font.medium, ...type.small, letterSpacing: 0.2 }}>{children}</Text>;
}

function Part({ title, children }: { title: string; children: ReactNode }) {
  return (
    <View style={{ gap: space(2) }}>
      <Heading>{title}</Heading>
      {children}
    </View>
  );
}

function Chips<K extends string | number>({ of, on, onPick }: { of: { key: K; label: string }[]; on: K | null; onPick: (key: K) => void }) {
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(2) }}>
      {of.map(({ key, label }) => (
        <Pressable
          key={key}
          onPress={() => onPick(key)}
          accessibilityRole="button"
          accessibilityState={{ selected: key === on }}
          style={({ pressed }) => ({ minHeight: 44, maxWidth: "100%", justifyContent: "center", borderRadius: radius.field, paddingHorizontal: space(3.5), backgroundColor: key === on ? color.text : pressed ? color.press : color.raised })}
        >
          <Text style={{ color: key === on ? color.bg : color.text, fontFamily: font.medium, ...type.body }}>{label}</Text>
        </Pressable>
      ))}
    </View>
  );
}

const Row = ({ children }: { children: ReactNode }) => <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(2) }}>{children}</View>;

const Warn = ({ children }: { children: string }) => <Text accessibilityLiveRegion="polite" style={{ ...words, color: color.attention }}>{children}</Text>;

function LabelPhoto({ uri, stored }: { uri: string | null; stored: string | null }) {
  const kept = useStored(uri ? null : stored);
  const show = useViewer();
  const source = uri ? { uri } : kept.source;
  if (!source) return null;
  return (
    <Pressable onPress={() => show({ source, label: T.photo })} accessibilityRole="imagebutton" accessibilityLabel={T.photo}>
      <Image source={source} onLoad={kept.onLoad} resizeMode="contain" accessibilityIgnoresInvertColors style={{ width: "100%", height: 220, borderRadius: radius.card, backgroundColor: color.raised }} />
    </Pressable>
  );
}

function ProductView({ step, set, busy, onLog, onEdit, photos }: { step: Extract<Step, { at: "product" }>; set: (s: Step) => void; busy: boolean; onLog: () => void; onEdit: () => void; photos: ReactNode }) {
  const p = step.product;
  const sum = eaten(p, step.amount, step.unit);
  const change = (patch: { amount: string; unit: Unit }) => set({ ...step, ...patch, key: newClientId("product") });
  const shown = [...FIELDS, ...(Object.keys(p.values) as Key[]).filter((k) => !(FIELDS as readonly string[]).includes(k))];
  const label = (u: Unit) => {
    const size = u === "serving" ? p.serving : u === "pack" ? p.pack : null;
    return size ? `${T.units[u]} (${sizeText(size)})` : T.units[u];
  };
  const macros = sum ? MACROS.filter((k) => sum.n[k] !== undefined).map((k) => `${amount(sum.n[k])} g ${nameOf(k).toLowerCase()}`) : [];
  return (
    <>
      <View style={{ gap: space(0.5) }}>
        <Text accessibilityRole="header" style={{ color: color.text, fontFamily: font.display, ...type.title }}>{p.name || T.unnamed}</Text>
        {p.brand ? <Text style={{ ...words, color: color.sub }}>{p.brand}</Text> : null}
      </View>
      {step.loggedAt !== null ? <Warn>{T.loggedAt(clock(step.loggedAt))}</Warn> : null}
      <Part title={T.howMuch}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: space(3) }}>
          <TextInput
            value={step.amount}
            onChangeText={(s) => change({ amount: s.replace(/[^0-9.,]/g, ""), unit: step.unit })}
            keyboardType="decimal-pad"
            returnKeyType="done"
            selectTextOnFocus
            maxLength={7}
            accessibilityLabel={T.howMuch}
            style={{ ...field, width: 112, fontFamily: font.display, ...type.title, ...tabular }}
          />
          <View style={{ flex: 1, minWidth: 0 }}>
            <Text style={{ color: color.text, fontFamily: font.display, ...type.title, ...tabular, textAlign: "right" }}>{sum?.kcal != null ? `${sum.kcal} kcal` : ""}</Text>
            {macros.length ? <Text style={{ color: color.sub, fontFamily: font.regular, ...type.sub, ...tabular, textAlign: "right" }}>{macros.join(", ")}</Text> : null}
          </View>
        </View>
        <Chips of={p.units.map((key) => ({ key, label: label(key) }))} on={step.unit} onPick={(unit) => unit !== step.unit && change({ unit, amount: startAmount(p, unit) })} />
      </Part>
      <Row>
        <Button text={step.loggedAt !== null ? T.again : T.log} kind="primary" onPress={onLog} disabled={busy || !sum || !p.name} />
      </Row>
      {p.missing.length ? (
        <>
          <Warn>{T.missing(p.missing.map((k) => nameOf(k).toLowerCase()).join(", "))}</Warn>
          {photos}
        </>
      ) : null}
      <Part title={T.per[p.basis]}>
        <View style={{ backgroundColor: color.raised, borderRadius: radius.card, paddingHorizontal: space(4), paddingVertical: space(2) }}>
          {shown.map((k) => (
            <View key={k} style={{ flexDirection: "row", gap: space(3), paddingVertical: space(1.5) }}>
              <Text style={{ flex: 1, minWidth: 0, ...words }}>{nameOf(k)}</Text>
              <Text style={{ ...words, ...tabular, color: p.values[k] === undefined ? color.dim : color.text }}>{p.values[k] === undefined ? T.unknown : `${Math.round(p.values[k]! * 10) / 10} ${unitOf(k)}`}</Text>
            </View>
          ))}
        </View>
      </Part>
      <Row>
        <Button text={T.edit} onPress={onEdit} disabled={busy} />
      </Row>
      {p.sourceTitle && p.link ? (
        <Pressable onPress={() => void Linking.openURL(p.link!).catch(() => undefined)} accessibilityRole="link" hitSlop={space(2)} style={({ pressed }) => ({ alignSelf: "flex-start", opacity: pressed ? 0.6 : 1 })}>
          <Text style={{ color: color.sub, fontFamily: font.regular, textDecorationLine: "underline", ...type.sub }}>{p.sourceTitle}</Text>
        </Pressable>
      ) : null}
    </>
  );
}

function SizeField({ name, value, unit, onValue, onUnit }: { name: string; value: string; unit: Size["unit"]; onValue: (s: string) => void; onUnit: (u: Size["unit"]) => void }) {
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: space(2) }}>
      <View style={{ flex: 1, minWidth: 0 }}>
        <NumberField name={name} unit={unit} value={value} onChange={onValue} />
      </View>
      <Chips of={[{ key: unit === "g" ? ("ml" as const) : ("g" as const), label: unit === "g" ? "ml" : "g" }]} on={null} onPick={onUnit} />
    </View>
  );
}

function LabelView({ step, set, busy, onSave }: { step: Extract<Step, { at: "label" }>; set: (s: Step) => void; busy: boolean; onSave: () => void }) {
  const f = step.form;
  const change = (form: Form) => set({ ...step, form });
  return (
    <>
      <LabelPhoto uri={step.uri} stored={f.photo} />
      {f.ask ? <Text style={{ color: color.text, fontFamily: font.display, ...type.title }}>{T.whose}</Text> : null}
      {f.ask?.length ? (
        <Chips of={f.ask.map((c) => ({ key: c.id, label: c.brand ? `${c.name}, ${c.brand}` : c.name }))} on={f.id} onPick={(id) => change(pick(f, f.ask!.find((c) => c.id === id)!))} />
      ) : null}
      <Part title={T.name}>
        <TextInput value={f.name} onChangeText={(name) => change(rename(f, name))} accessibilityLabel={T.name} autoCapitalize="sentences" maxLength={80} style={field} />
      </Part>
      <Part title={T.brand}>
        <TextInput value={f.brand} onChangeText={(brand) => change({ ...f, brand })} accessibilityLabel={T.brand} autoCapitalize="words" maxLength={60} style={field} />
      </Part>
      <View style={{ gap: space(2) }}>
        <Chips of={BASES.map((key) => ({ key, label: T.per[key] }))} on={f.doubts.includes("basis") ? null : f.basis} onPick={(basis) => change(setBasis(f, basis))} />
        {FIELDS.map((k) => (
          <NumberField key={k} name={nameOf(k)} unit={unitOf(k)} value={f.values[k]} warn={f.doubts.includes(k)} onChange={(s) => change(setValue(f, k, s))} />
        ))}
      </View>
      <View style={{ gap: space(2) }}>
        <SizeField name={T.servingSize} value={f.serving} unit={f.servingUnit} onValue={(serving) => change({ ...f, serving })} onUnit={(servingUnit) => change({ ...f, servingUnit })} />
        <SizeField name={T.packSize} value={f.pack} unit={f.packUnit} onValue={(pack) => change({ ...f, pack })} onUnit={(packUnit) => change({ ...f, packUnit })} />
      </View>
      <Row>
        <Button text={S.meals.save} kind="primary" onPress={onSave} disabled={busy || !canKeep(f) || f.doubts.includes("basis")} />
      </Row>
    </>
  );
}

const leave = () => (router.canGoBack() ? router.back() : router.replace("/meals"));

/**
 * Food off a package into the log: the camera or a typed code finds the product, a photo of the label fills in what
 * nobody knows, and how much he had is logged. Each step lies on the one before it, and back takes one off.
 */
export default function Scan() {
  const insets = useSafeAreaInsets();
  const m = useMood();
  const [steps, setSteps] = useState<Step[]>([{ at: "scan" }]);
  const [busy, setBusy] = useState<Busy | null>(null);
  const [note, setNote] = useState("");
  const [typing, setTyping] = useState("");
  /** The photo nobody could look at just now, to send again. */
  const [again, setAgain] = useState<Picked | null>(null);
  const door = useRef(gate());
  /** Counts what he started or stopped, so an answer to something he cancelled is dropped. */
  const turn = useRef(0);
  const step = steps[steps.length - 1];
  const replace = (next: Step) => setSteps((all) => [...all.slice(0, -1), next]);
  const push = (next: Step) => {
    setTyping("");
    setAgain(null);
    setSteps((all) => [...all, next]);
  };

  const [here, setHere] = useState(true);
  useFocusEffect(
    useCallback(() => {
      setHere(true);
      return () => setHere(false);
    }, []),
  );
  const looking = here && step.at === "scan" && !busy;
  useEffect(() => {
    if (looking) door.current.open(Date.now());
  }, [looking]);
  useEffect(() => () => void (turn.current += 1), []);

  const begin = (what: Busy) => {
    setBusy(what);
    setNote("");
    const mine = ++turn.current;
    return () => turn.current === mine;
  };
  const stop = () => {
    turn.current += 1;
    setBusy(null);
  };
  /** Whether back had something here to undo. */
  const undo = () => {
    if (busy && busy !== "log" && busy !== "save") return stop(), true;
    if (steps.length === 1) return false;
    stop();
    setNote("");
    setAgain(null);
    setSteps((all) => all.slice(0, -1));
    return true;
  };
  const undoing = useRef(undo);
  undoing.current = undo;
  useFocusEffect(
    useCallback(() => {
      if (Platform.OS === "web") return;
      const sub = BackHandler.addEventListener("hardwareBackPress", () => {
        if (undoing.current()) return true;
        if (router.canGoBack()) return false;
        router.replace("/meals");
        return true;
      });
      return () => sub.remove();
    }, []),
  );

  /** Finds what a code is. `over` puts the answer in place of the step it was asked from. */
  const find = async (text: string, kind: string, over = false) => {
    const mine = begin("code");
    const show = over ? replace : push;
    try {
      const got = readScan(await engine.products.scanProduct(text, kind));
      if (!mine()) return;
      if (!got) setNote(T.failed);
      else if (got.at === "product") show(productStep(got.product, got.loggedAt));
      else if (got.why === "no_code" || got.why === "wrong_code") setNote(T.trouble[kind ? got.why : "wrong_code"]);
      else show({ at: "trouble", why: got.why, code: got.code, text, kind });
    } catch {
      if (mine()) setNote(S.meals.offline);
    }
    if (mine()) stop();
  };

  const seen = (text: string, kind: string) => {
    if (looking && door.current.take(text, Date.now())) void find(text, kind);
  };

  /** The code the step he is on belongs to, which is the product a label photo taken from there is of. */
  const codeHere = step.at === "product" ? step.product.code : step.at === "trouble" ? step.code : null;

  const photograph = async (from: () => Promise<Picked | null | "refused" | "failed">) => {
    const code = codeHere;
    const on = step.at === "product" ? step.product : null;
    let mine = begin("photo");
    const picked = await from().catch(() => "failed" as const);
    if (!mine()) return;
    if (!picked || typeof picked === "string") {
      stop();
      if (picked) setNote(picked === "refused" ? S.attach.cameraRefused : S.attach.cameraFailed);
      return;
    }
    mine = begin("label");
    setAgain(null);
    let photo: string | null = null;
    try {
      photo = (await engine.upload(picked.name, picked.type, await picked.read())).id;
      if (!mine()) return;
      const read = readLabel(await engine.products.productLabel(photo, code));
      if (!mine()) return;
      if (read?.at === "code") return void find(read.code, "", step.at === "trouble");
      if (!read) throw new HubError(422, "no label");
      push({ at: "label", uri: picked.uri, form: labelFrom(read.form, on) });
    } catch (e) {
      if (!mine()) return;
      const none = !!photo && e instanceof HubError && e.status === 422;
      if (none) push({ at: "label", uri: picked.uri, form: { ...(on ? formOf(on) : blankForm(code)), photo } });
      else setAgain(picked);
      setNote(none ? T.unreadable : e instanceof HubError && e.status === 502 ? T.unseen : S.meals.offline);
    }
    stop();
  };

  const save = async () => {
    if (step.at !== "label" || busy || !canKeep(step.form)) return;
    const mine = begin("save");
    try {
      const product = readProduct(await engine.products.saveProduct(bodyOf(step.form)));
      if (!mine()) return;
      if (product) setSteps([{ at: "scan" }, productStep(product, null)]);
      else setNote(T.failed);
    } catch (e) {
      if (mine()) setNote(e instanceof HubError && e.status === 400 ? T.failed : S.meals.offline);
    }
    if (mine()) stop();
  };

  const log = async () => {
    if (step.at !== "product" || busy) return;
    const much = typedNumber(step.amount);
    if (!much) return;
    const mine = begin("log");
    try {
      await engine.products.logProduct(step.product.id, much, step.unit, step.key);
      if (mine()) leave();
    } catch (e) {
      if (!mine()) return;
      setNote(e instanceof HubError && e.status === 400 ? T.failed : S.meals.offline);
      stop();
    }
  };

  const keyboard = useReanimatedKeyboardAnimation();
  const lift = useAnimatedStyle(() => ({ paddingBottom: -keyboard.height.value }));
  const scroller = useRef<React.ComponentRef<typeof ScrollView>>(null);
  useEffect(() => scroller.current?.scrollTo({ y: 0, animated: false }), [steps.length]);

  const photos = (
    <Row>
      {again && !busy ? <Button text={T.retry} kind="primary" onPress={() => void photograph(async () => again)} /> : null}
      {LIVE ? <Button text={T.takeLabel} onPress={() => void photograph(takePhoto)} disabled={!!busy} /> : null}
      <Button text={T.pickLabel} onPress={() => void photograph(async () => (await pickPhotos(1))[0] ?? null)} disabled={!!busy} />
    </Row>
  );
  const waiting = busy === "code" || busy === "label" ? T.busy[busy] : null;

  let body: ReactNode;
  if (step.at === "scan")
    body = (
      <>
        {here && busy !== "photo" && busy !== "label" ? <Scanner onCode={seen} /> : null}
        <View style={{ flexDirection: "row", gap: space(2) }}>
          <TextInput
            value={typing}
            onChangeText={(s) => setTyping(s.replace(/[^0-9 ]/g, ""))}
            onSubmitEditing={() => typing.trim() && !busy && void find(typing, "")}
            keyboardType="number-pad"
            returnKeyType="search"
            selectTextOnFocus
            maxLength={20}
            placeholder={T.code}
            placeholderTextColor={color.dim}
            accessibilityLabel={T.code}
            style={{ ...field, flex: 1, minWidth: 0, ...tabular }}
          />
          <View style={{ width: 96, flexDirection: "row" }}>
            <Button text={T.find} kind="primary" onPress={() => void find(typing, "")} disabled={!typing.trim() || !!busy} />
          </View>
        </View>
        {photos}
      </>
    );
  else if (step.at === "trouble")
    body = (
      <>
        <Text style={{ color: color.text, fontFamily: font.display, ...type.title }}>{T.trouble[step.why]}</Text>
        {step.why === "offline" || step.why === "busy" ? (
          <Row>
            <Button text={T.retry} kind="primary" onPress={() => void find(step.text, step.kind, true)} disabled={!!busy} />
          </Row>
        ) : null}
        {photos}
        <Row>
          <Button text={T.byHand} onPress={() => push({ at: "label", uri: null, form: blankForm(step.code) })} disabled={!!busy} />
        </Row>
      </>
    );
  else if (step.at === "product") body = <ProductView step={step} set={replace} busy={!!busy} onLog={() => void log()} onEdit={() => (setNote(""), push({ at: "label", uri: null, form: formOf(step.product) }))} photos={photos} />;
  else body = <LabelView step={step} set={replace} busy={!!busy} onSave={() => void save()} />;

  return (
    <Animated.View style={[{ flex: 1, backgroundColor: color.bg }, lift]}>
      <StatusBar style={m.fill === color.attention ? "dark" : "light"} />
      <MoodBlock mood={{ ...m, headline: T.titles[step.at === "trouble" ? "scan" : step.at] }} label={S.rooms.meals} height={118} inset={insets.top} onBack={() => undo() || leave()} backLabel={S.back} />
      <ScrollView ref={scroller} style={{ flex: 1 }} contentContainerStyle={{ padding: space(3.5), paddingBottom: space(6) + insets.bottom, gap: space(5), width: "100%", maxWidth: MAX, alignSelf: "center" }} keyboardShouldPersistTaps="handled">
        {waiting ? (
          <View style={{ flexDirection: "row", alignItems: "center", gap: space(3) }}>
            <ActivityIndicator color={color.sub} />
            <Text accessibilityLiveRegion="polite" style={{ ...words, flex: 1, minWidth: 0 }}>{waiting}</Text>
            <Pressable onPress={stop} accessibilityRole="button" hitSlop={space(2)} style={({ pressed }) => ({ minHeight: 44, justifyContent: "center", opacity: pressed ? 0.6 : 1 })}>
              <Text style={{ color: color.sub, fontFamily: font.medium, ...type.body }}>{S.meals.cancel}</Text>
            </Pressable>
          </View>
        ) : null}
        {note ? <Warn>{note}</Warn> : null}
        {body}
      </ScrollView>
    </Animated.View>
  );
}
