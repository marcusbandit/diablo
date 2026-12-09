import { useCallback, useEffect, useState } from "react";
import { AppState, PermissionsAndroid, Platform, Pressable, Text, View } from "react-native";
import Animated, { FadeIn } from "react-native-reanimated";

import { assist, type AssistStatus } from "../../modules/diablo-assist";
import { S } from "../strings";
import { color, font, motion, space, state, type } from "../tokens";
import { Mic } from "./Icon";

/** How often the ears' real state is read back while the toggle is on screen. */
const READ_MS = 1500;

export type EarsLook = "on" | "talking" | "trouble" | "off";

/** How long the ears may stay silent after being turned on before that counts as stopped. */
const START_MS = 5000;

/**
 * What the toggle shows, from what the phone's ears report, never from the last tap. Ears that
 * are turned on but report off have stopped (the system ended them, or the microphone went),
 * unless they were turned on a moment ago and have not reported yet.
 */
export function earsLook(st: Pick<AssistStatus, "wake" | "hearing">, justTurnedOn = false): EarsLook {
  if (!st.wake) return "off";
  if (st.hearing === "listening" || st.hearing === "starting") return "on";
  if (st.hearing === "paused") return "talking";
  if ((st.hearing === "off" || st.hearing === "") && justTurnedOn) return "on";
  return "trouble";
}

/** The phone's ears, read back now, when the app comes back, and every READ_MS. */
export function useEars(): [AssistStatus, () => void] {
  const [st, setSt] = useState<AssistStatus>(assist.status());
  const read = useCallback(() => setSt(assist.status()), []);
  useEffect(() => {
    const sub = AppState.addEventListener("change", (x) => x === "active" && read());
    const tick = setInterval(read, READ_MS);
    return () => {
      sub.remove();
      clearInterval(tick);
    };
  }, [read]);
  return [st, read];
}

/** Turns his phone's ears on or off; turning on asks for the microphone first when it must. */
export async function flipEars(st: AssistStatus): Promise<void> {
  if (!st.wake) {
    if (Platform.OS === "android" && Number(Platform.Version) >= 33) {
      await PermissionsAndroid.request(PermissionsAndroid.PERMISSIONS.POST_NOTIFICATIONS).catch(() => undefined);
    }
    const mic = st.mic || (await PermissionsAndroid.request(PermissionsAndroid.PERMISSIONS.RECORD_AUDIO).catch(() => "denied")) === "granted";
    if (!mic) return;
  }
  assist.setWake(!st.wake);
}

/**
 * One tap between listening and not, beside his face on Home. Filled in the listening colour
 * while the ears hear, hollow with a slash when they are off, ringed in attention when they are
 * on but cannot hear. The state comes from the ears themselves.
 */
export function EarsToggle() {
  const [st, read] = useEars();
  const [busy, setBusy] = useState(false);
  const [turnedOnAt, setTurnedOnAt] = useState(0);
  useEffect(() => {
    if (!turnedOnAt) return;
    const t = setTimeout(() => setTurnedOnAt(0), START_MS);
    return () => clearTimeout(t);
  }, [turnedOnAt]);
  if (!assist.available) return null;
  const look = earsLook(st, turnedOnAt > 0);
  const on = look !== "off";
  const fill = look === "on" || look === "talking" ? state.listening : "transparent";
  const ink = look === "on" || look === "talking" ? color.bg : look === "trouble" ? color.attention : color.dim;
  const ring = look === "trouble" ? color.attention : look === "off" ? color.line : state.listening;
  const word = S.ears[look];
  return (
    <Pressable
      onPress={async () => {
        if (busy) return;
        setBusy(true);
        await flipEars(st);
        setTurnedOnAt(st.wake ? 0 : Date.now());
        read();
        setTimeout(read, 600);
        setBusy(false);
      }}
      accessibilityRole="switch"
      accessibilityState={{ checked: on, busy }}
      accessibilityLabel={S.ears.label}
      accessibilityValue={{ text: word }}
      hitSlop={space(1.5)}
      style={({ pressed }) => ({
        flexDirection: "row",
        alignItems: "center",
        gap: space(1),
        height: 32,
        paddingLeft: space(2),
        paddingRight: space(3),
        borderRadius: 16,
        borderWidth: 1.5,
        borderColor: ring,
        backgroundColor: fill,
        opacity: pressed || busy ? 0.7 : 1,
      })}
    >
      <View style={{ width: 22, height: 24, transform: [{ scale: 0.75 }] }}>
        <Mic ink={ink} />
        {on ? null : <View style={{ position: "absolute", left: 1, top: 10, width: 22, height: 2, borderRadius: 1, backgroundColor: ink, transform: [{ rotate: "-45deg" }] }} />}
      </View>
      <Animated.View key={look} entering={FadeIn.duration(motion.glide)}>
        <Text style={{ color: ink, fontFamily: font.medium, ...type.small, fontWeight: "600" }}>{word}</Text>
      </Animated.View>
    </Pressable>
  );
}
