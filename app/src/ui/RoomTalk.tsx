import { type ComponentRef, useEffect, useId, useRef } from "react";
import { type NativeScrollEvent, type NativeSyntheticEvent, Pressable, ScrollView, Text, View, useWindowDimensions } from "react-native";
import Animated, { FadeIn, FadeOut, LinearTransition, useReducedMotion } from "react-native-reanimated";

import type { Shown } from "../engine/engine";
import { liveLine } from "../live";
import { known, type Persona } from "../persona";
import { S } from "../strings";
import { color, font, motion, radius, space, state, type } from "../tokens";
import { engine, useEngine } from "../useEngine";
import { useNow } from "../useNow";
import { Working } from "./Bubble";
import { Chevron } from "./Icon";
import { Markdown, RubyText } from "./Markdown";

const EMPTY: Shown[] = [];
/** How many of the room's lines the opened area holds. */
const KEPT = 12;
const END_NEAR = 60;

const who = (l: Shown): Persona => (l.meta?.persona === "milim" ? "milim" : "diablo");

/** The room's newest exchange: his last line and what came back after it. */
export function lastExchange(lines: Shown[]): { asked: Shown | null; answer: Shown | null } {
  let asked: Shown | null = null;
  let answer: Shown | null = null;
  for (let i = lines.length - 1; i >= 0 && !(asked && answer); i--) {
    const l = lines[i];
    if (l.role === "user" && !asked) asked = l;
    // His newest answer with words in it, even when a line of Marcus's after it failed to go.
    if (l.role === "assistant" && !answer && plain(l.text)) answer = l;
  }
  return { asked, answer };
}

/** A line's text as one plain run, markdown marks and line breaks gone. */
const plain = (text: string | undefined) => (text ?? "").replace(/[*_`#>]/g, "").replace(/\s+/g, " ").trim();

/**
 * Diablo's answers inside a room, above the room's own field: closed, his newest answer in two
 * lines, or what he is doing while he works; opened, the room's last lines to read back. It is
 * there only once the room has been talked in.
 */
export function RoomTalk({ section, open, seeing, share = 0.45, onOpen, onClose }: { section: string; open: boolean; seeing: boolean; share?: number; onOpen: () => void; onClose: () => void }) {
  const reduce = useReducedMotion();
  const lines = useEngine((s) => s.conversations[section] ?? EMPTY);
  const turn = useEngine((s) => s.turns[section] ?? null);
  const busy = useEngine((s) => s.busy);
  const turns = useEngine((s) => s.turns);
  const now = useNow(turn != null);
  const { height } = useWindowDimensions();
  const list = useRef<ComponentRef<typeof ScrollView>>(null);
  const { asked, answer } = lastExchange(lines);
  const working = turn != null || asked?.state === "queued";

  const pane = useId();
  const atEnd = useRef(true);
  const report = () => engine.look(pane, open && seeing ? { section, seeing, atEnd: atEnd.current, who: null } : null);
  useEffect(() => {
    if (open) atEnd.current = true;
    report();
  }, [section, open, seeing]);
  useEffect(() => () => engine.look(pane, null), [pane]);
  const onScroll = (e: NativeSyntheticEvent<NativeScrollEvent>) => {
    const { contentOffset, contentSize, layoutMeasurement } = e.nativeEvent;
    atEnd.current = contentSize.height - contentOffset.y - layoutMeasurement.height < END_NEAR;
    report();
  };

  useEffect(() => {
    if (open) requestAnimationFrame(() => list.current?.scrollToEnd({ animated: false }));
  }, [open, lines.length]);

  if (!lines.length && !working) return null;
  const doing = liveLine(busy, turns, now, section) ?? S.room.thinking;
  // While one works it is the one he wrote to; the last answer may be the other's.
  const at = (working && known(asked?.persona ?? null)) || (answer ? who(answer) : "diablo");
  const name = S.persona.name[at];
  const layout = reduce ? undefined : LinearTransition.duration(motion.glide);

  if (open) {
    const shown = lines.slice(-KEPT);
    return (
      <Animated.View layout={layout} entering={FadeIn.duration(motion.glide)} style={{ backgroundColor: color.raised, borderRadius: radius.card, overflow: "hidden" }}>
        <Pressable
          onPress={onClose}
          accessibilityRole="button"
          accessibilityLabel={S.room.close}
          style={({ pressed }) => ({ flexDirection: "row", alignItems: "center", gap: space(2), paddingHorizontal: space(4), paddingVertical: space(3), backgroundColor: pressed ? color.press : "transparent" })}
        >
          <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: working ? state.thinking : state.speaking }} />
          <Text style={{ flex: 1, color: color.sub, fontFamily: font.medium, ...type.sub }}>{S.room.here(name)}</Text>
          <View style={{ transform: [{ rotate: "90deg" }] }}>
            <Chevron ink={color.dim} />
          </View>
        </Pressable>
        <ScrollView ref={list} onScroll={onScroll} scrollEventThrottle={32} style={{ maxHeight: height * share }} contentContainerStyle={{ paddingHorizontal: space(4), paddingBottom: space(4), gap: space(3) }}>
          {shown.map((l) =>
            l.role === "user" ? (
              <View key={l.key} style={{ alignSelf: "flex-end", maxWidth: "86%", backgroundColor: color.mine, borderRadius: radius.bubble, paddingHorizontal: space(3.5), paddingVertical: space(2) }}>
                <RubyText style={{ color: color.mineInk, fontFamily: font.body, ...type.body }} text={l.text} />
              </View>
            ) : l.role === "assistant" && l.text.trim() ? (
              <View key={l.key}>
                <Markdown text={l.text} />
              </View>
            ) : null,
          )}
          {working ? <Working words={doing} /> : null}
        </ScrollView>
      </Animated.View>
    );
  }

  return (
    <Animated.View layout={layout} entering={FadeIn.duration(motion.glide)} exiting={FadeOut.duration(motion.glide)}>
      <Pressable
        onPress={onOpen}
        accessibilityRole="button"
        accessibilityLabel={S.room.open}
        style={({ pressed }) => ({ flexDirection: "row", alignItems: "flex-start", gap: space(3), paddingHorizontal: space(4), paddingVertical: space(3), borderRadius: radius.card, backgroundColor: pressed ? color.press : color.raised })}
      >
        <View style={{ marginTop: 7, width: 8, height: 8, borderRadius: 4, backgroundColor: working ? state.thinking : state.speaking }} />
        <View style={{ flex: 1, minWidth: 0 }}>
          {working ? (
            <Text numberOfLines={2} style={{ color: color.sub, fontFamily: font.body, ...type.body }}>{doing}</Text>
          ) : (
            <Text numberOfLines={2} style={{ color: color.text, fontFamily: font.body, ...type.body }}>
              <Text style={{ color: color.sub, fontFamily: font.medium }}>{name}  </Text>
              {plain(answer?.text)}
            </Text>
          )}
        </View>
        <View style={{ marginTop: 4, transform: [{ rotate: "-90deg" }] }}>
          <Chevron ink={color.dim} />
        </View>
      </Pressable>
    </Animated.View>
  );
}
