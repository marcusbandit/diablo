import { type ComponentRef, type ReactNode, useEffect, useRef } from "react";
import { ScrollView, View } from "react-native";

import { space } from "../tokens";

/** How tall the fade is at each edge; the words start and end clear of it. */
const FADE = space(12);

/**
 * Words that scroll inside their own area and fade out at its top and bottom edges into `bg`,
 * instead of being cut off hard. `follow` keeps the newest line in view and clear as the words
 * grow, so older lines rise into the top fade; otherwise a new `start` begins again at the top.
 */
export function Faded({ bg, follow, start, children }: { bg: string; follow: boolean; start: string; children: ReactNode }) {
  const scroll = useRef<ComponentRef<typeof ScrollView>>(null);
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
        onContentSizeChange={() => follow && scroll.current?.scrollToEnd({ animated: true })}
      >
        {children}
      </ScrollView>
      <View pointerEvents="none" style={edge("top")} />
      {follow ? null : <View pointerEvents="none" style={edge("bottom")} />}
    </View>
  );
}
