import { router } from "expo-router";
import { Fragment, type ReactNode, useEffect, useMemo, useState } from "react";
import { AppState, Pressable, ScrollView, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { assist } from "../../modules/diablo-assist";
import { useAsks, useTasks } from "../answers";
import { doing } from "../engine/derive";
import { MAIN } from "../engine/engine";
import { focusLine } from "../focus";
import { countdown, nextLeg, shopping, upcoming } from "../glance";
import { liveLine } from "../live";
import { mood } from "../mood";
import { cause } from "../engine/hubload";
import { useChosenPersona } from "../persona";
import { BarButton, Face } from "../MoodBlock";
import { S } from "../strings";
import { board, boardLine, stack } from "../tasks";
import { color, font, learned, radius, space, type } from "../tokens";
import { engine, useEngine } from "../useEngine";
import { costText, stillToday } from "../usage";
import { useGlance } from "../useGlance";
import { glanceOf } from "../practiceWords";
import { usePracticeLanguage, usePracticeWords } from "../usePracticeWords";
import { useNow } from "../useNow";
import { useUpdate } from "../useUpdate";
import { useWhatChanged } from "../useWhatChanged";
import { AskRow, Chip } from "./Ask";
import { claudeOut, ClaudeNotice } from "./Claude";
import { GroceriesPanel, RemindersPanel, TripPanel, UsagePanel, WorkPanel } from "./Glance";
import { EarsToggle } from "./Ears";
import { Alert, Basket, Bell, Book, Briefcase, Calendar, Camera, Cutlery, Dumbbell, Meter, Plane, Power, Sliders, Torii } from "./Icon";
import { PersonaSwitch } from "./PersonaSwitch";
import { LiveStrip } from "./Talking";
import { offered, UpdateOffer, WhatChanged } from "./Update";

const tabular = { fontVariant: ["tabular-nums"] } as const;
const ASKS_SHOWN = 3;
const TWO_COLUMNS = 640;

type Glyph = (p: { ink: string }) => ReactNode;

/** One line of the drawer: a section's icon and name, and what it holds right now on the right. */
function Row({ icon: Icon, label, value, onPress, strong, inks }: { icon: Glyph; label: string; value?: string | null; onPress: () => void; strong?: boolean; inks?: { text: string; ink: string }[] }) {
  const said = inks?.length ? inks.map((p) => p.text).join(S.glance.practice.sep) : value;
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={said ? `${label}, ${said}` : label}
      style={({ pressed }) => ({ minHeight: 50, flexDirection: "row", alignItems: "center", gap: space(4), paddingHorizontal: space(4), borderRadius: radius.field, backgroundColor: pressed ? color.press : "transparent" })}
    >
      <View style={{ flexShrink: 0 }}>
        <Icon ink={strong ? color.attention : color.sub} />
      </View>
      <Text numberOfLines={1} style={{ flexGrow: 1, flexShrink: 0, color: color.text, fontFamily: font.body, fontWeight: "500", ...type.row }}>
        {label}
      </Text>
      {inks?.length ? (
        <Text numberOfLines={1} style={{ flexShrink: 1, minWidth: 0, color: color.dim, fontFamily: font.body, ...type.sub, ...tabular }}>
          {inks.map((p, i) => (
            <Text key={i}>
              {i ? S.glance.practice.sep : ""}
              <Text style={{ color: p.ink }}>{p.text}</Text>
            </Text>
          ))}
        </Text>
      ) : value ? (
        <Text numberOfLines={1} style={{ flexShrink: 1, minWidth: 0, color: strong ? color.attention : color.dim, fontFamily: font.body, ...type.sub, ...tabular }}>
          {value}
        </Text>
      ) : null}
    </Pressable>
  );
}

/** The hairline between two groups of sections. */
function Rule() {
  return <View style={{ height: 1, backgroundColor: color.line, marginHorizontal: space(4), marginVertical: space(2) }} />;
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
  const learning = glanceOf(usePracticeWords());
  const practiceName = usePracticeLanguage()?.name || S.rooms.practice;
  const practiceInks = learning
    ? [...(learning.red ? [{ text: S.glance.practice.red(learning.red), ink: learned.red }] : []), ...(learning.yellow ? [{ text: S.glance.practice.yellow(learning.yellow), ink: learned.yellow }] : [])]
    : undefined;
  const update = useUpdate();
  const assistLeft = useAssistLeft();
  const who = useChosenPersona();
  const working = s.busy.length > 0 || Object.keys(s.turns).length > 0;
  // The drawer stays mounted while shut: its clock runs only while it shows.
  const now = useNow(variant === "page" || working || open, 30_000);
  const state = doing(s, false);
  const spent = stillToday(glance.usage, now)?.total;
  const m = mood(state, asks.length, s.link, cause(s.hubWatch, Date.now()));
  const cards = useTasks();
  const tasks = useMemo(() => stack(cards, now), [cards, now]);
  const live = working ? liveLine(s.busy, s.turns, now) : null;
  const [width, setWidth] = useState(0);
  const page = variant === "page";
  const changed = useWhatChanged();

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
        {page ? (
          <>
            <BarButton onPress={() => go("/camera")} label={S.camera.open}>
              <Camera ink={color.text} />
            </BarButton>
            <EarsToggle />
          </>
        ) : null}
      </View>
      <PersonaSwitch />
    </View>
  );

  const rows = (
    <View>
      {page ? null : (
        <>
          {asks.length ? <Row icon={Alert} label={S.needs.title} value={String(asks.length)} strong onPress={() => go("/needs")} /> : null}
          <Row icon={Bell} label={S.glance.reminders} value={soon ? (soon[0] ? S.glance.in(countdown(soon[0].due, now)) : S.glance.noReminders) : null} onPress={() => go("/reminders")} />
          <Row icon={Briefcase} label={S.glance.work} value={boardLine(board(cards, now))} onPress={() => go("/work")} />
          {leg ? <Row icon={Plane} label={S.glance.trip} value={`${leg.leg.from.code} ${leg.leg.to.code}`} onPress={openTrip} /> : null}
          <Row icon={Meter} label={S.rooms.usage} value={spent && spent.cost !== null ? S.usage.today(costText(spent.cost, spent.state)) : null} onPress={() => go("/usage")} />
          <Rule />
          <Row icon={Basket} label={S.glance.groceries} value={shop ? (shop.count ? `${shop.count} ${S.glance.toBuy}` : S.glance.nothingToBuy) : null} onPress={() => go("/groceries")} />
        </>
      )}
      <Row icon={Cutlery} label={S.rooms.meals} onPress={() => go("/meals")} />
      <Row icon={Dumbbell} label={S.rooms.workout} onPress={() => go("/workout")} />
      <Row icon={Torii} label={practiceName} inks={practiceInks} onPress={() => go("/practice")} />
      <Row icon={Calendar} label={S.rooms.calendar} onPress={() => go("/calendar")} />
    </View>
  );

  const footer = (
    <View>
      <Rule />
      <Row icon={Book} label={S.memory.title} onPress={() => go("/memory")} />
      {page && assistLeft && s.link === "online" ? <Row icon={Power} label={S.assist} onPress={() => go("/assistant")} /> : null}
      <Row icon={Sliders} label={S.settings.title} onPress={() => go("/settings")} />
    </View>
  );

  if (!page) {
    return (
      <View style={{ flex: 1, paddingTop: insets.top, paddingBottom: insets.bottom }}>
        {header}
        <LiveStrip go={go} />
        <ScrollView style={{ flex: 1 }} contentContainerStyle={{ paddingHorizontal: space(2), paddingBottom: space(2) }}>{rows}</ScrollView>
        <View style={{ paddingHorizontal: space(2), paddingBottom: space(2) }}>{footer}</View>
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
        {offered(update) || changed.length ? (
          <View style={{ padding: space(4), borderRadius: radius.card, backgroundColor: color.raised }}>
            {offered(update) ? <UpdateOffer u={update} later /> : <WhatChanged lines={changed} />}
          </View>
        ) : null}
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
            <UsagePanel u={stillToday(glance.usage, now)} />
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
