import { useEffect, useState } from "react";
import { ActivityIndicator, Platform, Pressable, Text, TextInput, View } from "react-native";
import Animated, { cancelAnimation, Easing, useAnimatedStyle, useReducedMotion, useSharedValue, withRepeat, withTiming } from "react-native-reanimated";

import { type Io, type IoKey, type Mic } from "../practiceIO";
import { S } from "../strings";
import { color, font, radius, space, state, type } from "../tokens";
import { ArrowUp, MicLine, Speaker, Stop, Wave } from "./Icon";
import { Tip } from "./Tip";

const T = S.practice.io;

/** A switch that wears its state's colour when on (listening blue, speaking green) and is a quiet outline when off. */
function Switch({ label, on, can, ink, icon, onPress }: { label: string; on: boolean; can: boolean; ink: string; icon: (ink: string) => React.ReactNode; onPress: () => void }) {
  return (
    <Tip
      onPress={onPress}
      disabled={!can}
      role="switch"
      selected={on}
      label={label}
      tip={`${label}: ${on ? T.on : T.off}`}
      tint={false}
      below
      style={({ pressed, hovered }) => ({
        minHeight: 44,
        flexDirection: "row",
        alignItems: "center",
        gap: space(1.5),
        paddingLeft: space(2.5),
        paddingRight: space(3.5),
        borderRadius: radius.control,
        borderWidth: 1.5,
        borderColor: on ? ink : hovered ? color.hisLine : color.line,
        backgroundColor: on ? `${ink}26` : pressed || hovered ? color.press : "transparent",
        opacity: can ? 1 : 0.4,
      })}
    >
      {icon(on ? ink : color.sub)}
      <Text numberOfLines={1} style={{ color: on ? color.text : color.sub, fontFamily: font.medium, ...type.body }}>
        {label}
      </Text>
    </Tip>
  );
}

export function IoSwitches({ io, can, flip }: { io: Io; can: { say: boolean; hear: boolean }; flip: (key: IoKey) => void }) {
  if (Platform.OS === "ios" && !can.say && !can.hear) return null;
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(2) }}>
      <Switch label={T.listening} on={io.listening && can.say} can={can.say} ink={state.listening} icon={(ink) => <Speaker ink={ink} />} onPress={() => flip("listening")} />
      <Switch label={T.speaking} on={io.speaking && can.hear} can={can.hear} ink={state.speaking} icon={(ink) => <MicLine ink={ink} />} onPress={() => flip("speaking")} />
      <Switch label={T.handsFree} on={io.handsFree && can.hear} can={can.hear} ink={state.thinking} icon={(ink) => <Wave ink={ink} />} onPress={() => flip("handsFree")} />
    </View>
  );
}

/** A small button beside the field, with a dot in the colour its answer leads to: Hint yellow, Don't know red. */
export function DotButton({ label, dot, tip, onPress, disabled }: { label: string; dot: string; tip?: string; onPress: () => void; disabled?: boolean }) {
  return (
    <Tip
      onPress={onPress}
      disabled={disabled}
      label={label}
      tip={tip}
      tint={false}
      style={({ pressed, hovered }) => ({
        height: ROUND,
        flexDirection: "row",
        alignItems: "center",
        gap: space(1.5),
        paddingHorizontal: space(3),
        borderRadius: ROUND / 2,
        backgroundColor: pressed || hovered ? color.hisLine : color.press,
        opacity: disabled ? 0.4 : 1,
      })}
    >
      <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: dot }} />
      <Text numberOfLines={1} style={{ color: color.text, fontFamily: font.medium, ...type.sub }}>
        {label}
      </Text>
    </Tip>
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
  /** Buttons that answer for him, in the bar's one row while nothing is typed. */
  aside?: React.ReactNode;
  /** Takes the field, so a key can put him there. */
  field?: React.Ref<React.ComponentRef<typeof TextInput>>;
  /** A spoken answer written out and about to be sent: Cancel puts it in the field, Send now sends it. */
  held?: { text: string; cancel: () => void; send: () => void } | null;
};

export function AnswerBar({ draft, onDraft, onSend, busy, mic, said, onMic, onCancel, lead, onFocused, aside, field, held }: AnswerBarProps) {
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
      {held ? (
        <View style={{ ...pill, backgroundColor: state.thinking, borderColor: state.thinking }}>
          <Text accessibilityLiveRegion="polite" numberOfLines={4} style={{ flex: 1, minWidth: 0, paddingLeft: space(3), color: color.bg, fontFamily: font.medium, ...type.body }}>
            {tailOf(held.text)}
          </Text>
          <Pressable onPress={held.cancel} accessibilityRole="button" hitSlop={space(1)} style={({ pressed }) => ({ height: ROUND, justifyContent: "center", paddingHorizontal: space(3), opacity: pressed ? 0.6 : 1 })}>
            <Text style={{ color: color.bg, fontFamily: font.heavy, ...type.body }}>{T.micCancel}</Text>
          </Pressable>
          <Round label={T.micDone} onPress={held.send} fill={color.bg}>
            <ArrowUp ink={state.thinking} />
          </Round>
        </View>
      ) : recording ? (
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
            ref={field}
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
          {aside && !draft ? <View style={{ flexDirection: "row", gap: space(1.5) }}>{aside}</View> : null}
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
