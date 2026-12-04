import { type ReactNode, useEffect } from "react";
import { Image, Text, View, type ViewStyle } from "react-native";
import Animated, { Easing, FadeIn, cancelAnimation, useAnimatedStyle, useReducedMotion, useSharedValue, withDelay, withRepeat, withTiming } from "react-native-reanimated";

import { face } from "../faces";
import { color, font, motion, radius, space, type } from "../tokens";

/** The shape every bubble shares: `tail` is the corner that points at whoever said it. */
export function bubble(mine: boolean, tail: boolean): ViewStyle {
  return {
    alignSelf: mine ? "flex-end" : "flex-start",
    borderRadius: radius.bubble,
    ...(tail ? (mine ? { borderBottomRightRadius: radius.tail } : { borderBottomLeftRadius: radius.tail }) : null),
    paddingHorizontal: space(3.5),
    paddingVertical: space(2.5),
  };
}

/** Something he said. `wide` when it holds more than words, which need the room. */
export function His({ tail, wide, children }: { tail: boolean; wide: boolean; children: ReactNode }) {
  return <View style={[bubble(false, tail), { maxWidth: "94%", backgroundColor: color.his, gap: space(2) }, wide ? { width: "94%" } : null]}>{children}</View>;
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
  return <Animated.View style={[{ width: 7, height: 7, borderRadius: 3.5, backgroundColor: color.text }, style]} />;
}

/** What he is doing right now, as a bubble at the end of the conversation. It is there only while he works. */
export function Working({ words }: { words: string }) {
  return (
    <Animated.View entering={FadeIn.duration(motion.glide)} style={[bubble(false, true), { maxWidth: "94%", backgroundColor: color.his, flexDirection: "row", alignItems: "center", gap: space(2.5) }]}>
      <Image source={face("thinking")} style={{ width: 28, height: 28, tintColor: color.text }} accessibilityIgnoresInvertColors />
      <View style={{ flexDirection: "row", gap: space(1) }}>
        <Dot at={0} />
        <Dot at={1} />
        <Dot at={2} />
      </View>
      <Text numberOfLines={2} style={{ flexShrink: 1, color: color.text, fontFamily: font.medium, ...type.body }}>
        {words}
      </Text>
    </Animated.View>
  );
}
