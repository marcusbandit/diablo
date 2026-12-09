import { useEffect } from "react";
import { View } from "react-native";
import Animated, { Easing, type SharedValue, interpolateColor, useAnimatedStyle, useFrameCallback, useReducedMotion, useSharedValue, withTiming } from "react-native-reanimated";

import { state as stateColor, type State } from "../tokens";

const WEIGHTS = [0.62, 1, 0.86, 0.54];
const ORDER: State[] = ["resting", "listening", "thinking", "speaking", "trouble"];
const COLORS = ORDER.map((s) => (s === "resting" ? "#8a9098" : stateColor[s]));

function Dot({ i, size, t, level, phase, reduce }: { i: number; size: number; t: SharedValue<number>; level: SharedValue<number>; phase: SharedValue<number>; reduce: boolean }) {
  const weight = WEIGHTS[i];
  const style = useAnimatedStyle(() => {
    const p = phase.value;
    const time = t.value / 1000;
    const listening = Math.max(0, 1 - Math.abs(p - 1));
    const thinking = Math.max(0, 1 - Math.abs(p - 2));
    const speaking = Math.max(0, 1 - Math.abs(p - 3));
    const resting = Math.max(0, 1 - Math.abs(p - 0));
    const wobble = reduce ? 0 : Math.sin(time * 5.2 + i * 1.3) * 0.5 + 0.5;
    const loud = (listening + speaking) * (level.value * weight * 2.6 + wobble * 0.18 * (0.3 + level.value));
    const breathe = reduce ? 0 : resting * (Math.sin(time * 1.6 + i * 0.5) * 0.06);
    const hop = reduce ? 0 : thinking * Math.sin(time * 6.4 - i * 0.9);
    const h = size * (1 + loud + breathe);
    return {
      height: h,
      width: size * (1 + breathe),
      borderRadius: size / 2,
      transform: [{ translateY: -hop * size * 0.45 }, { scale: 1 - thinking * 0.12 }],
      backgroundColor: interpolateColor(p, [0, 1, 2, 3, 4], COLORS),
      opacity: 0.55 + 0.45 * (1 - resting) + resting * 0.2,
    };
  });
  return <Animated.View style={style} />;
}

/**
 * His voice as four dots: still and grey while he rests, stretching with your voice while he
 * listens in blue, hopping in a wave while he thinks in orange, stretching with his own voice
 * in green while he speaks. `level` is 0 to 1, the loudness of whoever is talking.
 */
export function VoiceDots({ doing, level, size = 26 }: { doing: State; level: SharedValue<number>; size?: number }) {
  const reduce = useReducedMotion();
  const t = useSharedValue(0);
  const phase = useSharedValue(ORDER.indexOf(doing));
  useFrameCallback((f) => {
    t.value = f.timeSinceFirstFrame;
  }, !reduce);
  useEffect(() => {
    phase.value = withTiming(ORDER.indexOf(doing), { duration: 420, easing: Easing.bezier(0.3, 0.6, 0.2, 1) });
  }, [doing, phase]);
  return (
    <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "center", gap: size * 0.6, height: size * 4.2 }}>
      {WEIGHTS.map((_, i) => (
        <Dot key={i} i={i} size={size} t={t} level={level} phase={phase} reduce={reduce} />
      ))}
    </View>
  );
}
