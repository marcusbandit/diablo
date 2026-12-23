import { type ComponentRef, type ReactNode, useEffect, useRef } from "react";
import { type NativeScrollEvent, type NativeSyntheticEvent, ScrollView, View } from "react-native";
import { useReducedMotion } from "react-native-reanimated";

import { space } from "../tokens";

/** How tall the fade is at each edge; the words start and end clear of it. */
const FADE = space(12);
const NEAR = space(6);

/**
 * Words that scroll inside their own area and fade out at its top and bottom edges into `bg`,
 * instead of being cut off hard. `follow` keeps the newest line in view and clear as the words
 * grow, so older lines rise into the top fade; otherwise a new `start` begins again at the top.
 */
export function Faded({ bg, follow, grows = false, start, children }: { bg: string; follow: boolean; grows?: boolean; start: string; children: ReactNode }) {
  const scroll = useRef<ComponentRef<typeof ScrollView>>(null);
  const tall = useRef(0);
  const room = useRef(0);
  const atEnd = useRef(true);
  const still = useReducedMotion();
  const settle = (e: NativeSyntheticEvent<NativeScrollEvent>) => {
    const { contentOffset, contentSize, layoutMeasurement } = e.nativeEvent;
    atEnd.current = contentOffset.y >= contentSize.height - layoutMeasurement.height - NEAR;
  };
  const grew = (height: number) => {
    const more = height - tall.current;
    const first = tall.current === 0;
    tall.current = height;
    if (follow) return scroll.current?.scrollToEnd({ animated: true });
    if (height <= room.current || !grows || !atEnd.current) return;
    if (first || more > room.current / 2) atEnd.current = false;
    else scroll.current?.scrollToEnd({ animated: !still });
  };
  useEffect(() => {
    if (!follow) scroll.current?.scrollTo({ y: 0, animated: false });
  }, [start, follow]);
  const edge = (to: "top" | "bottom") => ({
    position: "absolute" as const,
    left: 0,
    right: 0,
    [to]: 0,
    height: FADE,
    backgroundImage: `linear-gradient(to ${to === "top" ? "bottom" : "top"}, ${bg}, ${bg}00)`,
  });
  return (
    <View style={{ flex: 1 }}>
      <ScrollView
        ref={scroll}
        style={{ flex: 1 }}
        contentContainerStyle={{ flexGrow: 1, paddingTop: FADE, paddingBottom: follow ? space(2) : FADE }}
        showsVerticalScrollIndicator={false}
        onLayout={(e) => void (room.current = e.nativeEvent.layout.height)}
        onScrollEndDrag={settle}
        onMomentumScrollEnd={settle}
        onScrollBeginDrag={() => void (atEnd.current = false)}
        onContentSizeChange={(_, height) => grew(height)}
      >
        {children}
      </ScrollView>
      <View pointerEvents="none" style={edge("top")} />
      {follow ? null : <View pointerEvents="none" style={edge("bottom")} />}
    </View>
  );
}
