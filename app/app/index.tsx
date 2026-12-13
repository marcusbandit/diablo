import { router, useIsFocused } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useCallback, useEffect, useState } from "react";
import { Pressable, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { assist } from "../modules/diablo-assist";
import { health } from "../modules/diablo-health";
import { phone } from "../modules/diablo-phone";
import { useAsks } from "../src/answers";
import { doing } from "../src/engine/derive";
import { MAIN } from "../src/engine/engine";
import { cause } from "../src/engine/hubload";
import { useSplit } from "../src/layout";
import { liveLine } from "../src/live";
import { mood } from "../src/mood";
import { useChosenPersona } from "../src/persona";
import { BarButton, Face, WorkLine } from "../src/MoodBlock";
import { assistIntro, bedtimeIntro, callsIntro, healthIntro, mealsIntro, tripIntro, welcome } from "../src/platform";
import { S } from "../src/strings";
import { color, font, radius, space, type } from "../src/tokens";
import { Chip } from "../src/ui/Ask";
import { claudeOut, ClaudeNotice } from "../src/ui/Claude";
import { Drawer } from "../src/ui/Drawer";
import { EarsToggle } from "../src/ui/Ears";
import { Camera, Menu } from "../src/ui/Icon";
import { Overview, useAssistLeft } from "../src/ui/Overview";
import { TalkPane } from "../src/ui/TalkPane";
import { offered, UpdateOffer, WhatChanged } from "../src/ui/Update";
import { engine, useEngine } from "../src/useEngine";
import { useDraft } from "../src/useDraft";
import { useNow } from "../src/useNow";
import { useUpdate } from "../src/useUpdate";
import { useWhatChanged } from "../src/useWhatChanged";
import { useReducedMotion } from "react-native-reanimated";

/** Whether the assistant's introduction or the welcome was opened in this run of the app. */
let introOpened = false;
let welcomeChecked = false;
/** Whether the health introduction was opened in this run of the app. */
let healthOpened = false;
/** Whether the trips introduction was opened in this run of the app. */
let tripOpened = false;
/** Whether the calls introduction was opened in this run of the app. */
let callsOpened = false;
/** Whether the bedtime introduction was opened in this run of the app. */
let bedtimeOpened = false;
/** Whether the Google Health introduction was opened in this run of the app. */
let mealsOpened = false;

/** The top of the conversation: the menu, his name with what he is doing, and his face. */
function Top({ onMenu }: { onMenu: () => void }) {
  const insets = useSafeAreaInsets();
  const reduce = useReducedMotion();
  const s = useEngine((x) => x);
  const asks = useAsks();
  const who = useChosenPersona();
  const typed = useDraft(MAIN).text;
  const working = s.busy.length > 0 || Object.keys(s.turns).length > 0;
  const now = useNow(working);
  const state = doing(s, typed.length > 0);
  const m = mood(state, asks.length, s.link, cause(s.hubWatch, Date.now()));
  const live = liveLine(s.busy, s.turns, now);
  const [width, setWidth] = useState(0);
  // Starting, nothing is known yet: no line rather than a guess in the attention colour.
  const line = s.link === "online" ? (working ? live : null) : s.link === "starting" ? null : m.headline;
  return (
    <View onLayout={(e) => setWidth(e.nativeEvent.layout.width)} style={{ paddingTop: insets.top, backgroundColor: color.bg }}>
      <View style={{ height: 56, flexDirection: "row", alignItems: "center", paddingHorizontal: space(1.5) }}>
        <View>
          <BarButton onPress={onMenu} label={S.menu.open}>
            <Menu ink={color.text} />
          </BarButton>
          {asks.length ? <View pointerEvents="none" style={{ position: "absolute", right: 3, top: 7, width: 9, height: 9, borderRadius: 4.5, backgroundColor: color.attention, borderWidth: 1.5, borderColor: color.bg }} /> : null}
        </View>
        <View style={{ flex: 1, minWidth: 0, paddingHorizontal: space(2) }}>
          <Text style={{ color: color.text, fontFamily: font.display, ...type.title, fontSize: 18, lineHeight: 22 }}>{S.persona.name[who ?? "diablo"]}</Text>
          {line ? (
            <Pressable
              disabled={s.link === "online"}
              onPress={() => void engine.reconnect()}
              accessibilityRole={s.link === "online" ? undefined : "button"}
              accessibilityLabel={s.link === "online" ? undefined : `${line} ${S.hubStatus.reconnect}`}
              hitSlop={8}
            >
              <Text numberOfLines={1} style={{ color: s.link === "online" ? color.dim : color.attention, fontFamily: font.body, ...type.small }}>
                {line}
              </Text>
            </Pressable>
          ) : null}
        </View>
        <BarButton onPress={() => router.push("/camera")} label={S.camera.open}>
          <Camera ink={color.text} />
        </BarButton>
        <EarsToggle />
        <View style={{ paddingHorizontal: space(2.5) }}>
          <Face mood={m} onPress={() => router.push("/memory")} />
        </View>
      </View>
      <WorkLine color={m.line} width={width} reduce={reduce} />
    </View>
  );
}

/** What waits above the field: an update or what the last one changed, Claude's sign-in, a pairing to confirm, and how many asks need you. */
function Notices() {
  const s = useEngine((x) => x);
  const asks = useAsks();
  const update = useUpdate();
  const changed = useWhatChanged();
  const assistLeft = useAssistLeft();
  const card = { marginHorizontal: space(3), marginBottom: space(2), padding: space(4), borderRadius: radius.card, backgroundColor: color.raised, gap: space(3) } as const;
  return (
    <View>
      {offered(update) ? (
        <View style={card}>
          <UpdateOffer u={update} later />
        </View>
      ) : changed.length ? (
        <View style={card}>
          <WhatChanged lines={changed} />
        </View>
      ) : null}
      {claudeOut(s.claude) ? (
        <View style={card}>
          <ClaudeNotice />
        </View>
      ) : null}
      {s.pairing.confirm ? (
        <View style={card}>
          <Text style={{ color: color.text, fontFamily: font.body, ...type.body }}>{S.pairing.ask(s.pairing.confirm.host)}</Text>
          <View style={{ flexDirection: "row", gap: space(3) }}>
            <Chip label={S.pairing.yes} strong onPress={() => void engine.confirmHost(true)} />
            <Chip label={S.pairing.no} onPress={() => void engine.confirmHost(false)} />
          </View>
        </View>
      ) : null}
      {s.pairing.working || (s.pairing.error && s.link !== "online") ? (
        <Text style={{ color: s.pairing.error ? color.attention : color.sub, fontFamily: font.body, ...type.body, marginHorizontal: space(5), marginBottom: space(2) }}>{s.pairing.error ?? S.pairing.working}</Text>
      ) : null}
      {asks.length || (assistLeft && s.link === "online") ? (
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(2), paddingHorizontal: space(3), paddingBottom: space(1) }}>
          {asks.length ? (
            <Pressable
              onPress={() => router.push("/needs")}
              accessibilityRole="button"
              style={({ pressed }) => ({ flexDirection: "row", alignItems: "center", gap: space(2), paddingHorizontal: space(3.5), height: 34, borderRadius: 17, backgroundColor: pressed ? color.press : color.raised, borderWidth: 1, borderColor: color.line })}
            >
              <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: color.attention }} />
              <Text style={{ color: color.text, fontFamily: font.body, fontWeight: "500", ...type.sub }}>{S.chat.needs(asks.length)}</Text>
            </Pressable>
          ) : null}
          {assistLeft && s.link === "online" ? (
            <Pressable
              onPress={() => router.push("/assistant")}
              accessibilityRole="button"
              style={({ pressed }) => ({ justifyContent: "center", paddingHorizontal: space(3.5), height: 34, borderRadius: 17, backgroundColor: pressed ? color.press : "transparent", borderWidth: 1, borderColor: color.line })}
            >
              <Text style={{ color: color.sub, fontFamily: font.body, fontWeight: "500", ...type.sub }}>{S.assist}</Text>
            </Pressable>
          ) : null}
        </View>
      ) : null}
    </View>
  );
}

/**
 * Home. On a phone it is the conversation, the way chat apps open: the menu opens the drawer with
 * every section, a swipe to the right does too. Split, the left half is the overview with the
 * asks answered in place and the sections as panels, and Talk sits on the right.
 */
export default function Home() {
  const split = useSplit();
  const link = useEngine((s) => s.link);
  const assistLeft = useAssistLeft();
  const [open, setOpen] = useState(false);
  const focused = useIsFocused();
  const onOpen = useCallback(() => setOpen(true), []);
  const onClose = useCallback(() => setOpen(false), []);
  // Split there is no drawer; a fold back to the phone starts with it shut.
  useEffect(() => {
    if (split) setOpen(false);
  }, [split]);

  // The welcome opens once, on the first launch; the assistant's introduction once, the first
  // time the hub knows this phone. Steps left for later keep a quiet chip above the field.
  useEffect(() => {
    if (welcomeChecked) return;
    welcomeChecked = true;
    void welcome.seen().then((seen) => {
      if (!seen) {
        introOpened = true;
        router.push("/welcome");
      }
    });
  }, []);
  useEffect(() => {
    if (link !== "online" || !assistLeft || introOpened || healthOpened) return;
    void assistIntro.seen().then((seen) => {
      // The link can come back online before the first push settles; the introduction opens once.
      if (seen || introOpened || healthOpened) return;
      introOpened = true;
      router.push("/assistant");
    });
  }, [link, assistLeft]);

  // Health Connect's introduction opens once by itself, on a later launch than the assistant's, so
  // the two never queue up. Skipped, Settings keeps the way back.
  useEffect(() => {
    if (link !== "online" || !health.available || introOpened || healthOpened) return;
    void Promise.all([assistIntro.seen(), healthIntro.seen(), health.status()]).then(([assistSeen, seen, st]) => {
      // Read the assistant's steps here, not from state, which may not have caught up yet.
      const a = assist.status();
      const assistPending = assist.available && !(a.mic && (a.wake || a.wakeChosen) && a.assistant && a.overlay);
      if (healthOpened || introOpened || seen || (assistPending && !assistSeen)) return;
      if (st.sdk === "missing" || st.kinds.length > 0 || st.location !== "none") return;
      healthOpened = true;
      router.push("/health");
    }).catch(() => undefined);
  }, [link]);

  // The trips introduction opens once by itself, after the assistant's and Health Connect's have
  // had their turn, so the three never queue up. Skipped, Settings keeps the way back.
  useEffect(() => {
    if (link !== "online" || !phone.available || introOpened || healthOpened || tripOpened) return;
    void Promise.all([assistIntro.seen(), healthIntro.seen(), tripIntro.seen(), health.status()]).then(([assistSeen, healthSeen, seen, st]) => {
      const a = assist.status();
      const assistPending = assist.available && !(a.mic && (a.wake || a.wakeChosen) && a.assistant && a.overlay);
      const healthPending = health.available && st.sdk !== "missing" && st.granted.length === 0;
      if (tripOpened || healthOpened || introOpened || seen || (assistPending && !assistSeen) || (healthPending && !healthSeen)) return;
      if (phone.tripStatus().access) return;
      tripOpened = true;
      router.push("/trip");
    }).catch(() => undefined);
  }, [link]);

  // Calls by name opens once by itself, only after every earlier introduction had its turn, so
  // none of them queue up. Skipped, Settings keeps the way back.
  useEffect(() => {
    if (link !== "online" || !phone.available || introOpened || healthOpened || tripOpened || callsOpened) return;
    void Promise.all([assistIntro.seen(), healthIntro.seen(), tripIntro.seen(), callsIntro.seen(), health.status()]).then(([assistSeen, healthSeen, tripSeen, seen, st]) => {
      const a = assist.status();
      const assistPending = assist.available && !(a.mic && (a.wake || a.wakeChosen) && a.assistant && a.overlay);
      const healthPending = health.available && st.sdk !== "missing" && st.granted.length === 0;
      const tripPending = !phone.tripStatus().access;
      if (callsOpened || tripOpened || healthOpened || introOpened || seen) return;
      if ((assistPending && !assistSeen) || (healthPending && !healthSeen) || (tripPending && !tripSeen)) return;
      if (phone.callStatus().contacts) return;
      callsOpened = true;
      router.push("/calls");
    }).catch(() => undefined);
  }, [link]);

  // Bedtime opens once by itself, last of all, for the same reason. Skipped, Settings keeps the way back.
  useEffect(() => {
    if (link !== "online" || !phone.available || introOpened || healthOpened || tripOpened || callsOpened || bedtimeOpened) return;
    void Promise.all([assistIntro.seen(), healthIntro.seen(), tripIntro.seen(), callsIntro.seen(), bedtimeIntro.seen(), health.status()]).then(([assistSeen, healthSeen, tripSeen, callsSeen, seen, st]) => {
      const a = assist.status();
      const assistPending = assist.available && !(a.mic && (a.wake || a.wakeChosen) && a.assistant && a.overlay);
      const healthPending = health.available && st.sdk !== "missing" && st.granted.length === 0;
      const tripPending = !phone.tripStatus().access;
      const callsPending = !phone.callStatus().contacts;
      if (bedtimeOpened || callsOpened || tripOpened || healthOpened || introOpened || seen) return;
      if ((assistPending && !assistSeen) || (healthPending && !healthSeen) || (tripPending && !tripSeen) || (callsPending && !callsSeen)) return;
      if (phone.usageAccess() && phone.tripStatus().access) return;
      bedtimeOpened = true;
      router.push("/bedtime");
    }).catch(() => undefined);
  }, [link]);

  // Google Health opens once by itself, on a launch where none of the others still waits for its turn.
  // Skipped, the Meals room keeps the way back.
  useEffect(() => {
    if (link !== "online" || !health.available || introOpened || mealsOpened) return;
    const others = [assistIntro, healthIntro, tripIntro, callsIntro, bedtimeIntro];
    void Promise.all([mealsIntro.seen(), health.status(), ...others.map((x) => x.seen())]).then(([seen, st, assistSeen, healthSeen, tripSeen, callsSeen, bedtimeSeen]) => {
      const a = assist.status();
      const trips = phone.tripStatus().access;
      const waits =
        (assist.available && !(a.mic && (a.wake || a.wakeChosen) && a.assistant && a.overlay) && !assistSeen) ||
        (st.kinds.length === 0 && st.location === "none" && !healthSeen) ||
        (phone.available && ((!trips && !tripSeen) || (!phone.callStatus().contacts && !callsSeen) || (!(phone.usageAccess() && trips) && !bedtimeSeen)));
      if (seen || waits || st.sdk !== "available" || (st.mealsWrite && st.mealsRead)) return;
      if (mealsOpened || bedtimeOpened || callsOpened || tripOpened || healthOpened || introOpened) return;
      mealsOpened = true;
      router.push("/mealsync");
    }).catch(() => undefined);
  }, [link]);

  const go = useCallback((href: string) => {
    setOpen(false);
    router.push(href as never);
  }, []);

  if (split) return <Overview variant="page" go={(href) => router.push(href as never)} />;
  return (
    <View style={{ flex: 1, backgroundColor: color.bg }}>
      <StatusBar style="light" />
      <Drawer open={open} onOpen={onOpen} onClose={onClose} drawer={<Overview variant="drawer" go={go} open={open} close={onClose} />}>
        <TalkPane band={false} open={focused} seeing={!open} header={<Top onMenu={onOpen} />} notices={<Notices />} />
      </Drawer>
    </View>
  );
}
