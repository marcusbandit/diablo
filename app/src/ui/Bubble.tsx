import { type ReactNode, useEffect, useState } from "react";
import { Pressable, type StyleProp, Text, View, type ViewStyle } from "react-native";
import Animated, { Easing, FadeIn, cancelAnimation, useAnimatedStyle, useReducedMotion, useSharedValue, withDelay, withRepeat, withTiming } from "react-native-reanimated";

import type { Work } from "../engine/turns";
import { stepWords } from "../live";
import { S } from "../strings";
import { color, font, motion, radius, space, type } from "../tokens";

/** The shape every bubble shares: `tail` is the corner that points at whoever said it. */
export function bubble(mine: boolean, tail: boolean): ViewStyle {
  return {
    alignSelf: mine ? "flex-end" : "flex-start",
    borderRadius: radius.bubble,
    paddingHorizontal: space(4),
    paddingVertical: space(2.5),
  };
}

/** A bubble that is faded while the hub does not have it, and fills in once it does. */
export function Ghost({ on, style, children }: { on: boolean; style: StyleProp<ViewStyle>; children: ReactNode }) {
  const reduce = useReducedMotion();
  const solid = useSharedValue(on ? 0 : 1);
  useEffect(() => {
    const to = on ? 0 : 1;
    solid.value = reduce ? to : withTiming(to, { duration: motion.glide });
  }, [on, reduce, solid]);
  const fade = useAnimatedStyle(() => ({ opacity: GHOST + solid.value * (1 - GHOST) }));
  return <Animated.View style={[style, fade]}>{children}</Animated.View>;
}

const GHOST = 0.5;
/** A line that goes at once never says it waits. */
const QUIET_MS = 900;

function Small({ label, onPress }: { label: string; onPress: () => void }) {
  return (
    <Pressable onPress={onPress} accessibilityRole="button" hitSlop={{ top: space(3), bottom: space(3), left: space(2), right: space(2) }} style={({ pressed }) => ({ opacity: pressed ? 0.6 : 1 })}>
      <Text style={{ color: color.text, fontFamily: font.heavy, ...type.small }}>{label}</Text>
    </Pressable>
  );
}

/** Why a line of his is not with the hub, and what he can do about it. */
export function Waiting({ why, failed, since, onAgain, onRemove }: { why: string; failed: boolean; since: number; onAgain: () => void; onRemove: () => void }) {
  const left = () => Math.max(0, since * 1000 + QUIET_MS - Date.now());
  const [shown, setShown] = useState(failed || left() === 0);
  useEffect(() => {
    if (shown) return;
    const timer = setTimeout(() => setShown(true), left());
    return () => clearTimeout(timer);
  }, [shown]);
  if (!shown && !failed) return null;
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", justifyContent: "flex-end", alignItems: "center", columnGap: space(4), paddingVertical: space(1) }}>
      <Text accessibilityLiveRegion="polite" style={{ color: failed ? color.attention : color.sub, fontFamily: font.body, ...type.small }}>
        {why}
      </Text>
      {failed ? <Small label={S.outbox.tryAgain} onPress={onAgain} /> : null}
      <Small label={S.outbox.remove} onPress={onRemove} />
    </View>
  );
}

/** Something he said. `wide` when it holds more than words, which need the room. */
export function His({ children }: { tail: boolean; wide: boolean; children: ReactNode }) {
  return <View style={{ alignSelf: "stretch", gap: space(3) }}>{children}</View>;
}

function Dot({ at }: { at: number }) {
  const reduce = useReducedMotion();
  const up = useSharedValue(0);
  useEffect(() => {
    cancelAnimation(up);
    if (reduce) return;
    up.value = withDelay(at * (motion.dot / 3), withRepeat(withTiming(1, { duration: motion.dot, easing: Easing.inOut(Easing.quad) }), -1, true));
    return () => cancelAnimation(up);
  }, [at, reduce, up]);
  const style = useAnimatedStyle(() => ({ opacity: 0.45 + up.value * 0.55, transform: [{ translateY: 2 - up.value * 4 }] }));
  return <Animated.View style={[{ width: 8, height: 8, borderRadius: 4, backgroundColor: color.sub }, style]} />;
}

/** What he is doing right now, as a bubble at the end of the conversation. It is there only while he works. */
export function Working({ words }: { words: string }) {
  return (
    <Animated.View entering={FadeIn.duration(motion.glide)} style={{ flexDirection: "row", alignItems: "center", gap: space(3), paddingVertical: space(1) }}>
      <View style={{ flexDirection: "row", gap: space(1.25) }}>
        <Dot at={0} />
        <Dot at={1} />
        <Dot at={2} />
      </View>
      <Text numberOfLines={2} style={{ flexShrink: 1, color: color.sub, fontFamily: font.body, ...type.body }}>
        {words}
      </Text>
    </Animated.View>
  );
}

export function WorkList({ work }: { work: Work[] }) {
  return (
    <View style={{ gap: space(1.5) }}>
      {work.map((w, i) =>
        "note" in w ? (
          <Text key={i} style={{ color: color.sub, fontFamily: font.body, ...type.sub }}>
            {w.note}
          </Text>
        ) : (
          <Text key={i} numberOfLines={1} style={{ color: color.dim, fontFamily: font.body, ...type.small }}>
            {stepLine(w.step, w.tool)}
          </Text>
        ),
      )}
    </View>
  );
}

function stepLine(step: string, tool: string): string {
  const words = stepWords(step) || tool;
  return words.charAt(0).toUpperCase() + words.slice(1);
}
