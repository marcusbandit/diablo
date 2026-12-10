import { router, useFocusEffect } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useCallback, useEffect, useRef, useState } from "react";
import { BackHandler, Platform, Pressable, ScrollView, Text, TextInput, View } from "react-native";
import { useReanimatedKeyboardAnimation } from "react-native-keyboard-controller";
import Animated, { FadeIn, FadeOut, useAnimatedStyle } from "react-native-reanimated";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { doing, needsYou } from "../src/engine/derive";
import { cause } from "../src/engine/hubload";
import { mood } from "../src/mood";
import { MoodBlock } from "../src/MoodBlock";
import { S } from "../src/strings";
import {
  ASPIRATIONS,
  applyRemove,
  blank,
  CATEGORIES,
  count,
  type Draft,
  draftOf,
  type Entry,
  type Group,
  type Person,
  readTaste,
  removeAct,
  saveAct,
  STANCES,
  type Taste,
} from "../src/taste";
import { color, font, radius, space, state as stateColor, tone, type } from "../src/tokens";
import { engine, useEngine } from "../src/useEngine";

const SECTION = "taste";
const ROW = 52;
const MAX = 720;
const T = S.taste;

/** Colour says which way a stance leans and nothing else. */
const LEAN: Record<string, string> = {
  love: stateColor.speaking,
  like: stateColor.speaking,
  neutral: color.dim,
  dislike: tone.fail,
  hate: tone.fail,
  avoid: tone.fail,
};

const categoryName = (c: string) => T.categories[c] ?? c.charAt(0).toUpperCase() + c.slice(1);

function Heading({ children, big = false }: { children: string; big?: boolean }) {
  return big ? (
    <Text style={{ color: color.text, fontFamily: font.display, ...type.title }}>{children}</Text>
  ) : (
    <Text style={{ color: color.dim, fontFamily: font.medium, ...type.small, letterSpacing: 0.2 }}>{children}</Text>
  );
}

function Row({ e, onPress }: { e: Entry; onPress: () => void }) {
  const marks = [
    e.note,
    e.aspiration ? T.aspirations[e.aspiration] : "",
    e.certainty === "low" ? T.secondHand : e.certainty === "medium" ? T.guessed : "",
  ].filter(Boolean);
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={`${e.item} ${e.context} ${T.stances[e.stance]}`}
      style={({ pressed }) => ({
        minHeight: ROW,
        flexDirection: "row",
        alignItems: "center",
        gap: space(3),
        paddingVertical: space(2),
        borderBottomWidth: 1,
        borderBottomColor: color.line,
        opacity: pressed ? 0.6 : 1,
      })}
    >
      <View style={{ flex: 1, minWidth: 0 }}>
        <Text style={{ color: color.text, fontFamily: font.medium, ...type.body }}>
          {e.item}
          {e.context ? <Text style={{ color: color.sub, fontFamily: font.regular }}>{` ${e.context.toLowerCase()}`}</Text> : null}
        </Text>
        {marks.length ? <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub }}>{marks.join(" · ")}</Text> : null}
      </View>
      <Text style={{ color: LEAN[e.stance], fontFamily: font.medium, ...type.body }}>{T.stances[e.stance]}</Text>
    </Pressable>
  );
}

/** A row of choices where one is picked; it wraps into even rows on a narrow screen. */
function Choice<K extends string>({ options, value, label, onPick, columns }: { options: readonly K[]; value: K; label: (k: K) => string; onPick: (k: K) => void; columns: number }) {
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(1.5) }}>
      {options.map((k) => {
        const on = k === value;
        return (
          <Pressable
            key={k || "none"}
            onPress={() => onPick(k)}
            accessibilityRole="radio"
            accessibilityState={{ selected: on }}
            style={({ pressed }) => ({
              flexGrow: 1,
              flexBasis: `${Math.floor(100 / columns) - 3}%`,
              alignItems: "center",
              paddingVertical: space(2.5),
              borderRadius: radius.control,
              backgroundColor: on ? color.text : color.raised,
              opacity: pressed ? 0.7 : 1,
            })}
          >
            <Text style={{ color: on ? color.bg : color.text, fontFamily: font.medium, ...type.body }}>{label(k)}</Text>
          </Pressable>
        );
      })}
    </View>
  );
}

function Field({ label, value, onChange, placeholder, multiline = false }: { label: string; value: string; onChange: (s: string) => void; placeholder?: string; multiline?: boolean }) {
  return (
    <View style={{ gap: space(1.5) }}>
      <Heading>{label}</Heading>
      <TextInput
        value={value}
        onChangeText={onChange}
        placeholder={placeholder}
        placeholderTextColor={color.dim}
        accessibilityLabel={label}
        multiline={multiline}
        autoCapitalize="sentences"
        style={{ backgroundColor: color.raised, borderRadius: radius.field, paddingHorizontal: space(3), paddingVertical: space(2.5), color: color.text, fontFamily: font.regular, ...type.body }}
      />
    </View>
  );
}

function Button({ label, onPress, kind = "plain", disabled = false }: { label: string; onPress: () => void; kind?: "primary" | "plain" | "danger"; disabled?: boolean }) {
  const bg = kind === "primary" ? color.text : color.raised;
  const ink = kind === "primary" ? color.bg : kind === "danger" ? tone.fail : color.text;
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="button"
      style={({ pressed }) => ({ flexGrow: 1, alignItems: "center", backgroundColor: bg, opacity: disabled ? 0.4 : pressed ? 0.8 : 1, borderRadius: radius.field, paddingVertical: space(3), paddingHorizontal: space(4) })}
    >
      <Text style={{ color: ink, fontFamily: font.heavy, ...type.body }}>{label}</Text>
    </Pressable>
  );
}

function Editor({ draft, set, onSave, onRemove, onCancel, inset }: { draft: Draft; set: (d: Draft) => void; onSave: () => void; onRemove: () => void; onCancel: () => void; inset: number }) {
  const standard = (CATEGORIES as readonly string[]).includes(draft.category);
  const picked = standard ? (draft.category as (typeof CATEGORIES)[number]) : "other";
  const free = picked === "other";
  return (
    <Animated.View entering={FadeIn.duration(160)} exiting={FadeOut.duration(120)} style={{ position: "absolute", left: 0, right: 0, top: 0, bottom: 0, backgroundColor: color.scrim }}>
      <Pressable style={{ flex: 1 }} onPress={onCancel} accessibilityRole="button" accessibilityLabel={T.cancel} />
      <View style={{ maxHeight: "88%", backgroundColor: color.surface, borderTopLeftRadius: 24, borderTopRightRadius: 24, width: "100%", maxWidth: MAX, alignSelf: "center" }}>
        <ScrollView contentContainerStyle={{ padding: space(4), paddingBottom: space(4) + inset, gap: space(4) }} keyboardShouldPersistTaps="handled">
          <Heading big>{draft.id === undefined ? T.newTitle : T.editTitle}</Heading>
          <Field label={T.item} value={draft.item} onChange={(item) => set({ ...draft, item })} placeholder={T.itemPlaceholder} />
          <View style={{ gap: space(1.5) }}>
            <Heading>{T.stance}</Heading>
            <Choice options={STANCES} value={draft.stance} label={(k) => T.stances[k]} onPick={(stance) => set({ ...draft, stance })} columns={3} />
          </View>
          <Field label={T.context} value={draft.context} onChange={(context) => set({ ...draft, context })} placeholder={T.contextPlaceholder} />
          <View style={{ gap: space(1.5) }}>
            <Heading>{T.category}</Heading>
            <Choice options={CATEGORIES} value={picked} label={categoryName} onPick={(c) => set({ ...draft, category: c })} columns={4} />
            {free ? (
              <TextInput
                value={draft.category === "other" ? "" : draft.category}
                onChangeText={(c) => set({ ...draft, category: c.trim() ? c : "other" })}
                placeholder={T.otherCategoryPlaceholder}
                placeholderTextColor={color.dim}
                accessibilityLabel={T.otherCategoryPlaceholder}
                autoCapitalize="none"
                style={{ backgroundColor: color.raised, borderRadius: radius.field, paddingHorizontal: space(3), paddingVertical: space(2.5), color: color.text, fontFamily: font.regular, ...type.body }}
              />
            ) : null}
          </View>
          <Field label={T.person} value={draft.person} onChange={(person) => set({ ...draft, person })} placeholder={T.personPlaceholder} />
          <View style={{ gap: space(1.5) }}>
            <Heading>{T.aspiration}</Heading>
            <Choice options={ASPIRATIONS} value={draft.aspiration} label={(k) => T.aspirations[k]} onPick={(aspiration) => set({ ...draft, aspiration })} columns={3} />
          </View>
          <Field label={T.note} value={draft.note} onChange={(note) => set({ ...draft, note })} multiline />
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(2) }}>
            {draft.id !== undefined ? <Button label={T.remove} kind="danger" onPress={onRemove} /> : null}
            <Button label={T.cancel} onPress={onCancel} />
            <Button label={T.save} kind="primary" onPress={onSave} disabled={!draft.item.trim()} />
          </View>
        </ScrollView>
      </View>
    </Animated.View>
  );
}

export default function TasteRoom() {
  const insets = useSafeAreaInsets();
  const s = useEngine((x) => x);
  const now = doing(s, false);
  const m = mood(now, needsYou(s), s.link, cause(s.hubWatch, Date.now()));
  const tick = s.panelTick[SECTION] ?? 0;

  const [t, setT] = useState<Taste | null>(null);
  const [failed, setFailed] = useState(false);
  const [error, setError] = useState("");
  const [quick, setQuick] = useState("");
  const [draft, setDraft] = useState<Draft | null>(null);
  const pending = useRef(0);
  const taps = useRef(0);

  // A read that started before a tap never lands after it: the tap's own answer is newer.
  const load = useCallback(() => {
    const at = taps.current;
    void engine.panel(SECTION).then((got) => {
      if (pending.current > 0 || at !== taps.current) return;
      const read = readTaste(got);
      if (read) setT(read);
      setFailed(!read);
    });
  }, []);
  useEffect(load, [load, tick, s.link]);

  const send = async (act: Record<string, unknown>): Promise<boolean> => {
    pending.current += 1;
    taps.current += 1;
    setError("");
    const out = await engine.act(act, SECTION);
    pending.current -= 1;
    if ("error" in out) {
      setError(out.error);
      if (pending.current === 0) load();
      return false;
    }
    if (pending.current === 0) {
      const read = readTaste(out.panel);
      if (read) setT(read);
      else load();
    }
    return true;
  };

  const save = () => {
    if (!draft || !draft.item.trim()) return;
    const kept = draft;
    setDraft(null);
    // A refused save opens the editor again with what he typed, so nothing is lost.
    void send(saveAct(kept, t?.owner ?? "Marcus")).then((ok) => {
      if (!ok) setDraft((cur) => cur ?? kept);
    });
  };

  const remove = () => {
    if (!draft || draft.id === undefined) return;
    const id = draft.id;
    setT((cur) => (cur ? applyRemove(cur, id) : cur));
    void send(removeAct(id));
    setDraft(null);
  };

  const open = () => {
    setDraft(blank(quick));
    setQuick("");
  };

  useFocusEffect(
    useCallback(() => {
      if (Platform.OS === "web") return;
      const sub = BackHandler.addEventListener("hardwareBackPress", () => {
        if (draft) return setDraft(null), true;
        if (quick) return setQuick(""), true;
        if (router.canGoBack()) return false;
        router.replace("/");
        return true;
      });
      return () => sub.remove();
    }, [draft, quick]),
  );

  const keyboard = useReanimatedKeyboardAnimation();
  const pad = space(3.5);
  const inset = insets.bottom;
  const lift = useAnimatedStyle(() => ({ paddingBottom: -keyboard.height.value }));
  const bar = useAnimatedStyle(() => ({ paddingBottom: pad + inset * (1 - keyboard.progress.value) }));

  const n = t ? count(t) : 0;

  const person = (p: Person) => (
    <View key={p.key} style={{ gap: space(4) }}>
      <Heading big>{p.own ? T.you : p.person}</Heading>
      {p.groups.map((g: Group) => (
        <View key={g.category} style={{ gap: space(1) }}>
          <Heading>{categoryName(g.category)}</Heading>
          {g.entries.map((e) => (
            <Row key={e.id} e={e} onPress={() => setDraft(draftOf(p, g, e))} />
          ))}
        </View>
      ))}
    </View>
  );

  return (
    <Animated.View style={[{ flex: 1, backgroundColor: color.bg }, lift]}>
      <StatusBar style={m.fill === color.attention ? "dark" : "light"} />
      <MoodBlock
        mood={{ ...m, headline: S.rooms.taste }}
        label={S.state[now]}
        height={118}
        inset={insets.top}
        onBack={() => (router.canGoBack() ? router.back() : router.replace("/"))}
        backLabel={S.back}
      />
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: space(3.5), paddingBottom: space(6), width: "100%", maxWidth: MAX, alignSelf: "center" }} keyboardShouldPersistTaps="handled">
        <View style={{ gap: space(6) }}>
          <View>
            <Text style={{ color: color.text, fontFamily: font.display, ...type.big, letterSpacing: -1 }}>{n}</Text>
            <Text style={{ color: color.sub, fontFamily: font.medium, ...type.body }}>{T.count(n)}</Text>
          </View>
          {failed ? (
            <Pressable onPress={load} accessibilityRole="button">
              <Text style={{ color: color.attention, fontFamily: font.regular, ...type.body }}>{T.offline}</Text>
            </Pressable>
          ) : null}
          {error ? <Text style={{ color: color.attention, fontFamily: font.regular, ...type.body }}>{error}</Text> : null}
          {t && !t.people.length ? <Text style={{ color: color.sub, fontFamily: font.regular, ...type.body }}>{T.empty}</Text> : null}
          {t?.people.map(person)}
        </View>
      </ScrollView>
      <Animated.View style={[{ flexDirection: "row", gap: space(2), paddingHorizontal: space(3.5), paddingTop: space(2), width: "100%", maxWidth: MAX, alignSelf: "center" }, bar]}>
        <TextInput
          value={quick}
          onChangeText={setQuick}
          onSubmitEditing={open}
          submitBehavior="submit"
          returnKeyType="next"
          autoCapitalize="sentences"
          placeholder={T.itemPlaceholder}
          placeholderTextColor={color.dim}
          accessibilityLabel={T.item}
          style={{ flex: 1, minWidth: 0, backgroundColor: color.raised, borderRadius: radius.field, paddingHorizontal: space(3), paddingVertical: space(2.5), color: color.text, fontFamily: font.regular, ...type.body }}
        />
        <Pressable
          onPress={open}
          accessibilityRole="button"
          style={({ pressed }) => ({ justifyContent: "center", backgroundColor: color.text, opacity: pressed ? 0.8 : 1, borderRadius: radius.field, paddingHorizontal: space(4) })}
        >
          <Text style={{ color: color.bg, fontFamily: font.heavy, ...type.body }}>{T.add}</Text>
        </Pressable>
      </Animated.View>
      {draft ? <Editor draft={draft} set={setDraft} onSave={save} onRemove={remove} onCancel={() => setDraft(null)} inset={inset} /> : null}
    </Animated.View>
  );
}
