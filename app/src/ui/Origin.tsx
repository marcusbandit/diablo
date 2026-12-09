import { createContext, type ReactNode, useContext, useEffect, useState } from "react";
import { BackHandler, Platform, Pressable, ScrollView, Text, View } from "react-native";
import Animated, { FadeIn, FadeOut, SlideInDown, SlideOutDown, useReducedMotion } from "react-native-reanimated";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { glyphs, type Glyph, type Origin } from "../origin";
import { S } from "../strings";
import { color, font, motion, radius, space, type } from "../tokens";
import { Cross } from "./Icon";

function Mark({ g, ink, s = 1 }: { g: Glyph; ink: string; s?: number }) {
  const line = 1.4 * s;
  const box = { width: 14 * s, height: 14 * s, alignItems: "center", justifyContent: "center" } as const;
  switch (g) {
    case "phone":
      return (
        <View style={box}>
          <View style={{ width: 8 * s, height: 12 * s, borderRadius: 2 * s, borderWidth: line, borderColor: ink }} />
        </View>
      );
    case "tablet":
      return (
        <View style={box}>
          <View style={{ width: 11 * s, height: 12 * s, borderRadius: 2 * s, borderWidth: line, borderColor: ink }} />
        </View>
      );
    case "desktop":
      return (
        <View style={box}>
          <View style={{ width: 13 * s, height: 9 * s, borderRadius: 1.6 * s, borderWidth: line, borderColor: ink }} />
          <View style={{ width: line, height: 2 * s, backgroundColor: ink }} />
          <View style={{ width: 7 * s, height: line, borderRadius: line, backgroundColor: ink }} />
        </View>
      );
    case "laptop":
      return (
        <View style={box}>
          <View style={{ width: 10 * s, height: 7.5 * s, borderTopLeftRadius: 1.6 * s, borderTopRightRadius: 1.6 * s, borderWidth: line, borderColor: ink }} />
          <View style={{ width: 14 * s, height: 1.8 * s, borderRadius: s, backgroundColor: ink }} />
        </View>
      );
    case "globe":
      return (
        <View style={box}>
          <View style={{ width: 12 * s, height: 12 * s, borderRadius: 6 * s, borderWidth: line, borderColor: ink, alignItems: "center" }}>
            <View style={{ width: 5 * s, height: "100%", borderRadius: 3 * s, borderWidth: line, borderColor: ink }} />
          </View>
        </View>
      );
    case "mic":
      return (
        <View style={box}>
          <View style={{ width: 5 * s, height: 8 * s, borderRadius: 2.5 * s, backgroundColor: ink }} />
          <View style={{ position: "absolute", top: 4.5 * s, width: 9 * s, height: 6.5 * s, borderLeftWidth: line, borderRightWidth: line, borderBottomWidth: line, borderColor: ink, borderBottomLeftRadius: 5 * s, borderBottomRightRadius: 5 * s }} />
          <View style={{ position: "absolute", top: 11 * s, width: line, height: 2.5 * s, backgroundColor: ink }} />
        </View>
      );
    case "search":
      return (
        <View style={box}>
          <View style={{ position: "absolute", left: 1.5 * s, top: 1.5 * s, width: 8.5 * s, height: 8.5 * s, borderRadius: 5 * s, borderWidth: line, borderColor: ink }} />
          <View style={{ position: "absolute", left: 8.6 * s, top: 10 * s, width: 4.5 * s, height: line * 1.2, borderRadius: line, backgroundColor: ink, transform: [{ rotate: "45deg" }] }} />
        </View>
      );
    case "plane":
      return (
        <View style={box}>
          <View style={{ width: 0, height: 0, borderTopWidth: 5 * s, borderBottomWidth: 5 * s, borderLeftWidth: 11 * s, borderTopColor: "transparent", borderBottomColor: "transparent", borderLeftColor: ink, transform: [{ rotate: "-20deg" }] }} />
        </View>
      );
    default:
      return (
        <View style={box}>
          <View style={{ width: 5 * s, height: 5 * s, borderRadius: 2.5 * s, backgroundColor: ink }} />
        </View>
      );
  }
}

function Marks({ o, ink, s = 1 }: { o: Origin; ink: string; s?: number }) {
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: 1 * s }}>
      {glyphs(o).map((g) => (
        <Mark key={g} g={g} ink={ink} s={s} />
      ))}
    </View>
  );
}

const Show = createContext<(o: Origin | null) => void>(() => undefined);

/** Room above and right of his bubble that the badge sits in, so all of it takes a tap. */
export const BADGE_ROOM = { top: 6, right: 6 } as const;

/**
 * One pane's origin sheet: the badges inside open it, and it lies over this pane only. Talk wraps
 * its content in one, so a sheet never shows in another pane and goes when its pane goes.
 */
export function OriginScope({ children }: { children: ReactNode }) {
  const [o, setO] = useState<Origin | null>(null);
  return (
    <Show.Provider value={setO}>
      {children}
      {o ? <OriginSheet o={o} close={() => setO(null)} /> : null}
    </Show.Provider>
  );
}

/** The small mark on the top right corner of his bubble. A tap opens what sent it. */
export function OriginBadge({ origin }: { origin: Origin }) {
  const show = useContext(Show);
  return (
    <Pressable
      onPress={() => show(origin)}
      hitSlop={{ top: 0, right: 0, left: 10, bottom: 10 }}
      accessibilityRole="button"
      accessibilityLabel={origin.title}
      style={({ pressed }) => ({
        position: "absolute",
        top: 0,
        right: 0,
        height: 20,
        minWidth: 20,
        paddingHorizontal: 3,
        borderRadius: 10,
        alignItems: "center",
        justifyContent: "center",
        backgroundColor: pressed ? color.press : color.bg,
        borderWidth: 1,
        borderColor: color.line,
      })}
    >
      <Marks o={origin} ink={color.dim} s={0.8} />
    </Pressable>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <View style={{ flexDirection: "row", gap: space(3), paddingVertical: space(2), borderTopWidth: 1, borderTopColor: color.line }}>
      <Text style={{ width: 112, color: color.dim, fontFamily: font.body, ...type.sub }}>{label}</Text>
      <Text selectable style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.body, ...type.sub }}>
        {value}
      </Text>
    </View>
  );
}

/**
 * The sheet behind the badge: what sent the line, and under Expand what came with it. It lies over
 * Talk's own pane, so split it stays on Talk's half, and it never takes more than the lower half,
 * so a tabletop fold keeps it under the hinge. Back, the scrim and the cross close it.
 */
function OriginSheet({ o, close }: { o: Origin; close: () => void }) {
  const insets = useSafeAreaInsets();
  const reduce = useReducedMotion();
  const [more, setMore] = useState(false);
  useEffect(() => setMore(false), [o]);
  useEffect(() => {
    if (Platform.OS === "web") return;
    const sub = BackHandler.addEventListener("hardwareBackPress", () => (close(), true));
    return () => sub.remove();
  }, [close]);
  useEffect(() => {
    if (Platform.OS !== "web" || typeof window === "undefined") return;
    const key = (e: KeyboardEvent) => e.key === "Escape" && close();
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [close]);
  return (
    <View style={{ position: "absolute", left: 0, right: 0, top: 0, bottom: 0, justifyContent: "flex-end" }}>
      <Animated.View entering={reduce ? undefined : FadeIn.duration(motion.fade)} exiting={reduce ? undefined : FadeOut.duration(motion.fade)} style={{ position: "absolute", left: 0, right: 0, top: 0, bottom: 0 }}>
        <Pressable onPress={() => close()} accessibilityRole="button" accessibilityLabel={S.origin.close} style={{ flex: 1, backgroundColor: color.scrim }} />
      </Animated.View>
      <Animated.View
        entering={reduce ? undefined : SlideInDown.duration(motion.fade)}
        exiting={reduce ? undefined : SlideOutDown.duration(motion.fade)}
        accessibilityViewIsModal
        style={{
          maxHeight: "50%",
          width: "100%",
          maxWidth: 560,
          alignSelf: "center",
          backgroundColor: color.surface,
          borderTopLeftRadius: radius.card,
          borderTopRightRadius: radius.card,
          paddingBottom: insets.bottom + space(4),
        }}
      >
        <View style={{ flexDirection: "row", alignItems: "center", gap: space(3), paddingLeft: space(5), paddingRight: space(2), paddingTop: space(3), paddingBottom: space(2) }}>
          <View style={{ width: 36, height: 36, borderRadius: 18, alignItems: "center", justifyContent: "center", backgroundColor: color.raised }}>
            <Marks o={o} ink={color.text} />
          </View>
          <Text accessibilityRole="header" style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.medium, ...type.body }}>
            {o.title}
          </Text>
          <Pressable
            onPress={() => close()}
            hitSlop={8}
            accessibilityRole="button"
            accessibilityLabel={S.origin.close}
            style={({ pressed }) => ({ width: 44, height: 44, borderRadius: 22, alignItems: "center", justifyContent: "center", backgroundColor: pressed ? color.press : "transparent" })}
          >
            <Cross ink={color.sub} size={14} />
          </Pressable>
        </View>
        <ScrollView style={{ flexGrow: 0 }} contentContainerStyle={{ paddingHorizontal: space(5) }}>
          {o.rows.map((r) => (
            <Row key={r.label} label={r.label} value={r.value} />
          ))}
          {o.attached.length ? (
            more ? (
              o.attached.map((a, i) => <Row key={`${a.kind}${i}`} label={a.label} value={a.value} />)
            ) : (
              <Pressable
                onPress={() => setMore(true)}
                accessibilityRole="button"
                style={({ pressed }) => ({ marginTop: space(2), alignSelf: "flex-start", paddingHorizontal: space(4), height: 36, borderRadius: radius.control, justifyContent: "center", backgroundColor: pressed ? color.press : color.raised })}
              >
                <Text style={{ color: color.text, fontFamily: font.medium, ...type.sub }}>{S.origin.expand}</Text>
              </Pressable>
            )
          ) : null}
        </ScrollView>
      </Animated.View>
    </View>
  );
}
