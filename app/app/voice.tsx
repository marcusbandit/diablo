import { router } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useEffect, useRef, useState } from "react";
import { AppState, PermissionsAndroid, Platform, Pressable, Text, View } from "react-native";
import Animated, { FadeIn, FadeOut, useReducedMotion, useSharedValue, withTiming } from "react-native-reanimated";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { assist, type TalkNow } from "../modules/diablo-assist";
import { Ink } from "../modules/diablo-ink";
import { useSplit } from "../src/layout";
import { steady } from "../src/markdown";
import { S } from "../src/strings";
import { color, font, space, state as stateColor, type } from "../src/tokens";
import { Faded } from "../src/ui/Faded";
import { Cross, Mic, Speaker, SpeakerOff, TextLines } from "../src/ui/Icon";
import { Markdown } from "../src/ui/Markdown";
import { VoiceDots } from "../src/ui/VoiceDots";
import { setTextOnly, useTextOnly } from "../src/useAloud";

/** A beat after he stops speaking before he listens again, so his own last word is not heard. */
const AGAIN_MS = 450;
const LEVEL_MS = 50;
const READ_MS = 2000;
const PER_CHAR_MS = 50;
const MOST_READ_MS = 10_000;
const ROUND = 64;

const leave = () => (router.canGoBack() ? router.back() : router.replace("/"));

async function micReady(): Promise<boolean> {
  if (Platform.OS !== "android") return false;
  if (assist.status().mic) return true;
  return (await PermissionsAndroid.request(PermissionsAndroid.PERMISSIONS.RECORD_AUDIO)) === "granted";
}

/**
 * Talking with him by voice, full screen: four dots that listen, think and speak, what he heard
 * under them as it grows, rising into the dots and fading there, and his reply after it, drawn
 * as in the chat and scrolling inside its area. He listens again by himself after each reply, until the cross
 * or back ends it.
 */
export default function Voice() {
  const insets = useSafeAreaInsets();
  const split = useSplit();
  const [now, setNow] = useState<TalkNow>(assist.talk.now());
  const level = useSharedValue(0);
  const last = useRef(now.phase);
  const open = useRef(true);
  const quiet = useTextOnly();
  const quietly = useRef(quiet);
  quietly.current = quiet;
  const still = useReducedMotion();
  const [lastReply, setLastReply] = useState("");
  const [loud, setLoud] = useState(() => assist.route.speaker());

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
    if (now.reply && now.phase !== "listening" && now.phase !== "trouble") setLastReply(now.reply);
  }, [now.reply, now.phase]);

  useEffect(() => {
    const was = last.current;
    last.current = now.phase;
    if (was !== "speaking" || now.phase !== "resting") return;
    const timer = setTimeout(() => open.current && assist.talk.now().phase === "resting" && assist.talk.hear(), quietly.current ? Math.min(READ_MS + now.reply.length * PER_CHAR_MS, MOST_READ_MS) : AGAIN_MS);
    return () => clearTimeout(timer);
  }, [now.phase]);

  const queued = now.phase === "thinking" && Boolean(now.queued);
  const tap = () => {
    if (now.phase === "listening") assist.talk.finish();
    else if (now.phase === "speaking") assist.talk.stopSpeaking();
    else if (now.phase !== "thinking" || queued) void micReady().then((ok) => ok && assist.talk.hear());
  };

  const flipSpeaker = () => {
    const next = !loud;
    setLoud(next);
    assist.route.setSpeaker(next);
  };

  const listening = now.phase === "listening";
  const heard = listening || (now.phase === "thinking" && !now.reply) ? now.heard : "";
  const kept = quiet && !heard && (listening || now.phase === "resting") ? lastReply : "";
  const reply = listening ? kept : now.reply || kept;
  const words = heard || reply;
  const hearing = Boolean(heard);
  const growing = now.phase === "thinking" || now.phase === "speaking";
  const what = hearing ? "heard" : now.phase === "trouble" ? "trouble" : "reply";

  return (
    <View style={{ flex: 1, flexDirection: split ? "row" : "column", backgroundColor: color.voice, paddingTop: insets.top, paddingBottom: insets.bottom + space(6) }}>
      <StatusBar style="light" />
      <Pressable onPress={tap} accessibilityRole="button" accessibilityLabel={S.state[now.phase]} style={{ flex: split ? 1 : 0.7, alignItems: "center", justifyContent: split ? "center" : "flex-end" }}>
        <VoiceDots doing={now.phase} level={level} size={30} />
      </Pressable>
      <View style={{ flex: 1 }}>
      <View style={{ flex: 1, justifyContent: split ? "center" : "flex-end", paddingHorizontal: space(8) }}>
        <View style={{ flex: 1, maxHeight: split ? 520 : undefined, width: "100%", maxWidth: 560, alignSelf: "center", marginBottom: space(4) }}>
          {words ? (
            <Animated.View key={what} entering={FadeIn.duration(220)} exiting={FadeOut.duration(160)} style={{ flex: 1 }}>
              <Faded bg={color.voice} follow={hearing} grows={what === "reply" && growing} start={what === "trouble" ? words : ""}>
                {hearing ? (
                  <Pressable onPress={tap} style={{ flexGrow: 1 }}>
                    <Text style={{ color: queued ? color.dim : color.text, fontFamily: font.body, ...type.voice, textAlign: "center" }}>{words}</Text>
                  </Pressable>
                ) : now.phase === "trouble" ? (
                  <Text style={{ color: stateColor.trouble, fontFamily: font.body, ...type.chat, textAlign: "center" }}>{words}</Text>
                ) : (
                  <Pressable onPress={tap} style={{ flexGrow: 1 }}>
                    <Ink live={growing} still={still}>
                      <Markdown text={growing ? steady(words) : words} live={growing} />
                    </Ink>
                  </Pressable>
                )}
              </Faded>
            </Animated.View>
          ) : (
            <Pressable onPress={tap} style={{ flex: 1, justifyContent: "center" }}>
              <Text style={{ color: color.dim, fontFamily: font.body, ...type.body, textAlign: "center" }}>{S.state[now.phase]}</Text>
            </Pressable>
          )}
        </View>
        <View style={{ flexDirection: "row", justifyContent: "center", gap: space(6), marginHorizontal: -space(4) }}>
          <Pressable
            onPress={tap}
            disabled={now.phase === "thinking" && !queued}
            accessibilityRole="button"
            accessibilityLabel={listening ? S.voice.send : S.voice.listen}
            style={({ pressed }) => ({ width: ROUND, height: ROUND, borderRadius: ROUND / 2, alignItems: "center", justifyContent: "center", backgroundColor: listening ? color.text : color.raised, opacity: now.phase === "thinking" && !queued ? 0.4 : pressed ? 0.75 : 1 })}
          >
            <Mic ink={listening ? color.bg : color.text} />
          </Pressable>
          {assist.available ? (
            <Pressable
              onPress={() => setTextOnly(!quiet)}
              accessibilityRole="switch"
              accessibilityLabel={S.textOnly}
              accessibilityState={{ checked: quiet }}
              style={({ pressed }) => ({ width: ROUND, height: ROUND, borderRadius: ROUND / 2, alignItems: "center", justifyContent: "center", backgroundColor: quiet ? stateColor.listening : color.raised, opacity: pressed ? 0.75 : 1 })}
            >
              <TextLines ink={quiet ? color.bg : color.text} />
            </Pressable>
          ) : null}
          {assist.available ? (
            <Pressable
              onPress={flipSpeaker}
              disabled={quiet}
              accessibilityRole="switch"
              accessibilityLabel={S.voice.speaker}
              accessibilityState={{ checked: loud, disabled: quiet }}
              accessibilityValue={{ text: loud ? S.voice.speakerOn : S.voice.speakerOff }}
              style={({ pressed }) => ({ width: ROUND, height: ROUND, borderRadius: ROUND / 2, alignItems: "center", justifyContent: "center", backgroundColor: loud && !quiet ? stateColor.speaking : color.raised, opacity: quiet ? 0.4 : pressed ? 0.75 : 1 })}
            >
              {loud && !quiet ? <Speaker ink={color.bg} /> : <SpeakerOff ink={color.text} />}
            </Pressable>
          ) : null}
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
    </View>
  );
}
