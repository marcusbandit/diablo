import { router, useFocusEffect } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { Fragment, useCallback, useEffect, useMemo, useState } from "react";
import { AppState, BackHandler, Pressable, ScrollView, Text, View } from "react-native";
import { useReanimatedKeyboardAnimation } from "react-native-keyboard-controller";
import Animated, { useAnimatedStyle } from "react-native-reanimated";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { assist } from "../modules/diablo-assist";
import { useAsks } from "../src/answers";
import { doing } from "../src/engine/derive";
import { MAIN, type Shown } from "../src/engine/engine";
import { useSplit } from "../src/layout";
import { liveLine } from "../src/live";
import { plain } from "../src/markdown";
import { mood } from "../src/mood";
import { MoodBlock } from "../src/MoodBlock";
import { assistIntro } from "../src/platform";
import { S } from "../src/strings";
import { stack } from "../src/tasks";
import { color, font, space, type } from "../src/tokens";
import { AskRow, Chip } from "../src/ui/Ask";
import { Composer } from "../src/ui/Composer";
import { TaskStack } from "../src/ui/TaskStack";
import { offered, UpdateOffer } from "../src/ui/Update";
import { engine, useEngine } from "../src/useEngine";
import { useDraft } from "../src/useDraft";
import { useNow } from "../src/useNow";
import { useUpdate } from "../src/useUpdate";

const EMPTY: Shown[] = [];
/** Whether the assistant's introduction was opened in this run of the app. */
let introOpened = false;

/** How many asks the den shows before the rest wait behind Needs you. */
const ASKS_SHOWN = 3;

const ROOMS = [
  { label: S.rooms.workout, href: "/workout" },
  { label: S.rooms.groceries, href: "/groceries" },
] as const;

function Hairline() {
  return <View style={{ height: 1, backgroundColor: color.line }} />;
}

/**
 * Home. His mood on top, what needs him answered in place, the work he runs folded into one
 * line, his last word as the way into Talk, the rooms, and the input at the bottom. Split, the
 * left half is this page and Talk sits on the right.
 */
export default function Den() {
  const insets = useSafeAreaInsets();
  const split = useSplit();
  const typed = useDraft(MAIN).text;
  const [stackOpen, setStackOpen] = useState(false);
  const s = useEngine((x) => x);
  const asks = useAsks();
  const update = useUpdate();
  const working = s.busy.length > 0 || Object.keys(s.turns).length > 0;
  const now = useNow(working || stackOpen);
  const state = doing(s, typed.length > 0);
  const m = mood(state, asks.length, s.link);
  const tasks = useMemo(() => stack(s.tasks, now), [s.tasks, now]);
  const lines = s.conversations[MAIN] ?? EMPTY;
  const last = useMemo(() => [...lines].reverse().find((l) => l.role === "assistant" && l.text.trim()), [lines]);

  // The screen draws edge to edge, so Android does not resize it for the keyboard: the column
  // gives up the keyboard's height frame by frame, on the UI thread, and the input rides on top.
  // Numbers only inside the worklets: a plain JS function such as space() cannot run there.
  const keyboard = useReanimatedKeyboardAnimation();
  const pad = space(3.5);
  const inset = insets.bottom;
  const lift = useAnimatedStyle(() => ({ paddingBottom: -keyboard.height.value }));
  const bar = useAnimatedStyle(() => ({ paddingBottom: pad + inset * (1 - keyboard.progress.value) }));

  // The assistant's introduction opens once, the first time the hub knows this phone. Steps left
  // for later keep one quiet line here that opens it again.
  const [assistLeft, setAssistLeft] = useState(false);
  useEffect(() => {
    if (!assist.available) return;
    const check = () => {
      const st = assist.status();
      setAssistLeft(!(st.mic && st.assistant && st.overlay));
    };
    check();
    const sub = AppState.addEventListener("change", (x) => x === "active" && check());
    return () => sub.remove();
  }, []);
  useEffect(() => {
    if (s.link !== "online" || !assistLeft || introOpened) return;
    void assistIntro.seen().then((seen) => {
      // The link can come back online before the first push settles; the introduction opens once.
      if (seen || introOpened) return;
      introOpened = true;
      router.push("/assistant");
    });
  }, [s.link, assistLeft]);

  // Back closes the open task stack first; with nothing open it leaves the app, as Android does.
  useFocusEffect(
    useCallback(() => {
      const sub = BackHandler.addEventListener("hardwareBackPress", () => {
        if (!stackOpen) return false;
        setStackOpen(false);
        return true;
      });
      return () => sub.remove();
    }, [stackOpen]),
  );

  const shownAsks = asks.slice(0, ASKS_SHOWN);
  const more = asks.length - shownAsks.length;

  return (
    <Animated.View style={[{ flex: 1, backgroundColor: color.bg }, split ? null : lift]}>
      <StatusBar style={m.fill === color.attention ? "dark" : "light"} />
      <MoodBlock
        mood={m}
        label={liveLine(s.busy, s.turns, now) ?? S.state[state]}
        height={split ? 170 : 150}
        inset={insets.top}
        onHeadline={() => router.push("/needs")}
      />
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: space(3.5), paddingTop: space(4), gap: space(4), flexGrow: 1 }} keyboardShouldPersistTaps="handled">
        {s.pairing.confirm ? (
          <View style={{ gap: space(2) }}>
            <Text style={{ color: color.text, fontFamily: font.medium, ...type.body }}>{S.pairing.ask(s.pairing.confirm.host)}</Text>
            <View style={{ flexDirection: "row", gap: space(3) }}>
              <Chip label={S.pairing.yes} onPress={() => void engine.confirmHost(true)} />
              <Chip label={S.pairing.no} onPress={() => void engine.confirmHost(false)} />
            </View>
          </View>
        ) : null}
        {s.pairing.working ? <Text style={{ color: color.sub, fontFamily: font.regular, ...type.body }}>{S.pairing.working}</Text> : null}
        {s.pairing.error ? <Text style={{ color: color.attention, fontFamily: font.regular, ...type.body }}>{s.pairing.error}</Text> : null}

        {shownAsks.map((a, i) => (
          <Fragment key={a.key}>
            {i ? <Hairline /> : null}
            <AskRow ask={a} />
          </Fragment>
        ))}
        {more > 0 ? (
          <Pressable onPress={() => router.push("/needs")} accessibilityRole="button" style={({ pressed }) => ({ opacity: pressed ? 0.7 : 1 })}>
            <Text style={{ color: color.attention, fontFamily: font.medium, ...type.body }}>{S.needs.more(more)}</Text>
          </Pressable>
        ) : null}
        {shownAsks.length && (tasks.running.length || tasks.finished.length || tasks.waiting.length) ? <Hairline /> : null}

        <TaskStack stack={tasks} open={stackOpen} onToggle={() => setStackOpen((o) => !o)} now={now} />

        {!split && last ? (
          <Pressable onPress={() => router.push("/talk")} accessibilityRole="button" accessibilityLabel={S.talk} style={({ pressed }) => ({ opacity: pressed ? 0.7 : 1, gap: space(1) })}>
            <Hairline />
            <Text numberOfLines={3} style={{ color: color.sub, fontFamily: font.regular, ...type.body, paddingTop: space(3) }}>
              {plain(last.text)}
            </Text>
          </Pressable>
        ) : null}

        <View style={{ marginTop: "auto", gap: space(3), paddingTop: space(4) }}>
          {offered(update) ? (
            <View style={{ gap: space(3), paddingBottom: space(1) }}>
              <Hairline />
              <UpdateOffer u={update} later />
            </View>
          ) : null}
          {assistLeft && s.link === "online" ? (
            <Pressable onPress={() => router.push("/assistant")}>
              <Text style={{ color: color.sub, fontFamily: font.medium, ...type.body }}>{S.assist}</Text>
            </Pressable>
          ) : null}
          <View style={{ flexDirection: "row", flexWrap: "wrap", columnGap: space(4.5), rowGap: space(1) }}>
            {ROOMS.map((r) => (
              <Pressable key={r.href} onPress={() => router.push(r.href)} accessibilityRole="button" hitSlop={space(2)} style={({ pressed }) => ({ opacity: pressed ? 0.6 : 1 })}>
                <Text style={{ color: color.text, fontFamily: font.heavy, ...type.title }}>{r.label}</Text>
              </Pressable>
            ))}
          </View>
          <Pressable onPress={() => router.push("/settings")} accessibilityRole="button" hitSlop={space(2)} style={({ pressed }) => ({ alignSelf: "flex-start", opacity: pressed ? 0.6 : 1 })}>
            <Text style={{ color: color.dim, fontFamily: font.medium, ...type.body }}>{S.settings.title}</Text>
          </Pressable>
        </View>
      </ScrollView>
      {split ? (
        <View style={{ height: insets.bottom }} />
      ) : (
        <Animated.View style={[{ paddingHorizontal: space(3.5), paddingTop: space(2) }, bar]}>
          <Composer placeholder={S.talk} onSent={() => router.push("/talk")} />
        </Animated.View>
      )}
    </Animated.View>
  );
}
