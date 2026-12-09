import { router, useFocusEffect } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useCallback, useEffect, useRef, useState } from "react";
import { BackHandler, Platform, Pressable, ScrollView, Text, TextInput, View, useWindowDimensions } from "react-native";
import { useReanimatedKeyboardAnimation } from "react-native-keyboard-controller";
import Animated, { useAnimatedStyle } from "react-native-reanimated";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { doing, needsYou } from "../src/engine/derive";
import { addAct, apply, applyAdd, type Change, changeAct, cleanName, type Groceries, type Item, readGroceries } from "../src/groceries";
import { mood } from "../src/mood";
import { MoodBlock } from "../src/MoodBlock";
import { color, font, radius, space, type, type State } from "../src/tokens";
import { engine, useEngine } from "../src/useEngine";
import { cause } from "../src/engine/hubload";

const SECTION = "groceries";
const WIDE = 600;
const ROW = 52;

const T = {
  state: { resting: "Resting", listening: "Listening", thinking: "Thinking", speaking: "Speaking", trouble: "Trouble" } as Record<State, string>,
  room: "Groceries",
  back: "Back to the den",
  toBuy: (n: number) => (n === 1 ? "item to buy" : "items to buy"),
  addPlaceholder: "Add an item",
  addButton: "Add",
  often: "Often bought",
  list: "To buy",
  empty: "Nothing to buy, sir.",
  clear: "Clear bought",
  home: "At home",
  used: "Used up",
  tossed: "Thrown away",
  remove: "Remove",
  unbought: "Mark not bought",
  offline: "I can't reach the hub, sir.",
} as const;

function Heading({ children }: { children: string }) {
  return <Text style={{ color: color.dim, fontFamily: font.medium, ...type.small, letterSpacing: 0.2 }}>{children}</Text>;
}

function Chip({ label, onPress }: { label: string; onPress: () => void }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      style={({ pressed }) => ({ backgroundColor: color.raised, opacity: pressed ? 0.7 : 1, borderRadius: radius.control, paddingHorizontal: space(3), paddingVertical: space(2.5) })}
    >
      <Text style={{ color: color.text, fontFamily: font.medium, ...type.body }}>{label}</Text>
    </Pressable>
  );
}

function Tick({ on }: { on: boolean }) {
  return (
    <View
      style={{
        width: 26,
        height: 26,
        borderRadius: 13,
        borderWidth: 2,
        borderColor: on ? color.sub : color.dim,
        backgroundColor: on ? color.sub : "transparent",
        alignItems: "center",
        justifyContent: "center",
      }}
    >
      {on ? <Text style={{ color: color.bg, fontFamily: font.heavy, fontSize: 15, lineHeight: 18 }}>✓</Text> : null}
    </View>
  );
}

/** One row of the list: the whole row ticks it, the cross on the right takes it off. */
function ListRow({ item, ticked, onTick, onRemove }: { item: Item; ticked: boolean; onTick: () => void; onRemove: () => void }) {
  return (
    <View style={{ flexDirection: "row", alignItems: "center", borderBottomWidth: 1, borderBottomColor: color.line }}>
      <Pressable
        onPress={onTick}
        accessibilityRole="checkbox"
        accessibilityState={{ checked: ticked }}
        accessibilityLabel={ticked ? `${T.unbought}: ${item.name}` : item.name}
        style={({ pressed }) => ({ flex: 1, minWidth: 0, minHeight: ROW, flexDirection: "row", alignItems: "center", gap: space(3), opacity: pressed ? 0.6 : 1 })}
      >
        <Tick on={ticked} />
        <Text
          style={{
            flex: 1,
            minWidth: 0,
            color: ticked ? color.dim : color.text,
            textDecorationLine: ticked ? "line-through" : "none",
            fontFamily: font.medium,
            ...type.body,
          }}
        >
          {item.name}
        </Text>
      </Pressable>
      <Pressable
        onPress={onRemove}
        accessibilityRole="button"
        accessibilityLabel={`${T.remove} ${item.name}`}
        hitSlop={space(2)}
        style={({ pressed }) => ({ width: ROW, height: ROW, alignItems: "center", justifyContent: "center", opacity: pressed ? 0.5 : 1 })}
      >
        <Text style={{ color: color.dim, fontFamily: font.medium, fontSize: 22, lineHeight: 26 }}>×</Text>
      </Pressable>
    </View>
  );
}

function HomeRow({ item, onUsed, onTossed }: { item: Item; onUsed: () => void; onTossed: () => void }) {
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: space(2), paddingVertical: space(2), borderBottomWidth: 1, borderBottomColor: color.line }}>
      <Text style={{ flexGrow: 1, flexShrink: 1, flexBasis: 120, minWidth: 0, color: color.text, fontFamily: font.medium, ...type.body }}>{item.name}</Text>
      <View style={{ flexDirection: "row", gap: space(2) }}>
        <Chip label={T.used} onPress={onUsed} />
        <Chip label={T.tossed} onPress={onTossed} />
      </View>
    </View>
  );
}

export default function GroceriesRoom() {
  const insets = useSafeAreaInsets();
  const { width: windowWidth } = useWindowDimensions();
  const [width, setWidth] = useState(windowWidth);
  const wide = width >= WIDE;
  const s = useEngine((x) => x);
  const now = doing(s, false);
  const m = mood(now, needsYou(s), s.link, cause(s.hubWatch, Date.now()));
  const tick = s.panelTick[SECTION] ?? 0;

  const [g, setG] = useState<Groceries | null>(null);
  const [failed, setFailed] = useState(false);
  const [error, setError] = useState("");
  const [draft, setDraft] = useState("");
  const pending = useRef(0);
  const taps = useRef(0);
  const nextTemp = useRef(-1);

  // A read that started before a tap never lands after it: the tap's own answer is newer.
  const load = useCallback(() => {
    const at = taps.current;
    void engine.panel(SECTION).then((got) => {
      if (pending.current > 0 || at !== taps.current) return;
      const read = readGroceries(got);
      if (read) setG(read);
      setFailed(!read);
    });
  }, []);
  useEffect(load, [load, tick, s.link]);

  // Taps show at once. The hub's answer only replaces the screen once every tap has answered,
  // so a slow reply to an early tap never undoes a later one.
  const send = async (act: Record<string, unknown>) => {
    pending.current += 1;
    taps.current += 1;
    setError("");
    const out = await engine.act(act, SECTION);
    pending.current -= 1;
    if ("error" in out) {
      setError(out.error);
      if (pending.current === 0) load();
      return;
    }
    if (pending.current === 0) {
      const read = readGroceries(out.panel);
      if (read) setG(read);
      else load();
    }
  };

  const change = (c: Change, id?: number) => {
    setG((cur) => (cur ? apply(cur, c, id) : cur));
    void send(changeAct(c, id));
  };

  const add = (raw: string) => {
    const name = cleanName(raw);
    if (!name) return;
    const temp = nextTemp.current--;
    setG((cur) => (cur ? applyAdd(cur, name, temp) : cur));
    void send(addAct(name));
  };

  const submit = () => {
    const text = draft;
    setDraft("");
    add(text);
  };

  useFocusEffect(
    useCallback(() => {
      if (Platform.OS === "web") return;
      const sub = BackHandler.addEventListener("hardwareBackPress", () => {
        if (draft) return setDraft(""), true;
        if (router.canGoBack()) return false;
        router.replace("/");
        return true;
      });
      return () => sub.remove();
    }, [draft]),
  );

  const keyboard = useReanimatedKeyboardAnimation();
  const pad = space(3.5);
  const inset = insets.bottom;
  const lift = useAnimatedStyle(() => ({ paddingBottom: -keyboard.height.value }));
  const bar = useAnimatedStyle(() => ({ paddingBottom: pad + inset * (1 - keyboard.progress.value) }));

  const count = g?.need.length ?? 0;
  const nothing = g && !g.need.length && !g.got.length;

  const big = (
    <View>
      <Text style={{ color: color.text, fontFamily: font.display, ...type.big, letterSpacing: -1 }}>{count}</Text>
      <Text style={{ color: color.sub, fontFamily: font.medium, ...type.body }}>{T.toBuy(count)}</Text>
    </View>
  );

  const often = g?.often.length ? (
    <View style={{ gap: space(2) }}>
      <Heading>{T.often}</Heading>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(2) }}>
        {g.often.map((o) => (
          <Chip key={o.name} label={o.name} onPress={() => add(o.name)} />
        ))}
      </View>
    </View>
  ) : null;

  const list = g ? (
    <View style={{ gap: space(1) }}>
      <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: space(3), minHeight: 40 }}>
        <Heading>{T.list}</Heading>
        {g.got.length ? <Chip label={T.clear} onPress={() => change("clear")} /> : null}
      </View>
      {nothing ? (
        <Text style={{ color: color.sub, fontFamily: font.regular, ...type.body, paddingVertical: space(3) }}>{T.empty}</Text>
      ) : null}
      {g.need.map((x) => (
        <ListRow key={x.id} item={x} ticked={false} onTick={() => x.id > 0 && change("bought", x.id)} onRemove={() => x.id > 0 && change("remove", x.id)} />
      ))}
      {g.got.map((x) => (
        <ListRow key={x.id} item={x} ticked onTick={() => change("unbought", x.id)} onRemove={() => change("remove", x.id)} />
      ))}
    </View>
  ) : null;

  const home = g?.home.length ? (
    <View style={{ gap: space(1) }}>
      <Heading>{T.home}</Heading>
      {g.home.map((x) => (
        <HomeRow key={x.id} item={x} onUsed={() => change("used", x.id)} onTossed={() => change("tossed", x.id)} />
      ))}
    </View>
  ) : null;

  const notes = (
    <>
      {failed ? (
        <Pressable onPress={load} accessibilityRole="button">
          <Text style={{ color: color.attention, fontFamily: font.regular, ...type.body }}>{T.offline}</Text>
        </Pressable>
      ) : null}
      {error ? <Text style={{ color: color.attention, fontFamily: font.regular, ...type.body }}>{error}</Text> : null}
    </>
  );

  return (
    <Animated.View style={[{ flex: 1, backgroundColor: color.bg }, lift]} onLayout={(e) => setWidth(e.nativeEvent.layout.width)}>
      <StatusBar style={m.fill === color.attention ? "dark" : "light"} />
      <MoodBlock
        mood={{ ...m, headline: T.room }}
        label={T.state[now]}
        height={118}
        inset={insets.top}
        onBack={() => (router.canGoBack() ? router.back() : router.replace("/"))}
        backLabel={T.back}
      />
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: space(3.5), paddingBottom: space(6) }} keyboardShouldPersistTaps="handled">
        {wide ? (
          <View style={{ flexDirection: "row", gap: space(8) }}>
            <View style={{ flex: 1.2, minWidth: 0, gap: space(6) }}>
              {big}
              {notes}
              {list}
            </View>
            <View style={{ flex: 1, minWidth: 0, gap: space(6), paddingTop: space(2) }}>
              {often}
              {home}
            </View>
          </View>
        ) : (
          <View style={{ gap: space(6) }}>
            {big}
            {notes}
            {often}
            {list}
            {home}
          </View>
        )}
      </ScrollView>
      <Animated.View style={[{ flexDirection: "row", gap: space(2), paddingHorizontal: space(3.5), paddingTop: space(2) }, bar]}>
        <TextInput
          value={draft}
          onChangeText={setDraft}
          onSubmitEditing={submit}
          submitBehavior="submit"
          returnKeyType="done"
          autoCapitalize="sentences"
          placeholder={T.addPlaceholder}
          placeholderTextColor={color.dim}
          accessibilityLabel={T.addPlaceholder}
          style={{ flex: 1, minWidth: 0, backgroundColor: color.raised, borderRadius: radius.field, paddingHorizontal: space(3), paddingVertical: space(2.5), color: color.text, fontFamily: font.regular, ...type.body }}
        />
        <Pressable
          onPress={submit}
          disabled={!draft.trim()}
          accessibilityRole="button"
          style={({ pressed }) => ({
            justifyContent: "center",
            backgroundColor: color.text,
            opacity: !draft.trim() ? 0.4 : pressed ? 0.8 : 1,
            borderRadius: radius.field,
            paddingHorizontal: space(4),
          })}
        >
          <Text style={{ color: color.bg, fontFamily: font.heavy, ...type.body }}>{T.addButton}</Text>
        </Pressable>
      </Animated.View>
    </Animated.View>
  );
}
