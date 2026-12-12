import { router } from "expo-router";
import { Fragment, type ReactNode, useEffect, useMemo, useState } from "react";
import { AppState, Platform, Pressable, ScrollView, Switch, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { assist } from "../../modules/diablo-assist";
import { useAsks } from "../answers";
import { doing } from "../engine/derive";
import { MAIN } from "../engine/engine";
import { focusLine } from "../focus";
import { countdown, nextLeg, shopping, upcoming } from "../glance";
import { liveLine } from "../live";
import { mood } from "../mood";
import { cause } from "../engine/hubload";
import { useChosenPersona } from "../persona";
import { Face } from "../MoodBlock";
import { S } from "../strings";
import { stack, stackLine } from "../tasks";
import { color, font, radius, space, state as hue, type } from "../tokens";
import { engine, useEngine } from "../useEngine";
import { useGlance } from "../useGlance";
import { useNow } from "../useNow";
import { useUpdate } from "../useUpdate";
import { showVoiceCues, useVoiceCues } from "../useVoiceCues";
import { AskRow, Chip } from "./Ask";
import { claudeOut, ClaudeNotice } from "./Claude";
import { GroceriesPanel, RemindersPanel, TripPanel, WorkPanel } from "./Glance";
import { EarsToggle } from "./Ears";
import { Chevron } from "./Icon";
import { PersonaSwitch } from "./PersonaSwitch";
import { offered, UpdateOffer } from "./Update";

const tabular = { fontVariant: ["tabular-nums"] } as const;
// Only the browser's switch knows this one; without it the thumb is teal there.
const WEB_THUMB = Platform.OS === "web" ? { activeThumbColor: color.text } : null;
const ASKS_SHOWN = 3;
const TWO_COLUMNS = 640;

/** One line of the drawer: a section's name, what it holds right now on the right, and a chevron. */
export function Row({ label, value, onPress, strong, last }: { label: string; value?: string | null; onPress: () => void; strong?: boolean; last?: ReactNode }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={value ? `${label}, ${value}` : label}
      style={({ pressed }) => ({ minHeight: 52, flexDirection: "row", alignItems: "center", gap: space(3), paddingHorizontal: space(4), borderRadius: radius.field, backgroundColor: pressed ? color.press : "transparent" })}
    >
      {strong ? <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: color.attention }} /> : null}
      <Text numberOfLines={1} style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.body, fontWeight: "500", ...type.row }}>
        {label}
      </Text>
      {value ? (
        <Text numberOfLines={1} style={{ flexShrink: 1, color: strong ? color.attention : color.dim, fontFamily: font.body, ...type.sub, ...tabular }}>
          {value}
        </Text>
      ) : null}
      {last ?? <Chevron ink={color.dim} />}
    </Pressable>
  );
}

function Heading({ children }: { children: string }) {
  return <Text style={{ color: color.dim, fontFamily: font.body, fontWeight: "500", ...type.small, letterSpacing: 0.4, paddingHorizontal: space(4), paddingTop: space(4), paddingBottom: space(1) }}>{children}</Text>;
}

/** Whether the assistant still has steps left, read again on every return to the front. */
export function useAssistLeft(): boolean {
  const [left, setLeft] = useState(false);
  useEffect(() => {
    if (!assist.available) return;
    const check = () => {
      const st = assist.status();
      setLeft(!(st.mic && (st.wake || st.wakeChosen) && st.assistant && st.overlay));
    };
    check();
    const sub = AppState.addEventListener("change", (x) => x === "active" && check());
    return () => sub.remove();
  }, []);
  return left;
}

/**
 * Everything beside the conversation, in one column: who he is and what he is doing, what needs
 * you, each section with what it holds right now, and Settings. On a phone it is the drawer; split,
 * it is the left half, with the asks answered in place and the sections as panels.
 */
export function Overview({ variant, go, open = false, close }: { variant: "drawer" | "page"; go: (href: string) => void; open?: boolean; close?: () => void }) {
  const insets = useSafeAreaInsets();
  const s = useEngine((x) => x);
  const asks = useAsks();
  const glance = useGlance();
  const update = useUpdate();
  const assistLeft = useAssistLeft();
  const who = useChosenPersona();
  const working = s.busy.length > 0 || Object.keys(s.turns).length > 0;
  // The drawer stays mounted while shut: its clock runs only while it shows.
  const now = useNow(variant === "page" || working || open, 30_000);
  const state = doing(s, false);
  const m = mood(state, asks.length, s.link, cause(s.hubWatch, Date.now()));
  const tasks = useMemo(() => stack(s.tasks, now), [s.tasks, now]);
  const live = working ? liveLine(s.busy, s.turns, now) : null;
  const [width, setWidth] = useState(0);
  const page = variant === "page";
  const cues = useVoiceCues();

  const soon = glance.reminders ? upcoming(glance.reminders, now) : null;
  const shop = glance.groceries ? shopping(glance.groceries) : null;
  const leg = nextLeg(glance.trip);
  // The trip's message in its conversation: home's own when it is the main one, else Talk on top.
  const openTrip = () => {
    const trip = glance.trip;
    if (!trip) return;
    const section = trip.section || MAIN;
    focusLine(section, trip.message);
    if (section === MAIN && close) close();
    else go("/talk");
  };

  const header = (
    <View style={{ gap: space(3), paddingHorizontal: space(4), paddingTop: space(3), paddingBottom: space(2) }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space(3) }}>
        <Face mood={m} onPress={() => go("/memory")} size={36} />
        <View style={{ flex: 1, minWidth: 0 }}>
          <Text style={{ color: color.text, fontFamily: font.display, ...type.title }}>{S.persona.name[who ?? "diablo"]}</Text>
          <Text numberOfLines={1} style={{ color: s.link === "online" || s.link === "starting" ? color.dim : color.attention, fontFamily: font.body, ...type.sub }}>
            {s.link === "online" || s.link === "starting" ? (live ?? S.state[state]) : m.headline}
          </Text>
        </View>
        {page ? <EarsToggle /> : null}
      </View>
      <PersonaSwitch />
      <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: space(3), minHeight: 40 }}>
        <Text style={{ color: color.text, fontFamily: font.body, ...type.body }}>{S.voiceCues.title}</Text>
        <Switch value={cues} onValueChange={showVoiceCues} trackColor={{ false: color.press, true: hue.listening }} thumbColor={cues ? color.text : color.sub} accessibilityLabel={S.voiceCues.title} {...WEB_THUMB} />
      </View>
    </View>
  );

  const rows = (
    <View style={{ gap: space(0.5) }}>
      {asks.length && !page ? <Row label={S.needs.title} value={S.chat.needs(asks.length)} strong onPress={() => go("/needs")} /> : null}
      <Heading>{S.drawer.today}</Heading>
      {page ? null : (
        <>
          <Row label={S.glance.work} value={stackLine(tasks)} onPress={() => go("/work")} />
          <Row label={S.glance.reminders} value={soon ? (soon[0] ? S.glance.in(countdown(soon[0].due, now)) : S.glance.noReminders) : null} onPress={() => go("/reminders")} />
          <Row label={S.glance.groceries} value={shop ? (shop.count ? `${shop.count} ${S.glance.toBuy}` : S.glance.nothingToBuy) : null} onPress={() => go("/groceries")} />
        </>
      )}
      <Row label={S.rooms.calendar} onPress={() => go("/calendar")} />
      <Row label={S.rooms.workout} onPress={() => go("/workout")} />
      <Row label={S.rooms.meals} onPress={() => go("/meals")} />
      <Row label={S.rooms.taste} onPress={() => go("/taste")} />
      <Row label={S.rooms.practice} onPress={() => go("/practice")} />
      <Row label={S.rooms.camera} onPress={() => go("/camera")} />
      {leg && !page ? <Row label={S.glance.trip} value={`${leg.leg.from.code} ${leg.leg.to.code}`} onPress={openTrip} /> : null}
      <Row label={S.memory.title} onPress={() => go("/memory")} />
    </View>
  );

  const footer = (
    <View style={{ gap: space(2), paddingTop: space(2) }}>
      {offered(update) ? (
        <View style={{ marginHorizontal: space(2), padding: space(4), borderRadius: radius.card, backgroundColor: color.raised }}>
          <UpdateOffer u={update} later />
        </View>
      ) : null}
      {assistLeft && s.link === "online" ? <Row label={S.assist} onPress={() => go("/assistant")} /> : null}
      <Row label={S.settings.title} onPress={() => go("/settings")} />
    </View>
  );

  if (!page) {
    return (
      <View style={{ flex: 1, paddingTop: insets.top, paddingBottom: insets.bottom }}>
        {header}
        <ScrollView style={{ flex: 1 }} contentContainerStyle={{ paddingHorizontal: space(2), paddingBottom: space(3), flexGrow: 1 }}>
          {rows}
          <View style={{ marginTop: "auto" }}>{footer}</View>
        </ScrollView>
      </View>
    );
  }

  const shownAsks = asks.slice(0, ASKS_SHOWN);
  const more = asks.length - shownAsks.length;
  const wide = width >= TWO_COLUMNS;
  return (
    <View style={{ flex: 1, backgroundColor: color.surface, paddingTop: insets.top }}>
      {header}
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: space(4), paddingTop: space(2), paddingBottom: space(4) + insets.bottom, gap: space(4) }}>
        {claudeOut(s.claude) ? <ClaudeNotice /> : null}
        {s.pairing.confirm ? (
          <View style={{ gap: space(2) }}>
            <Text style={{ color: color.text, fontFamily: font.body, ...type.body }}>{S.pairing.ask(s.pairing.confirm.host)}</Text>
            <View style={{ flexDirection: "row", gap: space(3) }}>
              <Chip label={S.pairing.yes} strong onPress={() => void engine.confirmHost(true)} />
              <Chip label={S.pairing.no} onPress={() => void engine.confirmHost(false)} />
            </View>
          </View>
        ) : null}
        {shownAsks.length ? (
          <View style={{ backgroundColor: color.raised, borderRadius: radius.card, padding: space(4), gap: space(4) }}>
            {shownAsks.map((a, i) => (
              <Fragment key={a.key}>
                {i ? <View style={{ height: 1, backgroundColor: color.line }} /> : null}
                <AskRow ask={a} />
              </Fragment>
            ))}
            {more > 0 ? (
              <Pressable onPress={() => go("/needs")} accessibilityRole="button">
                <Text style={{ color: color.attention, fontFamily: font.body, fontWeight: "500", ...type.body }}>{S.needs.more(more)}</Text>
              </Pressable>
            ) : null}
          </View>
        ) : null}
        <View onLayout={(e) => setWidth(e.nativeEvent.layout.width)} style={{ flexDirection: wide ? "row" : "column", alignItems: wide ? "flex-start" : "stretch", gap: space(3) }}>
          <View style={{ flex: wide ? 1 : undefined, minWidth: 0, gap: space(3) }}>
            <View style={{ flexDirection: "row", alignItems: "stretch", gap: space(3) }}>
              <RemindersPanel rows={glance.reminders} />
              <GroceriesPanel g={glance.groceries} />
            </View>
            <WorkPanel stack={tasks} />
          </View>
          {glance.trip ? (
            <View style={{ flex: wide ? 1 : undefined, minWidth: 0 }}>
              <TripPanel trip={glance.trip} split />
            </View>
          ) : null}
        </View>
        <View style={{ marginHorizontal: -space(2) }}>
          {rows}
          {footer}
        </View>
      </ScrollView>
    </View>
  );
}
