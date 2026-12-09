import { Fragment, memo, type ReactNode, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ComponentRef } from "react";
import { Image, type LayoutChangeEvent, Platform, type NativeScrollEvent, type NativeSyntheticEvent, Pressable, ScrollView, Text, View } from "react-native";
import { useReanimatedKeyboardAnimation } from "react-native-keyboard-controller";
import { Gesture, GestureDetector } from "react-native-gesture-handler";
import Animated, { FadeIn, FadeOut, type SharedValue, useAnimatedStyle, useReducedMotion, useSharedValue, withSpring } from "react-native-reanimated";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useAsks } from "../answers";
import { clock, dayLabel, dayStarts } from "../days";
import { doing } from "../engine/derive";
import { MAIN, type Shown } from "../engine/engine";
import { type Attached, type Block, NO_WORDS } from "../engine/wire";
import { face } from "../faces";
import { clearFocus, useFocus } from "../focus";
import { liveLine, receiptFor, stepsLine, turnSince } from "../live";
import { mood } from "../mood";
import { MoodBlock } from "../MoodBlock";
import { choosePersona, labels, only, type Persona, speakers, useChosenPersona } from "../persona";
import { S } from "../strings";
import { color, font, space, speaker, type } from "../tokens";
import { engine, useEngine } from "../useEngine";
import { useDraft } from "../useDraft";
import { useNow } from "../useNow";
import { Blocks, drawn } from "./Blocks";
import { bubble, His, Working } from "./Bubble";
import { Composer } from "./Composer";
import { ArrowDown } from "./Icon";
import { Sent } from "./Files";
import { drawsMail } from "../mail";
import { Markdown } from "./Markdown";
import { originOf } from "../origin";
import { BADGE_ROOM, OriginBadge, OriginScope } from "./Origin";
import { BlockSection } from "./section";

const EMPTY: Shown[] = [];
const PAGE = 40;
const FILL_PAGES = 3;
/** How long a line brought into view stays marked. */
const MARKED_MS = 4000;
/** The conversation stays a column a person can read, however wide the browser is. */
const COLUMN = 760;

/** How far a drag to the left moves the lines, which is the room their times show in. */
const TIMES = 52;

const small = { color: color.dim, fontFamily: font.body, ...type.small } as const;
const tabular = { fontVariant: ["tabular-nums"] } as const;

/** The line across the conversation above each day's first line. It holds still while the lines slide. */
function DayLine({ label, reveal }: { label: string; reveal: SharedValue<number> }) {
  const still = useAnimatedStyle(() => ({ transform: [{ translateX: reveal.value }] }));
  return (
    <Animated.View accessibilityRole="header" style={[{ flexDirection: "row", alignItems: "center", gap: space(3), marginTop: space(7), marginBottom: -space(2) }, still]}>
      <View style={{ flex: 1, height: 1, backgroundColor: color.line }} />
      <Text style={{ color: color.dim, fontFamily: font.medium, ...type.small }}>{label}</Text>
      <View style={{ flex: 1, height: 1, backgroundColor: color.line }} />
    </Animated.View>
  );
}

/**
 * A line, with a bar beside it while it is the one brought into view, and its place reported.
 * Its time waits just past the right edge, clipped, until a drag to the left slides it in.
 */
function Placed({ l, who, name, receipt, marked, joined, tail, onPlace }: { l: Shown; who: Persona | null; name: Persona | null; receipt: boolean; marked: boolean; joined: boolean; tail: boolean; onPlace: (id: number, y: number) => void }) {
  const id = l.id;
  return (
    <View style={{ marginTop: joined ? space(1.5) : space(6) }} onLayout={id == null ? undefined : (e: LayoutChangeEvent) => onPlace(id, e.nativeEvent.layout.y)}>
      {marked ? <View style={{ position: "absolute", left: -space(2.5), top: 0, bottom: 0, width: 3, borderRadius: 2, backgroundColor: color.sub }} /> : null}
      <Line l={l} who={who} name={name} receipt={receipt} tail={tail} />
      {l.ts ? (
        <View pointerEvents="none" importantForAccessibility="no-hide-descendants" style={{ position: "absolute", right: -TIMES, top: 0, bottom: 0, width: TIMES, alignItems: "flex-end", justifyContent: "center" }}>
          <Text style={{ ...small, ...tabular }}>{clock(l.ts)}</Text>
        </View>
      ) : null}
    </View>
  );
}

const Line = memo(function Line({ l, who, name, receipt, tail }: { l: Shown; who: Persona | null; name: Persona | null; receipt: boolean; tail: boolean }) {
  if (l.role === "user") {
    const failed = l.state === "failed";
    const waiting = l.state === "queued";
    const files = Array.isArray(l.meta?.attachments) ? (l.meta.attachments as Attached[]) : [];
    const said = files.length && l.text === NO_WORDS ? "" : l.text;
    const ink = failed ? color.text : color.mineInk;
    const came = failed ? null : originOf(l.meta);
    return (
      <View style={{ alignItems: "flex-end", gap: space(1) }}>
        <Pressable
          disabled={!failed}
          onPress={() => l.clientId && void engine.retry(l.clientId)}
          accessibilityRole={failed ? "button" : undefined}
          accessibilityLabel={failed ? `${said || files.map((f) => f.name).join(", ")}. ${S.retry}` : undefined}
          style={{ flexDirection: "row", alignItems: "center", justifyContent: "flex-end", gap: space(2), maxWidth: "84%" }}
        >
          {failed ? (
            <View style={{ width: 24, height: 24, borderRadius: 12, backgroundColor: color.attention, alignItems: "center", justifyContent: "center" }}>
              <Text style={{ color: color.attentionInk, fontFamily: font.heavy, ...type.body }}>!</Text>
            </View>
          ) : null}
          <View style={came ? { flexShrink: 1, paddingTop: BADGE_ROOM.top, paddingRight: BADGE_ROOM.right } : { flexShrink: 1 }}>
          <View
            style={[
              bubble(true, tail),
              { flexShrink: 1, gap: space(1.5), backgroundColor: failed ? "transparent" : color.mine, opacity: waiting ? 0.6 : 1 },
              failed ? { borderWidth: 2, borderColor: color.attention } : null,
            ]}
          >
            {files.length ? <Sent files={files} ink={ink} /> : null}
            {said ? (
              <Text selectable={!failed} style={{ color: ink, fontFamily: font.body, ...type.chat }}>
                {said}
              </Text>
            ) : null}
          </View>
          {came ? <OriginBadge origin={came} /> : null}
          </View>
        </Pressable>
        {receipt ? <Text style={small}>{S.receipt}</Text> : null}
      </View>
    );
  }
  if (l.role !== "assistant") return l.text.trim() ? <Text style={{ ...small, textAlign: "center" }}>{l.text}</Text> : null;
  const steps = stepsLine(l.meta);
  const objects = Array.isArray(l.meta?.objects) ? (l.meta.objects as Block[]) : [];
  const asked = objects.filter((b) => b?.kind === "question");
  const rest = drawn(objects.filter((b) => b?.kind !== "question"));
  // A mail card carries the whole mail; its plain line is for the notification and the history.
  const said = l.text.trim().length > 0 && !rest.some((b) => b.kind === "mail" && drawsMail(b));
  const did = steps ? <Text style={{ ...small, color: color.sub }}>{steps}</Text> : null;
  const stripe = speaker[who ?? "diablo"];
  return (
    <View style={{ gap: space(1.5), borderLeftWidth: 3, borderLeftColor: stripe, paddingLeft: space(3) }}>
      {name ? <Text style={{ color: stripe, fontFamily: font.medium, ...type.sub, letterSpacing: 0.2 }}>{S.persona.name[name]}</Text> : null}
      {said || rest.length ? (
        <His tail={tail && !asked.length} wide={rest.length > 0}>
          {did}
          {said ? <Markdown text={l.text} /> : null}
          {rest.length ? <Blocks blocks={rest} /> : null}
        </His>
      ) : (
        did
      )}
      {asked.length ? <Blocks blocks={asked} /> : null}
    </View>
  );
});

/**
 * The conversation with him: his replies in Markdown with their steps and blocks, asks inline,
 * and the input at the bottom riding on the keyboard. On a phone it is the Talk page under a
 * band; unfolded it is the right half, beside whatever is open on the left.
 */
export function TalkPane({ band, onBack, section = MAIN, placeholder = S.talk, header, notices }: { band: boolean; onBack?: () => void; section?: string; placeholder?: string; header?: ReactNode; notices?: ReactNode }) {
  const insets = useSafeAreaInsets();
  const s = useEngine((x) => x);
  const asks = useAsks();
  const typed = useDraft(section).text;
  const who = useChosenPersona();
  const [limit, setLimit] = useState(PAGE);
  // A new section is a new conversation: start again from its newest lines, at the end.
  const view = `${section}:${who ?? ""}`;
  const [shownFor, setShownFor] = useState(view);
  if (shownFor !== view) {
    setShownFor(view);
    setLimit(PAGE);
  }
  const loading = useRef(false);
  const scroll = useRef<ComponentRef<typeof ScrollView>>(null);
  const atEnd = useRef(true);
  const [away, setAway] = useState(false);
  const lastY = useRef(0);
  const lastSize = useRef(0);
  useLayoutEffect(() => {
    atEnd.current = true;
    lastY.current = 0;
  }, [section, who]);
  const places = useRef(new Map<number, number>());
  const seek = useRef<number | null>(null);
  const [marked, setMarked] = useState<number | null>(null);

  const all = s.conversations[section] ?? EMPTY;
  const lines = useMemo(() => only(all, who), [all, who]);
  const shown = lines.length > limit ? lines.slice(-limit) : lines;
  const names = labels(shown);
  const starts = useMemo(() => dayStarts(shown), [shown]);
  const by = speakers(shown);
  const shownLimit = useRef(limit);
  shownLimit.current = limit;

  // A line asked for from elsewhere, such as where a memory came from: fetch back until it is
  // held, show enough lines to hold it, scroll to it and mark it for a moment.
  const focus = useFocus();
  const wanted = focus && focus.section === section ? focus : null;
  useEffect(() => {
    if (!wanted) return;
    choosePersona(null);
    let live = true;
    void engine.reach(section, wanted.id).then((found) => {
      if (!live) return;
      clearFocus();
      if (!found) return;
      atEnd.current = false;
      const all = engine.getState().conversations[section] ?? EMPTY;
      const need = all.length - all.findIndex((l) => l.id === wanted.id) + 2;
      seek.current = wanted.id;
      setMarked(wanted.id);
      // Lines added above it move it, so a window that grows waits for its new place.
      if (need > shownLimit.current) setLimit((n) => Math.max(n, need));
      else if (places.current.has(wanted.id)) scrollTo(places.current.get(wanted.id)!);
    });
    return () => {
      live = false;
    };
  }, [wanted?.at, section]);

  const short = who != null && lines.length < PAGE;
  useEffect(() => {
    if (!short) return;
    let live = true;
    void (async () => {
      for (let n = 0; n < FILL_PAGES && live; n++) {
        if (!(await engine.older(section))) return;
        const held = only(engine.getState().conversations[section] ?? EMPTY, who);
        if (held.length >= PAGE) return;
      }
    })();
    return () => {
      live = false;
    };
  }, [short, who, section]);

  useEffect(() => {
    if (marked == null) return;
    const timer = setTimeout(() => setMarked(null), MARKED_MS);
    return () => clearTimeout(timer);
  }, [marked]);

  const scrollTo = (y: number) => {
    seek.current = null;
    atEnd.current = false;
    scroll.current?.scrollTo({ y: Math.max(0, slideTop.current + y - space(16)), animated: true });
  };

  const onPlace = useCallback((id: number, y: number) => {
    places.current.set(id, y);
    if (seek.current === id) scrollTo(y);
  }, []);
  // The phone can be told the new size before it has laid it out, and scrolls to the old end. So
  // ask again once it has.
  const settling = useRef<ReturnType<typeof setTimeout>[]>([]);
  useEffect(() => () => settling.current.forEach(clearTimeout), []);
  const toEnd = () => {
    settling.current.forEach(clearTimeout);
    const go = () => void (atEnd.current && scroll.current?.scrollToEnd({ animated: false }));
    go();
    settling.current = [32, 120].map((ms) => setTimeout(go, ms));
  };
  const working = s.busy.length > 0 || Object.keys(s.turns).length > 0;
  const now = useNow(working);
  const state = doing(s, typed.length > 0);
  const m = mood(state, asks.length, s.link);
  const since = turnSince(s.busy, s.turns, section);
  const receipt = receiptFor(shown, since);
  const live = liveLine(s.busy, s.turns, now, section);

  // A drag to the left slides every line over to show its time, iMessage style, and springs back on
  // letting go. It only starts sideways, so the vertical scroll stays the scroll view's own.
  const reveal = useSharedValue(0);
  const reduce = useReducedMotion();
  const swipe = useMemo(
    () =>
      Gesture.Pan()
        .enabled(Platform.OS !== "web")
        .activeOffsetX(-12)
        .failOffsetY([-10, 10])
        .onUpdate((e) => {
          const d = Math.max(0, -e.translationX);
          reveal.value = d <= TIMES ? d : TIMES + (d - TIMES) * 0.2;
        })
        .onFinalize(() => {
          reveal.value = reduce ? 0 : withSpring(0, { damping: 24, stiffness: 260, overshootClamping: true });
        }),
    [reveal, reduce],
  );
  const slide = useAnimatedStyle(() => ({ transform: [{ translateX: -reveal.value }] }));
  // The lines sit inside the slide, so their reported places are counted from its top.
  const slideTop = useRef(0);

  // The day lines are worked out on each render; one at midnight keeps Today from going stale.
  const [day, setDay] = useState(0);
  useEffect(() => {
    const d = new Date();
    const next = new Date(d.getFullYear(), d.getMonth(), d.getDate() + 1).getTime() - d.getTime() + 1000;
    const timer = setTimeout(() => setDay((n) => n + 1), next);
    return () => clearTimeout(timer);
  }, [day]);

  // Numbers only inside the worklets: they run on the UI thread, where a plain JS function such
  // as space() cannot be called.
  const keyboard = useReanimatedKeyboardAnimation();
  const pad = space(2.5);
  const inset = insets.bottom;
  const lift = useAnimatedStyle(() => ({ paddingBottom: -keyboard.height.value }));
  const bar = useAnimatedStyle(() => ({ paddingBottom: pad + inset * (1 - keyboard.progress.value) }));

  const onScroll = useCallback(
    (e: NativeSyntheticEvent<NativeScrollEvent>) => {
      const { contentOffset, contentSize, layoutMeasurement } = e.nativeEvent;
      // Only scrolling up leaves the end: a line that landed, or the working bubble that went
      // and let the view slip back, does not. Those change what there is to scroll.
      const y = contentOffset.y;
      const size = contentSize.height - layoutMeasurement.height;
      const still = Math.abs(size - lastSize.current) < 1;
      const end = y >= size - space(10);
      const up = still && y < lastY.current - 1;
      lastSize.current = size;
      if (end) atEnd.current = true;
      else if (up) atEnd.current = false;
      setAway(!atEnd.current && size - y > space(60));
      if (end || up || !still || y > lastY.current) lastY.current = y;
      if (contentOffset.y > space(50) || loading.current || contentSize.height <= layoutMeasurement.height) return;
      if (lines.length > limit) return setLimit((n) => n + PAGE);
      loading.current = true;
      void engine.older(section).then((more) => {
        loading.current = false;
        if (more) setLimit((n) => n + PAGE);
      });
    },
    [lines.length, limit, section],
  );

  return (
    <Animated.View style={[{ flex: 1, backgroundColor: color.bg }, lift]}>
      <OriginScope>
      {header ??
        (band ? (
          <MoodBlock band mood={m} label={since == null ? (live ?? S.state[state]) : S.state[state]} inset={insets.top} onBack={onBack} backLabel={S.backToDen} />
        ) : (
          <View style={{ height: insets.top }} />
        ))}
      <GestureDetector gesture={swipe}>
      <View style={{ flex: 1 }} collapsable={false}>
      <ScrollView
        ref={scroll}
        style={{ flex: 1 }}
        contentContainerStyle={{ paddingHorizontal: space(5), paddingTop: 0, paddingBottom: space(4), flexGrow: 1, justifyContent: "flex-end", width: "100%", maxWidth: COLUMN, alignSelf: "center", overflow: "hidden" }}
        keyboardShouldPersistTaps="handled"
        scrollEventThrottle={32}
        maintainVisibleContentPosition={{ minIndexForVisible: 0 }}
        onScroll={onScroll}
        // New lines and a shrinking view (the keyboard, a fold) keep the newest line in view, but
        // only while he is at the end: reading back up is never pulled down.
        onContentSizeChange={toEnd}
        onLayout={toEnd}
      >
        <BlockSection.Provider value={section}>
        <Animated.View style={slide} onLayout={(e: LayoutChangeEvent) => (slideTop.current = e.nativeEvent.layout.y)}>
        {shown.map((l, i) => (
          <Fragment key={l.key}>
            {starts[i] ? <DayLine label={dayLabel(l.ts, now)} reveal={reveal} /> : null}
            <Placed
              l={l}
              who={by[i]}
              name={names[i]}
              receipt={l.key === receipt}
              marked={l.id != null && l.id === marked}
              joined={i > 0 && !starts[i] && shown[i - 1].role === l.role}
              tail={shown[i + 1]?.role !== l.role || !!starts[i + 1]}
              onPlace={onPlace}
            />
          </Fragment>
        ))}
        </Animated.View>
        </BlockSection.Provider>
        {since != null && live ? (
          <View style={{ marginTop: space(6) }}>
            <Working words={live} />
          </View>
        ) : s.ready && !shown.length ? (
          <View style={{ marginVertical: "auto", alignItems: "center", gap: space(5) }}>
            <Image source={face(m.face)} style={{ width: 96, height: 96, tintColor: color.hisLine }} accessibilityIgnoresInvertColors />
            <Text style={{ color: color.text, fontFamily: font.display, ...type.head, textAlign: "center" }}>{S.chat.greeting}</Text>
          </View>
        ) : null}
      </ScrollView>
      </View>
      </GestureDetector>
      {away ? (
        <Animated.View entering={FadeIn.duration(160)} exiting={FadeOut.duration(120)} style={{ alignItems: "center", marginTop: -space(14), height: space(14), justifyContent: "center" }} pointerEvents="box-none">
          <Pressable
            onPress={() => {
              atEnd.current = true;
              setAway(false);
              scroll.current?.scrollToEnd({ animated: true });
            }}
            accessibilityRole="button"
            accessibilityLabel={S.chat.latest}
            style={({ pressed }) => ({ width: 40, height: 40, borderRadius: 20, alignItems: "center", justifyContent: "center", backgroundColor: pressed ? color.press : color.raised, borderWidth: 1, borderColor: color.line })}
          >
            <ArrowDown ink={color.text} />
          </Pressable>
        </Animated.View>
      ) : null}
      {notices}
      <Animated.View style={[{ paddingHorizontal: space(3), paddingTop: space(2), width: "100%", maxWidth: COLUMN, alignSelf: "center" }, bar]}>
        <Composer section={section} placeholder={placeholder} onSent={() => (atEnd.current = true)} />
      </Animated.View>
      </OriginScope>
    </Animated.View>
  );
}
