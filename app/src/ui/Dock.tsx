import { createContext, type ReactNode, useContext, useEffect, useLayoutEffect, useState, useSyncExternalStore } from "react";
import { BackHandler, Platform, Pressable, ScrollView, useWindowDimensions, View } from "react-native";
import { Gesture, GestureDetector } from "react-native-gesture-handler";
import { useReanimatedKeyboardAnimation } from "react-native-keyboard-controller";
import Animated, { Easing, FadeOut, Keyframe, runOnJS, useAnimatedStyle } from "react-native-reanimated";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { lifted, menuBottom, under } from "../dock";
import { S } from "../strings";
import { color, radius, space } from "../tokens";

type Keyboard = ReturnType<typeof useReanimatedKeyboardAnimation>;
type Side = "left" | "right";
type Shown = { side: Side; width: number; pill: number; onClose: () => void; children: ReactNode };

const OPENING = new Keyframe({
  0: { opacity: 0, transform: [{ translateY: 10 }, { scale: 0.94 }] },
  100: { opacity: 1, transform: [{ translateY: 0 }, { scale: 1 }], easing: Easing.out(Easing.cubic) },
}).duration(170);

class Slot {
  private shown: Shown | null = null;
  private listeners = new Set<() => void>();
  get = () => this.shown;
  set = (next: Shown | null) => {
    this.shown = next;
    this.listeners.forEach((fn) => fn());
  };
  subscribe = (fn: () => void) => {
    this.listeners.add(fn);
    return () => void this.listeners.delete(fn);
  };
}

const SlotContext = createContext<Slot | null>(null);

export function useDock(pad: number) {
  const keyboard = useReanimatedKeyboardAnimation();
  const inset = useSafeAreaInsets().bottom;
  const lift = useAnimatedStyle(() => ({ paddingBottom: lifted({ height: keyboard.height.value, progress: keyboard.progress.value }) }));
  const bar = useAnimatedStyle(() => ({ paddingBottom: under({ height: keyboard.height.value, progress: keyboard.progress.value }, inset, pad) }));
  return { lift, bar, keyboard, pad };
}

export function MenuLayer({ dock, side, column, children }: { dock: { keyboard: Keyboard; pad: number }; side: number; column?: number; children: ReactNode }) {
  const [slot] = useState(() => new Slot());
  return (
    <SlotContext.Provider value={slot}>
      {children}
      <Layer slot={slot} dock={dock} side={side} column={column} />
    </SlotContext.Provider>
  );
}

function Layer({ slot, dock, side, column }: { slot: Slot; dock: { keyboard: Keyboard; pad: number }; side: number; column?: number }) {
  const shown = useSyncExternalStore(slot.subscribe, slot.get, slot.get);
  const insets = useSafeAreaInsets();
  const window = useWindowDimensions();
  const { keyboard, pad } = dock;
  const inset = insets.bottom;
  const pill = shown?.pill ?? 0;
  const place = useAnimatedStyle(() => ({ paddingBottom: menuBottom({ height: keyboard.height.value, progress: keyboard.progress.value }, inset, pad, pill) }));
  const close = () => slot.get()?.onClose();
  const aside = Gesture.Pan()
    .enabled(Platform.OS !== "web")
    .activeOffsetX([-12, 12])
    .failOffsetY([-14, 14])
    .onStart(() => {
      runOnJS(close)();
    });
  useEffect(() => {
    if (!shown) return;
    if (Platform.OS === "web") {
      const key = (e: KeyboardEvent) => e.key === "Escape" && close();
      document.addEventListener("keydown", key);
      return () => document.removeEventListener("keydown", key);
    }
    const sub = BackHandler.addEventListener("hardwareBackPress", () => (close(), true));
    return () => sub.remove();
  }, [shown, slot]);
  return (
    <GestureDetector gesture={aside}>
      <View collapsable={false} pointerEvents={shown ? "auto" : "none"} style={{ position: "absolute", left: 0, top: 0, right: 0, bottom: 0 }}>
        {shown ? <Pressable onPress={shown.onClose} accessibilityRole="button" accessibilityLabel={S.menu.close} style={{ position: "absolute", left: -window.width, top: 0, right: 0, bottom: 0 }} /> : null}
        <Animated.View pointerEvents="box-none" style={[{ flex: 1, justifyContent: "flex-end", width: "100%", maxWidth: column, alignSelf: "center", paddingHorizontal: side, paddingTop: insets.top + space(2) }, place]}>
          {shown ? (
            <Animated.View
              key={shown.side}
              entering={OPENING}
              exiting={FadeOut.duration(100)}
              accessibilityRole="menu"
              style={{
                flexShrink: 1,
                alignSelf: shown.side === "left" ? "flex-start" : "flex-end",
                width: shown.width,
                maxWidth: "100%",
                borderRadius: radius.card,
                backgroundColor: color.raised,
                borderWidth: 1,
                borderColor: color.hisLine,
                transformOrigin: `${shown.side} bottom`,
                elevation: 12,
                shadowColor: "#000",
                shadowOpacity: 0.45,
                shadowRadius: 20,
                shadowOffset: { width: 0, height: 8 },
              }}
            >
              <ScrollView style={{ flexGrow: 0 }} contentContainerStyle={{ paddingVertical: space(1.5) }} keyboardShouldPersistTaps="always" showsVerticalScrollIndicator={false}>
                {shown.children}
              </ScrollView>
            </Animated.View>
          ) : null}
        </Animated.View>
      </View>
    </GestureDetector>
  );
}

export function Menu({ side, width, pill, onClose, children }: Shown) {
  const slot = useContext(SlotContext);
  useLayoutEffect(() => slot?.set({ side, width, pill, onClose, children }));
  useLayoutEffect(() => () => slot?.set(null), [slot]);
  return null;
}
