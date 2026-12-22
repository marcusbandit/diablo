import { router } from "expo-router";
import { Fragment, memo, type ReactNode, useCallback, useContext, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type ComponentRef } from "react";
import { BackHandler, Image, type LayoutChangeEvent, Platform, type NativeScrollEvent, type NativeSyntheticEvent, Pressable, ScrollView, Text, View } from "react-native";
import * as Clipboard from "expo-clipboard";
import { Gesture, GestureDetector } from "react-native-gesture-handler";
import Animated, { FadeIn, FadeOut, runOnJS, type SharedValue, useAnimatedStyle, useReducedMotion, useSharedValue, withSpring } from "react-native-reanimated";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useAsks } from "../answers";
import { drawnWords, dropped, voiceName, written } from "../cues";
import { clock } from "../days";
import { doing } from "../engine/derive";
import { MAIN, type Shown } from "../engine/engine";
import { type Block, type Leaving, NO_WORDS } from "../engine/wire";
import { face } from "../faces";
import { clearFocus, focusLine, useFocus } from "../focus";
import { arrange, dayTitle, firstUnread, headTime, type Sender } from "../groups";
import { liveLine, receiptFor, stepsLine, turnSince } from "../live";
import { mood } from "../mood";
import { MoodBlock } from "../MoodBlock";
import { choosePersona, only, type Persona, speakers, useChosenPersona } from "../persona";
import { linkOf, linkTo } from "../replies";
import { S } from "../strings";
import { color, font, radius, space, speaker, tone, type } from "../tokens";
import { useAgent } from "../useAgent";
import { engine, useEngine } from "../useEngine";
import { drafts, useDraft } from "../useDraft";
import { useNow } from "../useNow";
import { useVoiceCues } from "../useVoiceCues";
import { Blocks, drawn } from "./Blocks";
import { bubble, Ghost, His, Waiting, Working } from "./Bubble";
import { Composer } from "./Composer";
import { MenuLayer, useDock } from "./Dock";
import { ArrowDown, Back } from "./Icon";
import { Sent } from "./Files";
import { LiveStrip } from "./Talking";
import { drawsMail } from "../mail";
import { Markdown, RubyText, Selectable } from "./Markdown";
import { Quote } from "./Quote";
import { originOf } from "../origin";
import { BADGE_ROOM, OriginBadge, OriginScope } from "./Origin";
import { BlockSection } from "./section";
import { cause } from "../engine/hubload";

const EMPTY: Shown[] = [];
const openLive = (href: string) => router.push(href as never);
const PAGE = 40;
const FILL_PAGES = 3;
/** How long a line brought into view stays marked. */
const MARKED_MS = 4000;
/** The conversation stays a column a person can read, however wide the browser is. */
const COLUMN = 760;

/** The conversation's side margin. A time waits just past it, so none of it shows until a drag. */
const SIDE = space(5);
/** A time's width until the real one is measured. */
const TIME_W = 40;

/** A drag to the right this far lets go into a reply; it follows the finger a little past it, then resists. */
const REPLY_AT = 56;
const REPLY_MAX = 72;
const HOLD_MS = 350;
/** In a browser a mouse drag selects text, and the line's menu is a long press away; on a phone the long press is the menu's. */
const WEB_SELECTS = Platform.OS === "web";
const MENU_W = 176;
const MENU_ROW = 48;

/** A long press on a line opens this, where the finger is: the line, and where it was pressed in the window. */
type Held = { l: Shown; who: Persona | null; x: number; y: number };

const small = { color: color.dim, fontFamily: font.body, ...type.small } as const;
const tabular = { fontVariant: ["tabular-nums"] } as const;

function Divider({ day, unread, reveal }: { day: string | null; unread: boolean; reveal: SharedValue<number> }) {
  const still = useAnimatedStyle(() => ({ transform: [{ translateX: reveal.value }] }));
  const tint = unread ? tone.fail : color.line;
  return (
    <Animated.View
      accessible
      accessibilityRole="header"
      accessibilityLabel={[day, unread ? S.days.unread : null].filter(Boolean).join(", ")}
      style={[{ flexDirection: "row", alignItems: "center", marginTop: space(6), marginBottom: -space(2) }, still]}
    >
      <View style={{ flex: 1, height: 1, backgroundColor: tint }} />
      {day ? <Text style={{ color: unread ? tone.fail : color.dim, fontFamily: font.medium, ...type.small, marginHorizontal: space(3) }}>{day}</Text> : null}
      {day ? <View style={{ flex: 1, height: 1, backgroundColor: tint }} /> : null}
      {unread ? (
        <View style={{ backgroundColor: tone.fail, borderRadius: 4, paddingHorizontal: space(1.5) }}>
          <Text style={{ color: tone.ink, fontFamily: font.medium, ...type.small }}>{S.days.unread}</Text>
        </View>
      ) : null}
    </Animated.View>
  );
}

function Head({ sender, time }: { sender: Sender; time: string }) {
  const him = sender === "diablo" || sender === "milim";
  return (
    <Text style={{ ...small, ...tabular, alignSelf: "stretch", textAlign: him ? "left" : "right" }}>
      <Text style={{ color: him ? speaker[sender] : color.sub, fontFamily: font.medium, ...type.sub, letterSpacing: 0.2 }}>{him ? S.persona.name[sender] : S.reply.you}</Text>
      {`  ${time}`}
    </Text>
  );
}

/**
 * A line, with a bar beside it while it is the one brought into view, and its place reported.
 * Its time waits past the right margin, clipped whole, until a drag to the left slides it in.
 */
function Placed({ l, who, sender, head, receipt, marked, joined, tail, onPlace, onReply, onHold }: { l: Shown; who: Persona | null; sender: Sender; head: string | null; receipt: boolean; marked: boolean; joined: boolean; tail: boolean; onPlace: (id: number, y: number) => void; onReply: (l: Shown, who: Persona | null) => void; onHold: (held: Held) => void }) {
  const id = l.id;
  // A drag to the right pulls the line over and lets go into a reply; a long press opens its menu.
  const pull = useSharedValue(0);
  const reduce = useReducedMotion();
  // One the hub does not have yet can be copied or taken back, but not replied to.
  const waits = l.role === "user" && (l.state === "queued" || l.state === "failed");
  const replyable = id != null && (l.role === "user" || l.role === "assistant");
  const gesture = useMemo(() => {
    const reply = () => onReply(l, who);
    const hold = (x: number, y: number) => onHold({ l, who, x, y });
    const drag = Gesture.Pan()
      .enabled(replyable && Platform.OS !== "web")
      .activeOffsetX(12)
      .failOffsetY([-10, 10])
      .onUpdate((e) => {
        const d = Math.max(0, e.translationX);
        pull.value = d <= REPLY_MAX ? d : REPLY_MAX + (d - REPLY_MAX) * 0.2;
      })
      .onEnd((_e, success) => {
        if (success && pull.value >= REPLY_AT) runOnJS(reply)();
      })
      .onFinalize(() => {
        pull.value = reduce ? 0 : withSpring(0, { damping: 24, stiffness: 260, overshootClamping: true });
      });
    const press = Gesture.LongPress()
      .enabled(replyable || waits)
      .minDuration(HOLD_MS)
      .onStart((e) => {
        runOnJS(hold)(e.absoluteX, e.absoluteY);
      });
    return Gesture.Race(drag, press);
  }, [l, who, replyable, waits, onReply, onHold, pull, reduce]);
  const slid = useAnimatedStyle(() => ({ transform: [{ translateX: pull.value }] }));
  const hint = useAnimatedStyle(() => {
    const t = Math.min(1, pull.value / REPLY_AT);
    return { opacity: t, transform: [{ scale: 0.6 + 0.4 * t }] };
  });
  return (
    <View style={{ marginTop: joined ? space(1.5) : space(6) }} onLayout={id == null ? undefined : (e: LayoutChangeEvent) => onPlace(id, e.nativeEvent.layout.y)}>
      {marked ? <View style={{ position: "absolute", left: -space(2.5), top: 0, bottom: 0, width: 3, borderRadius: 2, backgroundColor: color.sub }} /> : null}
      {replyable ? (
        <Animated.View pointerEvents="none" importantForAccessibility="no-hide-descendants" style={[{ position: "absolute", left: 0, top: 0, bottom: 0, justifyContent: "center" }, hint]}>
          <View style={{ width: 32, height: 32, borderRadius: 16, backgroundColor: color.raised, alignItems: "center", justifyContent: "center" }}>
            <Back ink={color.sub} />
          </View>
        </Animated.View>
      ) : null}
      <GestureDetector gesture={gesture}>
        <Animated.View style={slid} collapsable={false}>
          <Line l={l} who={who} sender={sender} head={head} receipt={receipt} tail={tail} />
        </Animated.View>
      </GestureDetector>
      {l.ts ? (
        <View pointerEvents="none" importantForAccessibility="no-hide-descendants" style={{ position: "absolute", left: "100%", marginLeft: SIDE, top: 0, bottom: 0, justifyContent: "center" }}>
          <Text style={{ ...small, ...tabular }}>{clock(l.ts)}</Text>
        </View>
      ) : null}
    </View>
  );
}

const Line = memo(function Line({ l, who, sender, head, receipt, tail }: { l: Shown; who: Persona | null; sender: Sender; head: string | null; receipt: boolean; tail: boolean }) {
  const section = useContext(BlockSection);
  const cues = useVoiceCues();
  const link = useEngine((s) => (l.state === "queued" ? s.link : null));
  if (l.role === "user") {
    const failed = l.state === "failed";
    const ghost = l.state === "queued" || l.state === "sending";
    const files = Array.isArray(l.meta?.attachments) ? (l.meta.attachments as Leaving[]) : [];
    const said = files.length && l.text === NO_WORDS ? "" : l.text;
    const ink = failed ? color.text : color.mineInk;
    const quoted = linkOf(l.meta);
    const came = failed ? null : originOf(l.meta);
    return (
      <View style={{ alignItems: "flex-end", gap: space(1) }}>
        {head != null ? <Head sender={sender} time={head} /> : null}
        <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "flex-end", gap: space(2), maxWidth: "84%" }}>
          {failed ? (
            <View style={{ width: 24, height: 24, borderRadius: 12, backgroundColor: color.attention, alignItems: "center", justifyContent: "center" }}>
              <Text style={{ color: color.attentionInk, fontFamily: font.heavy, ...type.body }}>!</Text>
            </View>
          ) : null}
          <View style={came || l.state === "live" ? { flexShrink: 1, paddingTop: BADGE_ROOM.top, paddingRight: BADGE_ROOM.right } : { flexShrink: 1 }}>
          <Ghost
            on={ghost}
            style={[
              bubble(true, tail),
              { flexShrink: 1, gap: space(1.5), backgroundColor: failed ? "transparent" : color.mine },
              failed ? { borderWidth: 2, borderColor: color.attention } : null,
            ]}
          >
            {quoted ? <Quote link={quoted} ink={ink} onPress={() => focusLine(section, quoted.id)} /> : null}
            {files.length ? <Sent files={files} ink={ink} still={failed} /> : null}
            {said ? (
              <RubyText selectable={WEB_SELECTS && !failed} style={{ color: ink, fontFamily: font.body, ...type.chat }} text={said} />
            ) : null}
          </Ghost>
          {came ? <OriginBadge origin={came} /> : null}
          </View>
        </View>
        {l.clientId && (failed || l.state === "queued") ? (
          <Waiting
            failed={failed}
            since={l.ts}
            why={failed ? (l.error === S.outbox.fileGone ? l.error : S.outbox.notSent) : link === "offline" || l.held ? S.outbox.waiting : S.outbox.queued}
            onAgain={() => void engine.retry(l.clientId!)}
            onRemove={() => void engine.discard(l.clientId!)}
          />
        ) : null}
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
  const voice = cues && said ? [voiceName(l.voice), dropped(l) ? S.voiceCues.dropped : ""].filter(Boolean).join(" · ") : "";
  return (
    <View style={{ gap: space(1.5), borderLeftWidth: 3, borderLeftColor: stripe, paddingLeft: space(3) }}>
      {head != null ? <Head sender={sender} time={head} /> : null}
      {said || rest.length ? (
        <His tail={tail && !asked.length} wide={rest.length > 0}>
          {did}
          {said ? <Markdown text={drawnWords(l, cues)} /> : null}
          {rest.length ? <Blocks blocks={rest} /> : null}
        </His>
      ) : (
        did
      )}
      {voice ? <Text style={small}>{voice}</Text> : null}
      {asked.length ? <Blocks blocks={asked} /> : null}
    </View>
  );
});

/**
 * What a long press on a line offers, by the finger and inside this pane, so on a split screen it
 * never crosses the fold: above the finger when there is room, else below.
 */
function LineMenu({ held, size, top, onReply, onClose }: { held: Held & { ox: number; oy: number }; size: { w: number; h: number }; top: number; onReply: (l: Shown, who: Persona | null) => void; onClose: () => void }) {
  const cues = useVoiceCues();
  const words = held.l.text.trim() && held.l.text !== NO_WORDS ? written(held.l, cues) : "";
  const waits = held.l.id == null ? held.l.clientId : null;
  const items: { label: string; run: () => void }[] = waits ? [] : [{ label: S.reply.reply, run: () => onReply(held.l, held.who) }];
  if (words) items.push({ label: S.reply.copy, run: () => void Clipboard.setStringAsync(words).catch(() => undefined) });
  if (waits && held.l.state === "failed") items.push({ label: S.outbox.tryAgain, run: () => void engine.retry(waits) });
  if (waits) items.push({ label: S.outbox.remove, run: () => void engine.discard(waits) });
  const tall = items.length * MENU_ROW + space(2);
  const x = held.x - held.ox;
  const y = held.y - held.oy;
  const left = Math.max(space(2), Math.min(x - MENU_W / 2, size.w - MENU_W - space(2)));
  const above = y - tall - space(3);
  const place = above >= top + space(2) ? above : Math.min(y + space(3), size.h - tall - space(2));
  return (
    <View style={{ position: "absolute", left: 0, top: 0, right: 0, bottom: 0 }}>
      <Pressable onPress={onClose} accessibilityRole="button" accessibilityLabel={S.menu.close} style={{ position: "absolute", left: 0, top: 0, right: 0, bottom: 0 }} />
      <Animated.View
        entering={FadeIn.duration(120)}
        accessibilityRole="menu"
        style={{ position: "absolute", left, top: place, width: MENU_W, paddingVertical: space(1), borderRadius: radius.field, backgroundColor: color.raised, borderWidth: 1, borderColor: color.line, elevation: 8, shadowColor: "#000", shadowOpacity: 0.4, shadowRadius: 16, shadowOffset: { width: 0, height: 6 } }}
      >
        {items.map((item) => (
          <Pressable
            key={item.label}
            onPress={() => {
              onClose();
              item.run();
            }}
            accessibilityRole="menuitem"
            style={({ pressed }) => ({ height: MENU_ROW, justifyContent: "center", paddingHorizontal: space(4), backgroundColor: pressed ? color.press : "transparent" })}
          >
            <Text style={{ color: color.text, fontFamily: font.body, ...type.body }}>{item.label}</Text>
          </Pressable>
        ))}
      </Animated.View>
    </View>
  );
}

/**
 * The conversation with him: his replies in Markdown with their steps and blocks, asks inline,
 * and the input at the bottom riding on the keyboard. On a phone it is the Talk page under a
 * band; unfolded it is the right half, beside whatever is open on the left.
 */
export function TalkPane({ band, onBack, section = MAIN, placeholder, header, notices, open = true, seeing = true, composer = true }: { band: boolean; open?: boolean; composer?: boolean; seeing?: boolean; onBack?: () => void; section?: string; placeholder?: string; header?: ReactNode; notices?: ReactNode }) {
  const insets = useSafeAreaInsets();
  const s = useEngine((x) => x);
  const asks = useAsks();
  const typed = useDraft(section).text;
  const who = useChosenPersona();
  const agent = useAgent();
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
  const pane = useId();
  const focus = useFocus();
  const wanted = focus && focus.section === section ? focus : null;
  const report = useRef(() => undefined as void);
  report.current = () => engine.look(pane, open ? { section, seeing, atEnd: atEnd.current && !wanted, who } : null);
  const setEnd = useCallback((end: boolean) => {
    atEnd.current = end;
    report.current();
  }, []);
  const lastY = useRef(0);
  const lastSize = useRef(0);
  useLayoutEffect(() => {
    atEnd.current = true;
    lastY.current = 0;
  }, [section, who]);
  useEffect(() => report.current(), [section, who, open, seeing, wanted]);
  useEffect(() => () => engine.look(pane, null), [pane]);
  const places = useRef(new Map<number, number>());

  // A reply starts from a drag on a line or from its menu, and waits in the draft above the field.
  const onReply = useCallback((l: Shown, by: Persona | null) => drafts.replyTo(section, linkTo(l, by)), [section]);
  const frame = useRef<ComponentRef<typeof View>>(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  const [held, setHeld] = useState<(Held & { ox: number; oy: number }) | null>(null);
  const onHold = useCallback((h: Held) => {
    if (!frame.current) return setHeld({ ...h, ox: 0, oy: 0 });
    frame.current.measureInWindow((ox: number, oy: number) => setHeld({ ...h, ox, oy }));
  }, []);
  useEffect(() => setHeld(null), [section, who]);
  useEffect(() => {
    if (!held || Platform.OS === "web") return;
    const sub = BackHandler.addEventListener("hardwareBackPress", () => {
      setHeld(null);
      return true;
    });
    return () => sub.remove();
  }, [held]);
  const seek = useRef<number | null>(null);
  const [marked, setMarked] = useState<number | null>(null);

  const all = s.conversations[section] ?? EMPTY;
  const lines = useMemo(() => only(all, who), [all, who]);
  const shown = lines.length > limit ? lines.slice(-limit) : lines;
  const line = s.unread[section] ?? null;
  const filtered = useRef<{ view: string; line: number | null; key: string | null; seen: number }>({ view: "", line: null, key: null, seen: 0 });
  const filteredKey = useMemo(() => {
    const held = filtered.current.view === view && filtered.current.line === line ? filtered.current : { view, line, key: null, seen: 0 };
    const key = held.key ?? (line == null ? null : (lines[firstUnread(lines, Math.max(line, held.seen + 1)) ?? -1]?.key ?? null));
    const fresh = held !== filtered.current;
    const watched = !fresh && held.key == null && atEnd.current;
    filtered.current = { view, line, key: watched ? null : key, seen: watched ? (lines.findLast((l) => l.id != null)?.id ?? 0) : held.seen };
    return filtered.current.key;
  }, [view, line, lines]);
  const rows = useMemo(() => {
    const at = who == null ? firstUnread(lines, line) : lines.findIndex((l) => l.key === filteredKey);
    return arrange(lines, at);
  }, [lines, line, who, filteredKey]);
  const before = lines.length - shown.length;
  const by = speakers(shown);
  const shownLimit = useRef(limit);
  shownLimit.current = limit;

  // A line asked for from elsewhere, such as where a memory came from: fetch back until it is
  // held, show enough lines to hold it, scroll to it and mark it for a moment.
  useEffect(() => {
    if (!wanted) return;
    choosePersona(null);
    let live = true;
    void engine.reach(section, wanted.id).then((found) => {
      if (!live) return;
      if (found) setEnd(false);
      clearFocus();
      if (!found) return;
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
    setEnd(false);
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
  const m = mood(state, asks.length, s.link, cause(s.hubWatch, Date.now()));
  const since = turnSince(s.busy, s.turns, section);
  // Only the hub's own clock tells whether a turn began before his line came.
  const receipt = receiptFor(shown, turnSince(s.busy, {}, section));
  const live = liveLine(s.busy, s.turns, now, section);

  // A drag to the left slides every line over to show its time, iMessage style, and springs back on
  // letting go. It only starts sideways, so the vertical scroll stays the scroll view's own.
  // The lines move the margin plus a time's measured width, so a time ends where the lines did.
  const reveal = useSharedValue(0);
  const room = useSharedValue(SIDE + TIME_W);
  const reduce = useReducedMotion();
  const swipe = useMemo(
    () =>
      Gesture.Pan()
        .enabled(Platform.OS !== "web")
        .activeOffsetX(-12)
        .failOffsetY([-10, 10])
        .onUpdate((e) => {
          const d = Math.max(0, -e.translationX);
          const most = room.value;
          reveal.value = d <= most ? d : most + (d - most) * 0.2;
        })
        .onFinalize(() => {
          reveal.value = reduce ? 0 : withSpring(0, { damping: 24, stiffness: 260, overshootClamping: true });
        }),
    [reveal, room, reduce],
  );
  const slide = useAnimatedStyle(() => ({ transform: [{ translateX: -reveal.value }] }));
  // The lines sit inside the slide, so their reported places are counted from its top.
  const slideTop = useRef(0);

  const [day, setDay] = useState(0);
  useEffect(() => {
    const d = new Date();
    const next = new Date(d.getFullYear(), d.getMonth(), d.getDate() + 1).getTime() - d.getTime() + 1000;
    const timer = setTimeout(() => setDay((n) => n + 1), next);
    return () => clearTimeout(timer);
  }, [day]);

  const dock = useDock(space(2.5));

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
      if (end) setEnd(true);
      else if (up) setEnd(false);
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
    <Animated.View ref={frame} onLayout={(e: LayoutChangeEvent) => setSize({ w: e.nativeEvent.layout.width, h: e.nativeEvent.layout.height })} style={[{ flex: 1, backgroundColor: color.bg }, dock.lift]}>
      <MenuLayer dock={dock} side={space(3)} column={COLUMN}>
      <OriginScope>
      {header ??
        (band ? (
          <MoodBlock band mood={m} label={since == null ? (live ?? S.state[state]) : S.state[state]} inset={insets.top} onBack={onBack} backLabel={S.backToDen} />
        ) : (
          <View style={{ height: insets.top }} />
        ))}
      <LiveStrip go={openLive} />
      <GestureDetector gesture={swipe}>
      <View style={{ flex: 1 }} collapsable={false}>
      <ScrollView
        ref={scroll}
        style={{ flex: 1 }}
        contentContainerStyle={{ paddingHorizontal: SIDE, paddingTop: 0, paddingBottom: space(4), flexGrow: 1, justifyContent: "flex-end", width: "100%", maxWidth: COLUMN, alignSelf: "center", overflow: "hidden" }}
        keyboardShouldPersistTaps="handled"
        // Android closes its keyboard with back, an iPhone only by scrolling.
        keyboardDismissMode={Platform.OS === "ios" ? "on-drag" : "none"}
        scrollEventThrottle={32}
        maintainVisibleContentPosition={{ minIndexForVisible: 0 }}
        onScroll={onScroll}
        // New lines and a shrinking view (the keyboard, a fold) keep the newest line in view, but
        // only while he is at the end: reading back up is never pulled down.
        onContentSizeChange={toEnd}
        onLayout={toEnd}
      >
        <BlockSection.Provider value={section}>
        <Selectable.Provider value={WEB_SELECTS}>
        <Animated.View style={slide} onLayout={(e: LayoutChangeEvent) => (slideTop.current = e.nativeEvent.layout.y)}>
        {shown.map((l, i) => {
          const row = rows[before + i];
          return (
            <Fragment key={l.key}>
              {row.day != null || row.unread ? <Divider day={row.day == null ? null : dayTitle(row.day)} unread={row.unread} reveal={reveal} /> : null}
              <Placed
                l={l}
                who={by[i]}
                sender={row.sender}
                head={row.head ? headTime(l.ts, now) : null}
                receipt={l.key === receipt}
                marked={l.id != null && l.id === marked}
                joined={!row.head && i > 0 && row.sender === rows[before + i - 1].sender}
                tail={row.last}
                onPlace={onPlace}
                onReply={onReply}
                onHold={onHold}
              />
            </Fragment>
          );
        })}
        </Animated.View>
        </Selectable.Provider>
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
      <View pointerEvents="none" aria-hidden importantForAccessibility="no-hide-descendants" style={{ position: "absolute", left: 0, top: 0, opacity: 0 }}>
        <Text onLayout={(e: LayoutChangeEvent) => (room.value = SIDE + Math.ceil(e.nativeEvent.layout.width))} style={{ ...small, ...tabular }}>
          {clock(0).replace(/\d/g, "0")}
        </Text>
      </View>
      </View>
      </GestureDetector>
      {away ? (
        <Animated.View entering={FadeIn.duration(160)} exiting={FadeOut.duration(120)} style={{ alignItems: "center", marginTop: -space(14), height: space(14), justifyContent: "center" }} pointerEvents="box-none">
          <Pressable
            onPress={() => {
              setEnd(true);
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
      {composer ? (
        <Animated.View style={[{ paddingHorizontal: space(3), paddingTop: space(2), width: "100%", maxWidth: COLUMN, alignSelf: "center" }, dock.bar]}>
          <Composer section={section} placeholder={placeholder ?? (agent ? S.talkTo(S.persona.name[agent]) : S.talk)} onSent={() => setEnd(true)} />
        </Animated.View>
      ) : (
        <View style={{ height: insets.bottom + space(3) }} />
      )}
      </OriginScope>
      </MenuLayer>
      {held ? <LineMenu held={held} size={size} top={insets.top} onReply={onReply} onClose={() => setHeld(null)} /> : null}
    </Animated.View>
  );
}
