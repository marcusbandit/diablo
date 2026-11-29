import { memo, useCallback, useEffect, useRef, useState, type ComponentRef } from "react";
import { type LayoutChangeEvent, type NativeScrollEvent, type NativeSyntheticEvent, Pressable, ScrollView, Text, TextInput, View } from "react-native";
import { useReanimatedKeyboardAnimation } from "react-native-keyboard-controller";
import Animated, { useAnimatedStyle } from "react-native-reanimated";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useAsks } from "../answers";
import { doing } from "../engine/derive";
import { MAIN, type Shown } from "../engine/engine";
import type { Block } from "../engine/wire";
import { clearFocus, useFocus } from "../focus";
import { liveLine, receiptFor, stepsLine, turnSince } from "../live";
import { mood } from "../mood";
import { MoodBlock } from "../MoodBlock";
import { S } from "../strings";
import { color, font, radius, space, type } from "../tokens";
import { engine, useEngine } from "../useEngine";
import { useNow } from "../useNow";
import { Blocks } from "./Blocks";
import { Markdown } from "./Markdown";

const EMPTY: Shown[] = [];
const PAGE = 40;
/** How long a line brought into view stays marked. */
const MARKED_MS = 4000;

const small = { color: color.dim, fontFamily: font.medium, ...type.small } as const;

/** A line, with a bar beside it while it is the one brought into view, and its place reported. */
function Placed({ l, receipt, marked, onPlace }: { l: Shown; receipt: boolean; marked: boolean; onPlace: (id: number, y: number) => void }) {
  const id = l.id;
  return (
    <View onLayout={id == null ? undefined : (e: LayoutChangeEvent) => onPlace(id, e.nativeEvent.layout.y)}>
      {marked ? <View style={{ position: "absolute", left: -space(2.5), top: 0, bottom: 0, width: 3, borderRadius: 2, backgroundColor: color.sub }} /> : null}
      <Line l={l} receipt={receipt} />
    </View>
  );
}

const Line = memo(function Line({ l, receipt }: { l: Shown; receipt: boolean }) {
  if (l.role === "user") {
    const failed = l.state === "failed";
    return (
      <View style={{ alignItems: "flex-end", gap: space(1) }}>
        <Pressable
          disabled={!failed}
          onPress={() => l.clientId && void engine.retry(l.clientId)}
          accessibilityLabel={failed ? `${l.text}. ${S.retry}` : undefined}
          style={{ maxWidth: "84%" }}
        >
          <Text
            selectable={!failed}
            style={{
              textAlign: "right",
              color: failed ? color.attention : color.sub,
              opacity: l.state === "queued" || l.state === "sending" ? 0.55 : 1,
              fontFamily: font.medium,
              ...type.body,
            }}
          >
            {l.text}
          </Text>
        </Pressable>
        {receipt ? <Text style={small}>{S.receipt}</Text> : null}
      </View>
    );
  }
  if (l.role !== "assistant") return l.text.trim() ? <Text style={{ ...small, textAlign: "center" }}>{l.text}</Text> : null;
  const steps = stepsLine(l.meta);
  const objects = Array.isArray(l.meta?.objects) ? (l.meta.objects as Block[]) : [];
  return (
    <View style={{ gap: space(1.5), paddingRight: space(2) }}>
      {steps ? <Text style={small}>{steps}</Text> : null}
      {l.text.trim() ? <Markdown text={l.text} /> : null}
      {objects.length ? <Blocks blocks={objects} /> : null}
    </View>
  );
});

/**
 * The conversation with him: his replies in Markdown with their steps and blocks, asks inline,
 * and the input at the bottom riding on the keyboard. On a phone it is the Talk page under a
 * band; unfolded it is the right half, beside whatever is open on the left.
 */
export function TalkPane({ band, onBack, section = MAIN, placeholder = S.talk }: { band: boolean; onBack?: () => void; section?: string; placeholder?: string }) {
  const insets = useSafeAreaInsets();
  const s = useEngine((x) => x);
  const asks = useAsks();
  const [draft, setDraft] = useState("");
  const [limit, setLimit] = useState(PAGE);
  // A new section is a new conversation: start again from its newest lines, at the end.
  const [shownFor, setShownFor] = useState(section);
  if (shownFor !== section) {
    setShownFor(section);
    setLimit(PAGE);
  }
  const loading = useRef(false);
  const scroll = useRef<ComponentRef<typeof ScrollView>>(null);
  const atEnd = useRef(true);
  const places = useRef(new Map<number, number>());
  const seek = useRef<number | null>(null);
  const [marked, setMarked] = useState<number | null>(null);

  const lines = s.conversations[section] ?? EMPTY;
  const shown = lines.length > limit ? lines.slice(-limit) : lines;
  const shownLimit = useRef(limit);
  shownLimit.current = limit;

  // A line asked for from elsewhere, such as where a memory came from: fetch back until it is
  // held, show enough lines to hold it, scroll to it and mark it for a moment.
  const focus = useFocus();
  const wanted = focus && focus.section === section ? focus : null;
  useEffect(() => {
    if (!wanted) return;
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

  useEffect(() => {
    if (marked == null) return;
    const timer = setTimeout(() => setMarked(null), MARKED_MS);
    return () => clearTimeout(timer);
  }, [marked]);

  const scrollTo = (y: number) => {
    seek.current = null;
    atEnd.current = false;
    scroll.current?.scrollTo({ y: Math.max(0, y - space(16)), animated: true });
  };

  const onPlace = useCallback((id: number, y: number) => {
    places.current.set(id, y);
    if (seek.current === id) scrollTo(y);
  }, []);
  const working = s.busy.length > 0 || Object.keys(s.turns).length > 0;
  const now = useNow(working);
  const state = doing(s, draft.length > 0);
  const m = mood(state, asks.length, s.link);
  const receipt = receiptFor(shown, turnSince(s.busy, s.turns, section));

  // Numbers only inside the worklets: they run on the UI thread, where a plain JS function such
  // as space() cannot be called.
  const keyboard = useReanimatedKeyboardAnimation();
  const pad = space(3.5);
  const inset = insets.bottom;
  const lift = useAnimatedStyle(() => ({ paddingBottom: -keyboard.height.value }));
  const bar = useAnimatedStyle(() => ({ paddingBottom: pad + inset * (1 - keyboard.progress.value) }));

  const onScroll = useCallback(
    (e: NativeSyntheticEvent<NativeScrollEvent>) => {
      const { contentOffset, contentSize, layoutMeasurement } = e.nativeEvent;
      atEnd.current = contentOffset.y + layoutMeasurement.height >= contentSize.height - space(10);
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

  const send = () => {
    const text = draft;
    setDraft("");
    atEnd.current = true;
    void engine.send(text, section);
  };

  return (
    <Animated.View style={[{ flex: 1, backgroundColor: color.bg }, lift]}>
      {band ? (
        <MoodBlock band mood={m} label={liveLine(s.busy, s.turns, now, section) ?? S.state[state]} inset={insets.top} onBack={onBack} backLabel={S.backToDen} />
      ) : (
        <View style={{ height: insets.top }} />
      )}
      <ScrollView
        ref={scroll}
        style={{ flex: 1 }}
        contentContainerStyle={{ padding: space(3.5), paddingTop: space(4), gap: space(4), flexGrow: 1, justifyContent: "flex-end" }}
        keyboardShouldPersistTaps="handled"
        scrollEventThrottle={32}
        maintainVisibleContentPosition={{ minIndexForVisible: 0 }}
        onScroll={onScroll}
        // New lines and a shrinking view (the keyboard, a fold) keep the newest line in view, but
        // only while he is at the end: reading back up is never pulled down.
        onContentSizeChange={() => atEnd.current && scroll.current?.scrollToEnd({ animated: false })}
        onLayout={() => atEnd.current && scroll.current?.scrollToEnd({ animated: false })}
      >
        {shown.map((l) => (
          <Placed key={l.key} l={l} receipt={l.key === receipt} marked={l.id != null && l.id === marked} onPlace={onPlace} />
        ))}
      </ScrollView>
      <Animated.View style={[{ paddingHorizontal: space(3.5), paddingTop: space(2) }, bar]}>
        <TextInput
          value={draft}
          onChangeText={setDraft}
          onSubmitEditing={send}
          submitBehavior="submit"
          returnKeyType="send"
          placeholder={placeholder}
          placeholderTextColor={color.dim}
          accessibilityLabel={placeholder}
          multiline={false}
          style={{ backgroundColor: color.raised, borderRadius: radius.field, paddingHorizontal: space(3), paddingVertical: space(2.5), color: color.text, fontFamily: font.regular, ...type.body }}
        />
      </Animated.View>
    </Animated.View>
  );
}
