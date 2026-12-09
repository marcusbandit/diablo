import { type ReactNode, useEffect } from "react";
import { Text, View, type ViewStyle } from "react-native";
import Animated, { Easing, FadeIn, cancelAnimation, useAnimatedStyle, useReducedMotion, useSharedValue, withDelay, withRepeat, withTiming } from "react-native-reanimated";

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
