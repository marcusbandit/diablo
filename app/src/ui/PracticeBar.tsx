import { useEffect, useState } from "react";
import { ActivityIndicator, Pressable, Text, TextInput, View } from "react-native";
import Animated, { cancelAnimation, Easing, useAnimatedStyle, useReducedMotion, useSharedValue, withRepeat, withTiming } from "react-native-reanimated";

import { type Io, type IoKey, type Mic } from "../practiceIO";
import { S } from "../strings";
import { color, font, radius, space, state, type } from "../tokens";
import { ArrowUp, MicLine, Speaker, Stop } from "./Icon";

const T = S.practice.io;

function Switch({ label, on, can, icon, onPress }: { label: string; on: boolean; can: boolean; icon: (ink: string) => React.ReactNode; onPress: () => void }) {
  return (
    <Pressable
      onPress={onPress}
      disabled={!can}
      accessibilityRole="switch"
      accessibilityLabel={label}
      accessibilityState={{ checked: on, disabled: !can }}
      style={({ pressed }) => ({
        minHeight: 44,
        flexDirection: "row",
        alignItems: "center",
        gap: space(1.5),
        paddingLeft: space(2.5),
        paddingRight: space(3.5),
        borderRadius: radius.control,
        borderWidth: 1.5,
        borderColor: on ? state.listening : color.line,
        backgroundColor: on || pressed ? color.press : "transparent",
        opacity: can ? 1 : 0.4,
      })}
    >
      <View>
        {icon(on ? state.listening : color.dim)}
        {on ? null : <View style={{ position: "absolute", left: 10, top: -1, width: 2, height: 24, borderRadius: 1, backgroundColor: color.dim, borderColor: color.bg, transform: [{ rotate: "-45deg" }] }} />}
      </View>
      <Text numberOfLines={1} style={{ color: on ? color.text : color.sub, fontFamily: font.medium, ...type.body }}>
        {label}
      </Text>
    </Pressable>
  );
}

export function IoSwitches({ io, can, flip }: { io: Io; can: { say: boolean; hear: boolean }; flip: (key: IoKey) => void }) {
  return (
    <View style={{ flexDirection: "row", gap: space(2) }}>
      <Switch label={T.listening} on={io.listening && can.say} can={can.say} icon={(ink) => <Speaker ink={ink} />} onPress={() => flip("listening")} />
      <Switch label={T.speaking} on={io.speaking && can.hear} can={can.hear} icon={(ink) => <MicLine ink={ink} />} onPress={() => flip("speaking")} />
    </View>
  );
}

const ROUND = 40;

function Breath() {
  const reduce = useReducedMotion();
  const t = useSharedValue(0);
  useEffect(() => {
    if (reduce) return;
    t.value = withRepeat(withTiming(1, { duration: 1200, easing: Easing.out(Easing.quad) }), -1, false);
    return () => cancelAnimation(t);
  }, [reduce, t]);
  const ring = useAnimatedStyle(() => ({ opacity: 0.45 * (1 - t.value), transform: [{ scale: 1 + 1.1 * t.value }] }));
  return (
    <View style={{ width: ROUND, height: ROUND, alignItems: "center", justifyContent: "center" }}>
      <Animated.View pointerEvents="none" style={[{ position: "absolute", width: 14, height: 14, borderRadius: 7, backgroundColor: color.bg }, ring]} />
      <View style={{ width: 14, height: 14, borderRadius: 7, backgroundColor: color.bg }} />
    </View>
  );
}

const refusal = (m: Mic): string | null =>
  m.phase === "refused" ? (m.always ? T.micBlockedForever : T.micBlocked) : m.phase === "unavailable" ? (m.why === "browser" ? T.micInsecure : T.micNone) : null;

export function ReplayButton({ playing, failed, plain, onPress }: { playing: boolean; failed: boolean; plain?: boolean; onPress: () => void }) {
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
          backgroundColor: playing ? color.text : pressed ? color.hisLine : plain ? "transparent" : color.press,
        })}
      >
        {playing ? <Stop ink={color.bg} /> : <Speaker ink={color.sub} />}
      </Pressable>
    </View>
  );
}

const TAIL = 110;
const tailOf = (text: string) => (text.length > TAIL ? `…${text.slice(-TAIL)}` : text);

function Round({ label, onPress, fill, disabled, busy, children }: { label: string; onPress: () => void; fill: string; disabled?: boolean; busy?: boolean; children: React.ReactNode }) {
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ busy, disabled }}
      hitSlop={space(1)}
      style={({ pressed }) => ({ width: ROUND, height: ROUND, borderRadius: ROUND / 2, alignItems: "center", justifyContent: "center", backgroundColor: fill, opacity: pressed ? 0.7 : 1 })}
    >
      {children}
    </Pressable>
  );
}

export type AnswerBarProps = {
  draft: string;
  onDraft: (text: string) => void;
  onSend: () => void;
  busy: boolean;
  mic: Mic;
  said: "unheard" | "failed" | null;
  onMic: () => void;
  onCancel: () => void;
  lead: boolean;
  onFocused?: (on: boolean) => void;
};

export function AnswerBar({ draft, onDraft, onSend, busy, mic, said, onMic, onCancel, lead, onFocused }: AnswerBarProps) {
  const [focused, setFocused] = useState(false);
  useEffect(() => onFocused?.(focused), [focused, onFocused]);
  useEffect(() => () => onFocused?.(false), [onFocused]);
  const recording = mic.phase === "listening";
  const working = mic.phase === "asking" || mic.phase === "thinking";
  const note = refusal(mic) ?? (said === "unheard" ? T.micUnheard : said === "failed" ? T.micFailed : null);
  const ready = !!draft.trim() && !busy;
  const pill = { minHeight: ROUND + 2 * space(1.5), flexDirection: "row", alignItems: "center", gap: space(1), padding: space(1.5) - 1, borderRadius: radius.composer, borderWidth: 1 } as const;
  return (
    <View style={{ gap: space(2) }}>
      {note ? (
        <Text accessibilityLiveRegion="polite" style={{ paddingHorizontal: space(4), color: color.attention, fontFamily: font.regular, ...type.sub }}>
          {note}
        </Text>
      ) : null}
      {recording ? (
        <View style={{ ...pill, backgroundColor: state.listening, borderColor: state.listening }}>
          <Breath />
          <Text accessibilityLiveRegion="polite" numberOfLines={4} style={{ flex: 1, minWidth: 0, color: color.bg, fontFamily: font.medium, ...type.body }}>
            {tailOf(mic.heard) || T.micRecording}
          </Text>
          <Pressable onPress={onCancel} accessibilityRole="button" hitSlop={space(1)} style={({ pressed }) => ({ height: ROUND, justifyContent: "center", paddingHorizontal: space(3), opacity: pressed ? 0.6 : 1 })}>
            <Text style={{ color: color.bg, fontFamily: font.heavy, ...type.body }}>{T.micCancel}</Text>
          </Pressable>
          <Round label={T.micDone} onPress={onMic} fill={color.bg}>
            <ArrowUp ink={state.listening} />
          </Round>
        </View>
      ) : working ? (
        <View style={{ ...pill, backgroundColor: color.raised, borderColor: color.hisLine }}>
          <View style={{ width: ROUND, height: ROUND, alignItems: "center", justifyContent: "center" }}>
            <ActivityIndicator size="small" color={state.listening} />
          </View>
          <Text numberOfLines={4} style={{ flex: 1, minWidth: 0, color: color.sub, fontFamily: font.regular, ...type.body }}>
            {mic.phase === "thinking" ? tailOf(mic.heard) || T.micHearing : T.micStart}
          </Text>
        </View>
      ) : (
        <View style={{ ...pill, backgroundColor: color.raised, borderColor: focused ? color.hisLine : color.line }}>
          <TextInput
            value={draft}
            onChangeText={onDraft}
            onSubmitEditing={onSend}
            onFocus={() => setFocused(true)}
            onBlur={() => setFocused(false)}
            submitBehavior="submit"
            returnKeyType="send"
            autoCapitalize="none"
            autoCorrect={false}
            placeholder={S.practice.placeholder}
            placeholderTextColor={color.dim}
            accessibilityLabel={S.practice.placeholder}
            style={{ flex: 1, minWidth: 0, height: ROUND, paddingHorizontal: space(3), paddingVertical: 0, color: color.text, fontFamily: font.regular, ...type.chat, lineHeight: undefined }}
          />
          {mic.phase !== "off" ? (
            <Round label={T.micStart} onPress={onMic} disabled={mic.phase === "unavailable"} fill={lead && !draft ? color.text : color.press}>
              <MicLine ink={mic.phase === "unavailable" ? color.dim : lead && !draft ? color.bg : color.sub} />
            </Round>
          ) : null}
          {draft.trim() || mic.phase === "off" ? (
            <Round label={S.practice.send} onPress={onSend} disabled={!ready} fill={ready ? color.text : color.press}>
              <ArrowUp ink={ready ? color.bg : color.dim} />
            </Round>
          ) : null}
        </View>
      )}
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

