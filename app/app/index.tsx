import { router } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { Fragment, useEffect, useMemo, useState } from "react";
import { AppState, Pressable, ScrollView, Text, View } from "react-native";
import { useReanimatedKeyboardAnimation } from "react-native-keyboard-controller";
import Animated, { useAnimatedStyle } from "react-native-reanimated";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { assist } from "../modules/diablo-assist";
import { health } from "../modules/diablo-health";
import { useAsks } from "../src/answers";
import { doing } from "../src/engine/derive";
import { MAIN, type Shown } from "../src/engine/engine";
import { useSplit } from "../src/layout";
import { liveLine } from "../src/live";
import { plain } from "../src/markdown";
import { mood } from "../src/mood";
import { MoodBlock } from "../src/MoodBlock";
import { assistIntro, healthIntro } from "../src/platform";
import { S } from "../src/strings";
import { stack } from "../src/tasks";
import { color, font, space, type } from "../src/tokens";
import { AskRow, Chip } from "../src/ui/Ask";
import { claudeOut, ClaudeNotice } from "../src/ui/Claude";
import { Composer } from "../src/ui/Composer";
import { bubble } from "../src/ui/Bubble";
import { GroceriesPanel, RemindersPanel, TripPanel, WorkPanel } from "../src/ui/Glance";
import { offered, UpdateOffer } from "../src/ui/Update";
import { engine, useEngine } from "../src/useEngine";
import { useDraft } from "../src/useDraft";
import { useGlance } from "../src/useGlance";
import { useNow } from "../src/useNow";
import { useUpdate } from "../src/useUpdate";

const EMPTY: Shown[] = [];
/** Whether the assistant's introduction was opened in this run of the app. */
let introOpened = false;
/** Whether the health introduction was opened in this run of the app. */
let healthOpened = false;

/** How many asks the den shows before the rest wait behind Needs you. */
const ASKS_SHOWN = 3;

/** Rooms without a panel of their own on the den. */
const ROOMS = [{ label: S.rooms.workout, href: "/workout" }] as const;

/** From this width in dp the den lays its panels out in two columns. */
const TWO_COLUMNS = 640;

function Hairline() {
  return <View style={{ height: 1, backgroundColor: color.line }} />;
}

/**
 * Home. His mood on top, what needs him answered in place, then a panel per room at a glance:
 * reminders counting down, the grocery list, the work he runs and the next trip. His last word
 * waits above the input as the way into Talk. Split, the left half is this page and Talk sits
 * on the right.
 */
export default function Den() {
  const insets = useSafeAreaInsets();
  const split = useSplit();
  const typed = useDraft(MAIN).text;
  const [width, setWidth] = useState(0);
  const s = useEngine((x) => x);
  const asks = useAsks();
  const update = useUpdate();
  const working = s.busy.length > 0 || Object.keys(s.turns).length > 0;
  const now = useNow(working);
  const glance = useGlance();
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
      setAssistLeft(!(st.mic && (st.wake || st.wakeChosen) && st.assistant && st.overlay));
    };
    check();
    const sub = AppState.addEventListener("change", (x) => x === "active" && check());
    return () => sub.remove();
  }, []);
  useEffect(() => {
    if (s.link !== "online" || !assistLeft || introOpened || healthOpened) return;
    void assistIntro.seen().then((seen) => {
      // The link can come back online before the first push settles; the introduction opens once.
      if (seen || introOpened || healthOpened) return;
      introOpened = true;
      router.push("/assistant");
    });
  }, [s.link, assistLeft]);

  // Health Connect's introduction opens once by itself, on a later launch than the assistant's, so
  // the two never queue up. Skipped, Settings keeps the way back.
  useEffect(() => {
    if (s.link !== "online" || !health.available || introOpened || healthOpened) return;
    void Promise.all([assistIntro.seen(), healthIntro.seen(), health.status()]).then(([assistSeen, seen, st]) => {
      // Read the assistant's steps here, not from state, which may not have caught up yet.
      const a = assist.status();
      const assistPending = assist.available && !(a.mic && (a.wake || a.wakeChosen) && a.assistant && a.overlay);
      if (healthOpened || introOpened || seen || (assistPending && !assistSeen)) return;
      if (st.sdk === "missing" || st.granted.length > 0) return;
      healthOpened = true;
      router.push("/health");
    }).catch(() => undefined);
  }, [s.link]);

  const shownAsks = asks.slice(0, ASKS_SHOWN);
  const wide = width >= TWO_COLUMNS;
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
        {claudeOut(s.claude) ? (
          <View style={{ gap: space(4) }}>
            <ClaudeNotice />
            <Hairline />
          </View>
        ) : null}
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

        <View onLayout={(e) => setWidth(e.nativeEvent.layout.width)} style={{ flexDirection: wide ? "row" : "column", alignItems: wide ? "flex-start" : "stretch", gap: space(3), marginTop: shownAsks.length ? space(2) : 0 }}>
          <View style={{ flex: wide ? 1 : undefined, minWidth: 0, gap: space(3) }}>
            <View style={{ flexDirection: "row", alignItems: "stretch", gap: space(3) }}>
              <RemindersPanel rows={glance.reminders} />
              <GroceriesPanel g={glance.groceries} />
            </View>
            <WorkPanel stack={tasks} />
          </View>
          {glance.trip ? (
            <View style={{ flex: wide ? 1 : undefined, minWidth: 0 }}>
              <TripPanel trip={glance.trip} split={split} />
            </View>
          ) : null}
        </View>

        <View style={{ gap: space(3), paddingTop: space(1) }}>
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
          <View style={{ flexDirection: "row", alignItems: "baseline", flexWrap: "wrap", columnGap: space(4.5), rowGap: space(1) }}>
            {ROOMS.map((r) => (
              <Pressable key={r.href} onPress={() => router.push(r.href)} accessibilityRole="button" hitSlop={space(2)} style={({ pressed }) => ({ opacity: pressed ? 0.6 : 1 })}>
                <Text style={{ color: color.text, fontFamily: font.heavy, ...type.title }}>{r.label}</Text>
              </Pressable>
            ))}
            <Pressable onPress={() => router.push("/settings")} accessibilityRole="button" hitSlop={space(2)} style={({ pressed }) => ({ marginLeft: "auto", opacity: pressed ? 0.6 : 1 })}>
              <Text style={{ color: color.dim, fontFamily: font.medium, ...type.body }}>{S.settings.title}</Text>
            </Pressable>
          </View>
        </View>

        {!split && last ? (
          <Pressable
            onPress={() => router.push("/talk")}
            accessibilityRole="button"
            accessibilityLabel={S.talk}
            style={({ pressed }) => [bubble(false, true), { marginTop: "auto", alignSelf: "flex-start", maxWidth: "88%", backgroundColor: color.his, opacity: pressed ? 0.8 : 1 }]}
          >
            <Text numberOfLines={3} style={{ color: color.text, fontFamily: font.regular, ...type.chat }}>
              {plain(last.text)}
            </Text>
          </Pressable>
        ) : null}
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
