import { router, useLocalSearchParams, useFocusEffect } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useCallback, useEffect, useState } from "react";
import { BackHandler, Image, Keyboard, Platform, Pressable, Text, TextInput, View } from "react-native";
import Animated, { FadeIn, FadeOut, SlideInLeft, SlideInRight, useSharedValue, withRepeat, withSequence, withTiming } from "react-native-reanimated";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { face } from "../src/faces";
import { useSplit } from "../src/layout";
import { BarButton } from "../src/MoodBlock";
import { welcome } from "../src/platform";
import { S } from "../src/strings";
import { color, font, radius, space, type } from "../src/tokens";
import { Chip } from "../src/ui/Ask";
import { Cross } from "../src/ui/Icon";
import { VoiceDots } from "../src/ui/VoiceDots";
import { engine, useEngine } from "../src/useEngine";

type Page = "chat" | "voice" | "today" | "pair";

/** What the app does here. Talking to him is not on the iPhone yet. */
const TOUR: Page[] = Platform.OS === "ios" ? ["chat", "today"] : ["chat", "voice", "today"];

/** A small conversation, the way it will look: his words on the canvas, yours in a bubble. */
function ChatPreview() {
  const bubble = { alignSelf: "flex-end", backgroundColor: color.mine, borderRadius: radius.bubble, paddingHorizontal: space(4), paddingVertical: space(2.5), maxWidth: "80%" } as const;
  const text = { color: color.text, fontFamily: font.body, ...type.chat } as const;
  return (
    <View style={{ width: "100%", maxWidth: 360, gap: space(5) }}>
      <View style={bubble}>
        <Text style={text}>Turn the desk lamp blue</Text>
      </View>
      <Text style={text}>Done, sir. The desk lamp is blue.</Text>
      <View style={bubble}>
        <Text style={text}>Remind me to call the vet at five</Text>
      </View>
      <Text style={text}>Set for 17:00 today.</Text>
    </View>
  );
}

/** The four dots listening to a voice that comes and goes. */
function VoicePreview() {
  const level = useSharedValue(0);
  useEffect(() => {
    level.value = withRepeat(withSequence(withTiming(0.7, { duration: 380 }), withTiming(0.15, { duration: 300 }), withTiming(0.5, { duration: 260 }), withTiming(0.05, { duration: 520 })), -1, false);
  }, [level]);
  return <VoiceDots doing="listening" level={level} size={30} />;
}

/** The drawer's sections with what each holds, invented. */
function TodayPreview() {
  const rows: [string, string][] = [
    [S.glance.reminders, S.glance.in(S.glance.unit.min(25))],
    [S.glance.groceries, `4 ${S.glance.toBuy}`],
    [S.glance.work, S.tasks.working(2)],
    [S.rooms.workout, S.drawer.sets(12)],
  ];
  return (
    <View style={{ width: "100%", maxWidth: 360, backgroundColor: color.surface, borderRadius: radius.card, padding: space(2) }}>
      {rows.map(([label, value]) => (
        <View key={label} style={{ height: 52, flexDirection: "row", alignItems: "center", paddingHorizontal: space(3), gap: space(3) }}>
          <Text style={{ flex: 1, color: color.text, fontFamily: font.body, fontWeight: "500", ...type.row }}>{label}</Text>
          <Text style={{ color: color.dim, fontFamily: font.body, ...type.sub }}>{value}</Text>
        </View>
      ))}
    </View>
  );
}

function Pair() {
  const [code, setCode] = useState("");
  const s = useEngine((x) => ({ link: x.link, pairing: x.pairing }));
  const pair = () => {
    if (!code.trim()) return;
    // An iPhone keeps its keyboard up, over the button that comes next, and has no back to close it.
    if (Platform.OS === "ios") Keyboard.dismiss();
    void engine.pairFrom(code.trim());
  };
  return (
    <View style={{ width: "100%", maxWidth: 360, gap: space(3) }}>
      <Image source={face("expectant")} style={{ width: 72, height: 72, tintColor: color.hisLine, alignSelf: "center", marginBottom: space(4) }} accessibilityIgnoresInvertColors />
      {s.pairing.confirm ? (
        <View style={{ gap: space(3), alignItems: "center" }}>
          <Text style={{ color: color.text, fontFamily: font.body, ...type.body, textAlign: "center" }}>{S.pairing.ask(s.pairing.confirm.host)}</Text>
          <View style={{ flexDirection: "row", gap: space(3) }}>
            <Chip label={S.pairing.yes} strong onPress={() => void engine.confirmHost(true)} />
            <Chip label={S.pairing.no} onPress={() => void engine.confirmHost(false)} />
          </View>
        </View>
      ) : null}
      <TextInput
        value={code}
        onChangeText={(t) => setCode(/[:/]/.test(t) ? t : t.toUpperCase())}
        placeholder={S.welcome.code}
        placeholderTextColor={color.dim}
        accessibilityLabel={S.welcome.pair}
        autoCapitalize={/[:/]/.test(code) ? "none" : "characters"}
        autoCorrect={false}
        lineBreakModeIOS="head"
        onSubmitEditing={pair}
        style={{ height: 56, borderRadius: radius.field, backgroundColor: color.raised, borderWidth: 1, borderColor: color.line, paddingHorizontal: space(4), color: color.text, fontFamily: font.body, fontSize: 20, letterSpacing: 2, textAlign: "center" }}
      />
      <Pressable
        onPress={pair}
        disabled={!code.trim() || s.pairing.working}
        accessibilityRole="button"
        style={({ pressed }) => ({ height: 52, borderRadius: 26, alignItems: "center", justifyContent: "center", backgroundColor: code.trim() ? color.text : color.press, opacity: pressed ? 0.8 : 1 })}
      >
        <Text style={{ color: code.trim() ? color.bg : color.dim, fontFamily: font.body, fontWeight: "600", ...type.row }}>{s.pairing.working ? S.pairing.working : S.welcome.pairButton}</Text>
      </Pressable>
      {s.pairing.error ? <Text style={{ color: color.attention, fontFamily: font.body, ...type.body, textAlign: "center" }}>{s.pairing.error}</Text> : null}
    </View>
  );
}

/**
 * The first launch: what he is for, one idea a page, each shown the way it will look, then
 * pairing this phone with the hub. Every step can be left for later; Settings opens it again.
 */
export default function Welcome() {
  const insets = useSafeAreaInsets();
  const split = useSplit();
  const { again } = useLocalSearchParams<{ again?: string }>();
  const link = useEngine((s) => s.link);
  // Pairing shows only once the hub has said this phone is not known: while the link is still
  // starting a paired phone looks the same as a new one. Once shown, the page stays.
  const [pairShown, setPairShown] = useState(false);
  const pages: Page[] = link === "unpaired" || link === "refused" || pairShown ? [...TOUR, "pair"] : TOUR;
  const [at, setAt] = useState(0);
  const [dir, setDir] = useState(1);
  const page = pages[Math.min(at, pages.length - 1)];
  useEffect(() => {
    if (page === "pair") setPairShown(true);
  }, [page]);
  const paired = page === "pair" && link === "online";

  const leave = useCallback(() => {
    void welcome.mark();
    if (router.canGoBack()) router.back();
    else router.replace("/");
  }, []);
  const step = useCallback(
    (by: number) => {
      const next = at + by;
      if (next < 0 || next >= pages.length) return leave();
      setDir(by);
      setAt(next);
    },
    [at, pages.length, leave],
  );

  // Only while it is the page in front: a welcome left under another page must not take back.
  useFocusEffect(
    useCallback(() => {
      const sub = BackHandler.addEventListener("hardwareBackPress", () => {
        step(-1);
        return true;
      });
      return () => sub.remove();
    }, [step]),
  );

  const title = paired ? S.welcome.paired : S.welcome[page];
  const last = at === pages.length - 1;
  const showLater = page === "pair" && !paired;

  return (
    <View style={{ flex: 1, backgroundColor: color.bg, paddingTop: insets.top, paddingBottom: insets.bottom + space(4) }}>
      <StatusBar style="light" />
      <View style={{ height: 56, flexDirection: "row", alignItems: "center", justifyContent: "space-between", paddingHorizontal: space(1.5) }}>
        <View style={{ flexDirection: "row", gap: space(1.5), paddingHorizontal: space(3.5) }}>
          {pages.map((p, i) => (
            <View key={p} style={{ width: i === at ? 18 : 6, height: 6, borderRadius: 3, backgroundColor: i === at ? color.text : color.press }} />
          ))}
        </View>
        {again ? (
          <BarButton onPress={leave} label={S.welcome.close}>
            <Cross ink={color.text} size={16} />
          </BarButton>
        ) : null}
      </View>
      <View style={{ flex: 1, flexDirection: split ? "row" : "column" }}>
        <Animated.View key={page} entering={(dir > 0 ? SlideInRight : SlideInLeft).duration(280)} exiting={FadeOut.duration(120)} style={{ flex: 1, alignItems: "center", justifyContent: "center", paddingHorizontal: space(6) }}>
          {page === "chat" ? <ChatPreview /> : page === "voice" ? <VoicePreview /> : page === "today" ? <TodayPreview /> : <Pair />}
        </Animated.View>
        <View style={{ flex: split ? 1 : 0, justifyContent: "center", paddingHorizontal: space(6) }}>
          <Animated.Text key={title} entering={FadeIn.duration(200)} style={{ color: color.text, fontFamily: font.display, ...type.head, fontSize: 30, lineHeight: 36, textAlign: "center", marginBottom: space(8) }}>
            {title}
          </Animated.Text>
          <View style={{ gap: space(2), width: "100%", maxWidth: 420, alignSelf: "center" }}>
            {page !== "pair" || paired ? (
              <Pressable
                onPress={() => step(1)}
                accessibilityRole="button"
                style={({ pressed }) => ({ height: 52, borderRadius: 26, alignItems: "center", justifyContent: "center", backgroundColor: color.text, opacity: pressed ? 0.85 : 1 })}
              >
                <Text style={{ color: color.bg, fontFamily: font.body, fontWeight: "600", ...type.row }}>{last ? S.welcome.start : S.welcome.next}</Text>
              </Pressable>
            ) : null}
            {showLater ? (
              <Pressable onPress={leave} accessibilityRole="button" style={({ pressed }) => ({ height: 48, alignItems: "center", justifyContent: "center", borderRadius: 24, backgroundColor: pressed ? color.press : "transparent" })}>
                <Text style={{ color: color.sub, fontFamily: font.body, fontWeight: "500", ...type.row }}>{S.welcome.later}</Text>
              </Pressable>
            ) : null}
          </View>
        </View>
      </View>
    </View>
  );
}
