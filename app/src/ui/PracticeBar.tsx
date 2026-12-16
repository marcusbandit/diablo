import { useEffect } from "react";
import { ActivityIndicator, Pressable, Text, View } from "react-native";
import Animated, { cancelAnimation, Easing, useAnimatedStyle, useReducedMotion, useSharedValue, withRepeat, withTiming } from "react-native-reanimated";

import { type Io, type IoKey, type Mic } from "../practiceIO";
import { S } from "../strings";
import { color, font, radius, space, state, type } from "../tokens";
import { Mic as MicIcon, Speaker, Stop } from "./Icon";

const T = S.practice.io;

/** One switch of the two at the top: filled and checked while it is on. */
function Switch({ label, on, can, icon, onPress }: { label: string; on: boolean; can: boolean; icon: React.ReactNode; onPress: () => void }) {
  return (
    <Pressable
      onPress={onPress}
      disabled={!can}
      accessibilityRole="switch"
      accessibilityLabel={label}
      accessibilityState={{ checked: on, disabled: !can }}
      style={({ pressed }) => ({
        flex: 1,
        minHeight: 44,
        flexDirection: "row",
        alignItems: "center",
        justifyContent: "center",
        gap: space(2),
        paddingHorizontal: space(3),
        borderRadius: radius.control,
        borderWidth: 1,
        borderColor: on ? state.listening : color.raised,
        backgroundColor: on ? color.text : pressed ? color.press : color.raised,
        opacity: can ? 1 : 0.4,
      })}
    >
      {icon}
      <Text numberOfLines={1} style={{ color: on ? color.bg : color.text, fontFamily: on ? font.heavy : font.medium, ...type.body }}>
        {label}
      </Text>
      <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: on ? color.bg : color.dim }} />
    </Pressable>
  );
}

/** Listening and Speaking, independent of each other, always at the top of the page. */
export function IoSwitches({ io, can, flip }: { io: Io; can: { say: boolean; hear: boolean }; flip: (key: IoKey) => void }) {
  return (
    <View style={{ flexDirection: "row", gap: space(2), paddingHorizontal: space(3.5), paddingTop: space(3) }}>
      <Switch label={T.listening} on={io.listening && can.say} can={can.say} icon={<Speaker ink={io.listening && can.say ? color.bg : color.sub} />} onPress={() => flip("listening")} />
      <Switch label={T.speaking} on={io.speaking && can.hear} can={can.hear} icon={<MicIcon ink={io.speaking && can.hear ? color.bg : color.sub} />} onPress={() => flip("speaking")} />
    </View>
  );
}

/** A ring that breathes while the microphone is open. */
function Breath() {
  const reduce = useReducedMotion();
  const t = useSharedValue(0);
  useEffect(() => {
    if (reduce) return;
    t.value = withRepeat(withTiming(1, { duration: 1200, easing: Easing.out(Easing.quad) }), -1, false);
    return () => cancelAnimation(t);
  }, [reduce, t]);
  const ring = useAnimatedStyle(() => ({ opacity: 0.45 * (1 - t.value), transform: [{ scale: 1 + 0.5 * t.value }] }));
  return <Animated.View pointerEvents="none" style={[{ position: "absolute", width: 44, height: 44, borderRadius: 22, backgroundColor: state.listening }, ring]} />;
}

const refusal = (m: Mic): string | null =>
  m.phase === "refused" ? (m.always ? T.micBlockedForever : T.micBlocked) : m.phase === "unavailable" ? (m.why === "browser" ? T.micInsecure : T.micNone) : null;

export function ReplayButton({ playing, failed, onPress }: { playing: boolean; failed: boolean; onPress: () => void }) {
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: space(2) }}>
      {failed ? <Text accessibilityLiveRegion="polite" style={{ color: color.attention, fontFamily: font.regular, ...type.sub }}>{S.practice.replayFailed}</Text> : null}
      <Pressable
        onPress={onPress}
        accessibilityRole="button"
        accessibilityLabel={playing ? S.practice.replayStop : S.practice.replay}
        hitSlop={space(1)}
        style={({ pressed }) => ({
          width: 44,
          height: 44,
          borderRadius: 22,
          alignItems: "center",
          justifyContent: "center",
          backgroundColor: playing ? color.text : pressed ? color.hisLine : color.press,
        })}
      >
        {playing ? <Stop ink={color.bg} /> : <Speaker ink={color.sub} />}
      </Pressable>
    </View>
  );
}

/** The microphone button of an answer, and what it is doing, in words, while it listens. */
export function MicButton({ mic, said, onPress, onCancel, coachSaying }: { mic: Mic; said: "unheard" | "failed" | null; onPress: () => void; onCancel: () => void; coachSaying: boolean }) {
  const open = mic.phase === "asking" || mic.phase === "listening" || mic.phase === "thinking";
  const note = refusal(mic) ?? (said === "unheard" ? T.micUnheard : said === "failed" ? T.micFailed : null);
  const label = mic.phase === "listening" ? T.listening : mic.phase === "thinking" ? T.micHearing : mic.phase === "refused" ? T.micBlocked : T.micStart;
  const dead = mic.phase === "unavailable" || mic.phase === "thinking" || mic.phase === "asking";
  return (
    <View style={{ gap: space(2) }}>
      {note ? <Text style={{ color: color.attention, fontFamily: font.regular, ...type.sub }}>{note}</Text> : null}
      <View style={{ flexDirection: "row", alignItems: "center", gap: space(2) }}>
        <Pressable
          onPress={onPress}
          disabled={dead}
          accessibilityRole="button"
          accessibilityLabel={label}
          accessibilityState={{ busy: mic.phase === "thinking" || mic.phase === "asking", disabled: dead }}
          style={({ pressed }) => ({
            width: 44,
            height: 44,
            borderRadius: 22,
            alignItems: "center",
            justifyContent: "center",
            backgroundColor: mic.phase === "listening" ? state.listening : pressed ? color.hisLine : color.press,
            opacity: mic.phase === "unavailable" ? 0.4 : coachSaying ? 0.7 : 1,
          })}
        >
          {mic.phase === "listening" ? <Breath /> : null}
          {mic.phase === "thinking" || mic.phase === "asking" ? <ActivityIndicator size="small" color={state.listening} /> : mic.phase === "listening" ? <Stop ink={color.bg} /> : <MicIcon ink={color.sub} />}
        </Pressable>
        <View style={{ flex: 1, minWidth: 0 }}>
          <Text numberOfLines={2} style={{ color: open ? color.text : color.sub, fontFamily: open ? font.medium : font.regular, ...type.body }}>
            {mic.phase === "listening" ? mic.heard || T.listening : mic.phase === "thinking" ? mic.heard || T.micHearing : label}
          </Text>
        </View>
        {mic.phase === "listening" ? (
          <Pressable onPress={onPress} accessibilityRole="button" style={({ pressed }) => ({ minHeight: 44, justifyContent: "center", paddingHorizontal: space(4), borderRadius: radius.control, backgroundColor: pressed ? color.hisLine : color.text })}>
            <Text style={{ color: color.bg, fontFamily: font.heavy, ...type.body }}>{T.micDone}</Text>
          </Pressable>
        ) : null}
        {open && mic.phase !== "thinking" ? (
          <Pressable onPress={onCancel} accessibilityRole="button" style={({ pressed }) => ({ minHeight: 44, justifyContent: "center", paddingHorizontal: space(4), borderRadius: radius.control, backgroundColor: pressed ? color.press : color.raised })}>
            <Text style={{ color: color.text, fontFamily: font.medium, ...type.body }}>{T.micCancel}</Text>
          </Pressable>
        ) : null}
      </View>
    </View>
  );
}

/** Answer or Ask: where the one field sends what is typed in it. */
export function ModeSwitch({ ask, onChange }: { ask: boolean; onChange: (ask: boolean) => void }) {
  const one = (on: boolean, label: string, mode: boolean) => (
    <Pressable
      key={label}
      onPress={() => onChange(mode)}
      accessibilityRole="button"
      accessibilityState={{ selected: on }}
      style={{ minHeight: 44, justifyContent: "center", paddingHorizontal: space(3.5), borderRadius: radius.control, backgroundColor: on ? color.text : "transparent" }}
    >
      <Text style={{ color: on ? color.bg : color.sub, fontFamily: on ? font.heavy : font.medium, ...type.body }}>{label}</Text>
    </Pressable>
  );
  return <View style={{ flexDirection: "row", borderRadius: radius.control, backgroundColor: color.raised, padding: 0 }}>{[one(!ask, T.modeAnswer, false), one(ask, T.modeAsk, true)]}</View>;
}

