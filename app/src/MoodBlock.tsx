import { router, usePathname } from "expo-router";
import { useEffect, useState } from "react";
import { Image, Pressable, Text, View } from "react-native";
import Animated, { Easing, cancelAnimation, useAnimatedStyle, useReducedMotion, useSharedValue, withRepeat, withTiming } from "react-native-reanimated";

import { face } from "./faces";
import type { Mood } from "./mood";
import { S } from "./strings";
import { color, font, motion, space, type } from "./tokens";
import { Back } from "./ui/Icon";

const BAR = 56;
const FACE = 30;

const openMemory = () => router.push("/memory");

type Props = {
  mood: Mood;
  /** The small line: what he is doing, or what the page is about. */
  label: string;
  height?: number;
  inset?: number;
  /** A way back: the arrow at the start of the bar. */
  onBack?: () => void;
  backLabel?: string;
  /** Only the bar: the page's name sits in it instead of under it. */
  band?: boolean;
  /** A tap on the title, when it leads somewhere. */
  onHeadline?: () => void;
  headlineLabel?: string;
  /** A tap on his face. It opens his memory unless a page says otherwise; null leaves the face still. */
  onFace?: (() => void) | null;
};

/** A round button for the top bar: 48 dp to touch, the glyph centred. */
export function BarButton({ onPress, label, children }: { onPress: () => void; label?: string; children: React.ReactNode }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={label}
      hitSlop={space(1)}
      style={({ pressed }) => ({ width: 44, height: 44, borderRadius: 22, alignItems: "center", justifyContent: "center", backgroundColor: pressed ? color.press : "transparent" })}
    >
      {children}
    </Pressable>
  );
}

/** His face, small, with a dot in the attention colour while something needs you. */
export function Face({ mood, onPress, size = FACE }: { mood: Mood; onPress: (() => void) | null; size?: number }) {
  const asks = mood.fill === color.attention;
  return (
    <Pressable onPress={onPress ?? undefined} disabled={!onPress} accessible={!!onPress} accessibilityRole="button" accessibilityLabel={S.memory.open} hitSlop={space(2)}>
      <Image source={face(mood.face)} style={{ width: size, height: size, tintColor: color.text }} accessibilityIgnoresInvertColors />
      {asks ? <View style={{ position: "absolute", right: -1, top: -1, width: 9, height: 9, borderRadius: 4.5, backgroundColor: color.attention, borderWidth: 1.5, borderColor: color.bg }} /> : null}
    </Pressable>
  );
}

/**
 * The top of every page: back on the left, his face on the right, the page's name under it in
 * large type with its small line above. As a band, one short row. While he works a thin line
 * sweeps along the bottom edge in the colour of what he is doing.
 */
export function MoodBlock({ mood, label, inset = 0, onBack, backLabel, band = false, onHeadline, headlineLabel, onFace: faceTap }: Props) {
  const reduce = useReducedMotion();
  const path = usePathname();
  const onFace = faceTap !== undefined ? faceTap : path.startsWith("/memory") ? null : openMemory;
  const [width, setWidth] = useState(0);

  const bar = (
    <View style={{ height: BAR, flexDirection: "row", alignItems: "center", paddingHorizontal: space(1.5), gap: space(1) }}>
      {onBack ? (
        <BarButton onPress={onBack} label={backLabel}>
          <Back ink={color.text} />
        </BarButton>
      ) : (
        <View style={{ width: space(2) }} />
      )}
      {band ? (
        <Text numberOfLines={1} style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.display, ...type.title, fontSize: 18 }}>
          {label}
        </Text>
      ) : (
        <View style={{ flex: 1 }} />
      )}
      <View style={{ paddingHorizontal: space(2.5) }}>
        <Face mood={mood} onPress={onFace} />
      </View>
    </View>
  );

  const title = (
    <Text style={{ color: color.text, fontFamily: font.display, ...type.head, letterSpacing: -0.4 }} numberOfLines={2}>
      {mood.headline}
    </Text>
  );

  return (
    <View onLayout={(e) => setWidth(e.nativeEvent.layout.width)} style={{ paddingTop: inset, backgroundColor: color.bg }}>
      {bar}
      {band ? null : (
        <View style={{ paddingHorizontal: space(5), paddingTop: space(1), paddingBottom: space(4), gap: space(1) }}>
          <Text numberOfLines={1} style={{ color: color.dim, fontFamily: font.body, ...type.sub }}>
            {label}
          </Text>
          {onHeadline ? (
            <Pressable onPress={onHeadline} accessibilityRole="button" accessibilityLabel={headlineLabel ?? mood.headline} style={{ alignSelf: "flex-start" }}>
              {title}
            </Pressable>
          ) : (
            title
          )}
        </View>
      )}
      <WorkLine color={mood.line} width={width} reduce={reduce} />
    </View>
  );
}

/** A short bar sweeping along the bottom edge while he works. */
export function WorkLine({ color: ink, width, reduce }: { color: string | null; width: number; reduce: boolean }) {
  const x = useSharedValue(0);
  const seg = width * 0.3;

  useEffect(() => {
    cancelAnimation(x);
    if (!ink || reduce || width === 0) return;
    x.value = -seg;
    x.value = withRepeat(withTiming(width, { duration: motion.sweep, easing: Easing.inOut(Easing.quad) }), -1, false);
  }, [ink, reduce, width, seg, x]);

  const style = useAnimatedStyle(() => ({ transform: [{ translateX: x.value }] }));
  if (!ink) return null;
  return (
    <View pointerEvents="none" style={{ position: "absolute", left: 0, right: 0, bottom: 0, height: 2, overflow: "hidden" }}>
      {reduce ? (
        <View style={{ flex: 1, backgroundColor: ink, opacity: 0.6 }} />
      ) : (
        <Animated.View style={[{ width: seg, height: 2, borderRadius: 1, backgroundColor: ink }, style]} />
      )}
    </View>
  );
}
