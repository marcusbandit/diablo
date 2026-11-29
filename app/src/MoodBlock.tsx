import { router, usePathname } from "expo-router";
import { useEffect, useRef, useState } from "react";
import { type LayoutChangeEvent, Pressable, View } from "react-native";
import Animated, {
  Easing,
  cancelAnimation,
  runOnJS,
  useAnimatedStyle,
  useReducedMotion,
  useSharedValue,
  withRepeat,
  withTiming,
} from "react-native-reanimated";

import { face } from "./faces";
import type { Mood } from "./mood";
import { S } from "./strings";
import { font, motion, space, type } from "./tokens";

const FACE = 84;
const BAND_FACE = 34;
const BAND = 52;
const INK_EASE = Easing.bezier(0.3, 0.6, 0.2, 1);

const openMemory = () => router.push("/memory");

type Props = {
  mood: Mood;
  /** The small line: what he is doing, or where a back press goes. */
  label: string;
  height?: number;
  inset?: number;
  /** A way back: a chevron before the label. */
  onBack?: () => void;
  backLabel?: string;
  /** The compact form on top of Talk and an opened ask: chevron, a small face and the label. */
  band?: boolean;
  /** A tap on the big line, when it leads somewhere. */
  onHeadline?: () => void;
  headlineLabel?: string;
  /** A tap on his face. It opens his memory unless a page says otherwise; null leaves the face still. */
  onFace?: (() => void) | null;
};

/**
 * His mood on top of every screen: his face and one big line on a block that is calm while he
 * works and turns orange when something needs you. A new colour spreads out from his face like
 * ink; what he is doing runs as a thin line along the bottom edge. As a band it keeps the same
 * colour and line in one short row.
 */
export function MoodBlock({ mood, label, height = 150, inset = 0, onBack, backLabel, band = false, onHeadline, headlineLabel, onFace: faceTap }: Props) {
  const reduce = useReducedMotion();
  const path = usePathname();
  const onFace = faceTap !== undefined ? faceTap : path.startsWith("/memory") ? null : openMemory;
  const faceA11y = onFace ? ({ accessibilityRole: "button", accessibilityLabel: S.memory.open } as const) : {};
  const tall = band ? BAND : height;
  const [size, setSize] = useState({ w: 0, h: tall + inset });
  const [faceAt, setFaceAt] = useState<{ x: number; y: number } | null>(null);
  const [base, setBase] = useState(mood.fill);
  const [inkColor, setInkColor] = useState(mood.fill);
  const spread = useSharedValue(0);
  const shown = useRef(mood.fill);
  // The colour a running spread is carrying, so a change mid-spread can settle it first.
  const spreading = useRef<string | null>(null);

  // Face centre, where the ink starts, and the radius that reaches the far corner from there.
  const cx = band ? (faceAt?.x ?? space(10)) : size.w - space(2) - FACE / 2;
  const cy = band ? (faceAt?.y ?? inset + BAND / 2) : inset + space(2) + FACE / 2;
  const r = Math.max(1, Math.hypot(Math.max(cx, size.w - cx), Math.max(cy, size.h - cy)));

  useEffect(() => {
    if (mood.fill === shown.current) return;
    shown.current = mood.fill;
    if (reduce || size.w === 0) {
      setBase(mood.fill);
      return;
    }
    const target = mood.fill;
    cancelAnimation(spread);
    if (spreading.current) setBase(spreading.current);
    spreading.current = target;
    setInkColor(target);
    spread.value = 0;
    spread.value = withTiming(1, { duration: motion.ink, easing: INK_EASE }, (done) => {
      if (done) runOnJS(settle)(target);
    });
  }, [mood.fill, reduce, size.w, spread]);

  function settle(target: string) {
    setBase(target);
    if (spreading.current === target) spreading.current = null;
  }

  // Worklets read only numbers and strings captured here: a plain JS helper called inside one
  // crashes the release build at launch.
  const fade = motion.fade;
  const ink = useAnimatedStyle(() => ({ transform: [{ scale: spread.value }], opacity: spread.value === 0 ? 0 : 1 }));
  const inkText = useAnimatedStyle(() => ({ color: withTiming(mood.ink, { duration: fade }) }), [mood.ink]);
  const inkLine = useAnimatedStyle(() => ({ borderColor: withTiming(mood.ink, { duration: fade }) }), [mood.ink]);
  const inkFace = useAnimatedStyle(() => ({ tintColor: withTiming(mood.ink, { duration: fade }) }), [mood.ink]);

  const onLayout = (e: LayoutChangeEvent) => setSize({ w: e.nativeEvent.layout.width, h: e.nativeEvent.layout.height });
  const onFaceLayout = (e: LayoutChangeEvent) => {
    const { x, y, width, height: h } = e.nativeEvent.layout;
    setFaceAt({ x: x + width / 2, y: y + h / 2 });
  };

  const chevron = <Animated.View style={[{ width: band ? 11 : 9, height: band ? 11 : 9, borderLeftWidth: 2.5, borderBottomWidth: 2.5, transform: [{ rotate: "45deg" }], marginLeft: 3 }, inkLine]} />;
  const inkLayer = (
    <Animated.View
      pointerEvents="none"
      style={[{ position: "absolute", left: cx - r, top: cy - r, width: r * 2, height: r * 2, borderRadius: r, backgroundColor: inkColor }, ink]}
    />
  );

  if (band) {
    return (
      <View
        onLayout={onLayout}
        style={{ height: BAND + inset, overflow: "hidden", backgroundColor: base, paddingTop: inset, paddingHorizontal: space(3), flexDirection: "row", alignItems: "center", gap: space(2.5) }}
      >
        {inkLayer}
        {onBack ? (
          <Pressable onPress={onBack} accessibilityRole="button" accessibilityLabel={backLabel} hitSlop={space(3)} style={{ paddingRight: space(1), paddingVertical: space(2) }}>
            {chevron}
          </Pressable>
        ) : null}
        <Pressable onPress={onFace ?? undefined} disabled={!onFace} accessible={!!onFace} {...faceA11y} hitSlop={space(2)} onLayout={onFaceLayout}>
          <Animated.Image source={face(mood.face)} style={[{ width: BAND_FACE, height: BAND_FACE }, inkFace]} accessibilityIgnoresInvertColors />
        </Pressable>
        <Animated.Text numberOfLines={1} style={[{ flex: 1, minWidth: 0, fontFamily: font.heavy, ...type.body }, inkText]}>
          {label}
        </Animated.Text>
        <WorkLine color={mood.line} width={size.w} reduce={reduce} />
      </View>
    );
  }

  const headline = (
    <Animated.Text style={[{ fontFamily: font.heavy, ...type.head, letterSpacing: -0.6 }, inkText]}>{mood.headline}</Animated.Text>
  );

  return (
    <View onLayout={onLayout} style={{ height: tall + inset, overflow: "hidden", backgroundColor: base, paddingHorizontal: space(3.5), paddingTop: inset + space(3), paddingBottom: space(3) }}>
      {inkLayer}
      <Pressable
        onPress={onFace ?? undefined}
        disabled={!onFace}
        accessible={!!onFace}
        {...faceA11y}
        style={{ position: "absolute", right: space(2), top: inset + space(2), width: FACE, height: FACE }}
      >
        <Animated.Image source={face(mood.face)} style={[{ width: FACE, height: FACE }, inkFace]} accessibilityIgnoresInvertColors />
      </Pressable>
      {onBack ? (
        <Pressable
          onPress={onBack}
          accessibilityRole="button"
          accessibilityLabel={backLabel}
          hitSlop={space(3)}
          style={{ flexDirection: "row", alignItems: "center", alignSelf: "flex-start", gap: space(1.5), maxWidth: "70%" }}
        >
          {chevron}
          <Animated.Text numberOfLines={1} style={[{ fontFamily: font.medium, ...type.small }, inkText]}>
            {label}
          </Animated.Text>
        </Pressable>
      ) : (
        <Animated.Text numberOfLines={1} style={[{ fontFamily: font.medium, ...type.small, maxWidth: "70%" }, inkText]}>
          {label}
        </Animated.Text>
      )}
      {onHeadline ? (
        <Pressable onPress={onHeadline} accessibilityRole="button" accessibilityLabel={headlineLabel ?? mood.headline} style={{ marginTop: "auto", maxWidth: "80%" }}>
          {headline}
        </Pressable>
      ) : (
        <View style={{ marginTop: "auto", maxWidth: "80%" }}>{headline}</View>
      )}
      <WorkLine color={mood.line} width={size.w} reduce={reduce} />
    </View>
  );
}

/** A short bar sweeping along the block's bottom edge while he works. */
function WorkLine({ color, width, reduce }: { color: string | null; width: number; reduce: boolean }) {
  const x = useSharedValue(0);
  const seg = width * 0.4;

  useEffect(() => {
    cancelAnimation(x);
    if (!color || reduce || width === 0) return;
    x.value = -seg;
    x.value = withRepeat(withTiming(width, { duration: motion.sweep, easing: Easing.linear }), -1, false);
  }, [color, reduce, width, seg, x]);

  const style = useAnimatedStyle(() => ({ transform: [{ translateX: x.value }] }));
  if (!color) return null;
  return (
    <View pointerEvents="none" style={{ position: "absolute", left: 0, right: 0, bottom: 0, height: 3, overflow: "hidden" }}>
      {reduce ? (
        <View style={{ flex: 1, backgroundColor: color }} />
      ) : (
        <Animated.View style={[{ width: seg, height: 3, borderRadius: 2, backgroundColor: color }, style]} />
      )}
    </View>
  );
}
