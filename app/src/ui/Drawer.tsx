import { type ReactNode, useEffect } from "react";
import { BackHandler, Pressable, View, useWindowDimensions } from "react-native";
import { Gesture, GestureDetector } from "react-native-gesture-handler";
import Animated, { Easing, interpolate, runOnJS, useAnimatedStyle, useReducedMotion, useSharedValue, withTiming } from "react-native-reanimated";

import { S } from "../strings";
import { color, motion } from "../tokens";

const EASE = Easing.bezier(0.2, 0.8, 0.2, 1);
/** How far the conversation moves aside while the drawer opens, so it reads as pushed, not covered. */
const PUSH = 0.18;

/**
 * A side drawer over the page, the way chat apps hold their sections: the menu button or a
 * swipe to the right opens it, a swipe back, a tap on the dimmed page or back closes it. The
 * drawer follows the finger and settles by distance and speed.
 */
export function Drawer({ open, onOpen, onClose, drawer, children }: { open: boolean; onOpen: () => void; onClose: () => void; drawer: ReactNode; children: ReactNode }) {
  const { width: screen } = useWindowDimensions();
  const width = Math.min(340, Math.round(screen * 0.84));
  const reduce = useReducedMotion();
  const at = useSharedValue(open ? 1 : 0);
  const start = useSharedValue(0);

  useEffect(() => {
    at.value = reduce ? (open ? 1 : 0) : withTiming(open ? 1 : 0, { duration: motion.drawer, easing: EASE });
  }, [open, reduce, at]);

  useEffect(() => {
    if (!open) return;
    const sub = BackHandler.addEventListener("hardwareBackPress", () => {
      onClose();
      return true;
    });
    return () => sub.remove();
  }, [open, onClose]);

  const settle = (to: boolean) => (to ? onOpen() : onClose());
  const pan = Gesture.Pan()
    .activeOffsetX(open ? [-16, 16] : [-9999, 18])
    .failOffsetY([-14, 14])
    .onBegin(() => {
      start.value = at.value;
    })
    .onUpdate((e) => {
      at.value = Math.min(1, Math.max(0, start.value + e.translationX / width));
    })
    .onEnd((e) => {
      const to = e.velocityX > 600 ? true : e.velocityX < -600 ? false : at.value > 0.45;
      at.value = withTiming(to ? 1 : 0, { duration: motion.drawer, easing: EASE });
      runOnJS(settle)(to);
    });

  const sheet = useAnimatedStyle(() => ({ transform: [{ translateX: interpolate(at.value, [0, 1], [-width, 0]) }] }));
  const page = useAnimatedStyle(() => ({ transform: [{ translateX: at.value * width * PUSH }] }));
  const scrim = useAnimatedStyle(() => ({ opacity: at.value }));

  return (
    <GestureDetector gesture={pan}>
      <View style={{ flex: 1, overflow: "hidden", backgroundColor: color.surface }}>
        <Animated.View style={[{ flex: 1 }, page]}>{children}</Animated.View>
        <Animated.View pointerEvents={open ? "auto" : "none"} style={[{ position: "absolute", left: 0, right: 0, top: 0, bottom: 0, backgroundColor: color.scrim }, scrim]}>
          <Pressable style={{ flex: 1 }} onPress={onClose} accessibilityRole="button" accessibilityLabel={S.menu.close} />
        </Animated.View>
        <Animated.View
          accessibilityViewIsModal={open}
          importantForAccessibility={open ? "yes" : "no-hide-descendants"}
          style={[{ position: "absolute", left: 0, top: 0, bottom: 0, width, backgroundColor: color.surface, borderTopRightRadius: 24, borderBottomRightRadius: 24, overflow: "hidden" }, sheet]}
        >
          {drawer}
        </Animated.View>
      </View>
    </GestureDetector>
  );
}
