import { router } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useEffect, useRef, useState } from "react";
import { AppState, PermissionsAndroid, Platform, Pressable, ScrollView, Text, View } from "react-native";
import Animated, { FadeIn, FadeOut, useSharedValue, withTiming } from "react-native-reanimated";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { assist, type TalkNow } from "../modules/diablo-assist";
import { useSplit } from "../src/layout";
import { S } from "../src/strings";
import { color, font, space, state as stateColor, type } from "../src/tokens";
import { Cross, Mic } from "../src/ui/Icon";
import { VoiceDots } from "../src/ui/VoiceDots";

/** A beat after he stops speaking before he listens again, so his own last word is not heard. */
const AGAIN_MS = 450;
const LEVEL_MS = 50;
const ROUND = 64;

const leave = () => (router.canGoBack() ? router.back() : router.replace("/"));

async function micReady(): Promise<boolean> {
  if (Platform.OS !== "android") return false;
  if (assist.status().mic) return true;
  return (await PermissionsAndroid.request(PermissionsAndroid.PERMISSIONS.RECORD_AUDIO)) === "granted";
}

/**
 * Talking with him by voice, full screen: four dots that listen, think and speak, what he heard
 * under them, his reply after it. He listens again by himself after each reply, until the cross
 * or back ends it.
 */
export default function Voice() {
  const insets = useSafeAreaInsets();
  const split = useSplit();
  const [now, setNow] = useState<TalkNow>(assist.talk.now());
  const level = useSharedValue(0);
  const last = useRef(now.phase);
  const open = useRef(true);

  useEffect(() => {
    const sub = assist.talk.watch(setNow);
    void micReady().then((ok) => {
      if (open.current && ok) assist.talk.hear();
      else if (open.current) setNow({ phase: "trouble", heard: "", reply: S.voice.mic, asks: false });
    });
    const tick = setInterval(() => {
      level.value = withTiming(Math.min(1, assist.talk.level()), { duration: LEVEL_MS * 1.6 });
    }, LEVEL_MS);
    const away = AppState.addEventListener("change", (x) => x === "background" && assist.talk.quiet());
    return () => {
      open.current = false;
      sub.remove();
      away.remove();
      clearInterval(tick);
      assist.talk.quiet();
    };
  }, [level]);

  useEffect(() => {
    const was = last.current;
    last.current = now.phase;
    if (was !== "speaking" || now.phase !== "resting") return;
    const timer = setTimeout(() => open.current && assist.talk.now().phase === "resting" && assist.talk.hear(), AGAIN_MS);
    return () => clearTimeout(timer);
  }, [now.phase]);

  const tap = () => {
    if (now.phase === "listening") assist.talk.finish();
    else if (now.phase === "speaking") assist.talk.stopSpeaking();
    else if (now.phase !== "thinking") void micReady().then((ok) => ok && assist.talk.hear());
  };

  const listening = now.phase === "listening";
  const words = now.phase === "speaking" || now.phase === "resting" || now.phase === "trouble" ? now.reply : now.heard;
  const tone = now.phase === "trouble" ? stateColor.trouble : now.phase === "speaking" || now.phase === "resting" ? color.sub : color.text;

  return (
    <View style={{ flex: 1, flexDirection: split ? "row" : "column", backgroundColor: color.voice, paddingTop: insets.top, paddingBottom: insets.bottom + space(6) }}>
      <StatusBar style="light" />
      <Pressable onPress={tap} accessibilityRole="button" accessibilityLabel={S.state[now.phase]} style={{ flex: 1, alignItems: "center", justifyContent: "center" }}>
        <VoiceDots doing={now.phase} level={level} size={30} />
      </Pressable>
      <View style={{ flex: split ? 1 : 0, justifyContent: "center", paddingHorizontal: space(8) }}>
        <Pressable onPress={tap} style={{ height: space(44), width: "100%", maxWidth: 560, alignSelf: "center", marginBottom: space(6) }}>
          {words ? (
            <Animated.View key={`${now.phase === "listening" || now.phase === "thinking" ? "heard" : "reply"}`} entering={FadeIn.duration(220)} exiting={FadeOut.duration(160)} style={{ flex: 1 }}>
              <ScrollView contentContainerStyle={{ flexGrow: 1, justifyContent: "flex-start" }} showsVerticalScrollIndicator={false}>
                <Text style={{ color: tone, fontFamily: font.body, ...type.voice, textAlign: "center" }}>{words}</Text>
              </ScrollView>
            </Animated.View>
          ) : (
            <Text style={{ color: color.dim, fontFamily: font.body, ...type.body, textAlign: "center" }}>{S.state[now.phase]}</Text>
          )}
        </Pressable>
        <View style={{ flexDirection: "row", justifyContent: "center", gap: space(10) }}>
          <Pressable
            onPress={tap}
            disabled={now.phase === "thinking"}
            accessibilityRole="button"
            accessibilityLabel={listening ? S.voice.send : S.voice.listen}
            style={({ pressed }) => ({ width: ROUND, height: ROUND, borderRadius: ROUND / 2, alignItems: "center", justifyContent: "center", backgroundColor: listening ? color.text : color.raised, opacity: now.phase === "thinking" ? 0.4 : pressed ? 0.75 : 1 })}
          >
            <Mic ink={listening ? color.bg : color.text} />
          </Pressable>
          <Pressable
            onPress={leave}
            accessibilityRole="button"
            accessibilityLabel={S.voice.end}
            style={({ pressed }) => ({ width: ROUND, height: ROUND, borderRadius: ROUND / 2, alignItems: "center", justifyContent: "center", backgroundColor: color.raised, opacity: pressed ? 0.75 : 1 })}
          >
            <Cross ink={color.text} size={20} />
          </Pressable>
        </View>
      </View>
    </View>
  );
}
