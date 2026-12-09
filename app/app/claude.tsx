import { router } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useEffect, useRef, useState } from "react";
import { ScrollView, Text, TextInput, View } from "react-native";
import { useReanimatedKeyboardAnimation } from "react-native-keyboard-controller";
import Animated, { useAnimatedStyle } from "react-native-reanimated";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useAsks } from "../src/answers";
import { doing } from "../src/engine/derive";
import type { Failed } from "../src/engine/engine";
import { useSplit } from "../src/layout";
import { mood } from "../src/mood";
import { MoodBlock } from "../src/MoodBlock";
import { opener } from "../src/opener";
import { S } from "../src/strings";
import { color, font, radius, space, tone, type } from "../src/tokens";
import { Chip } from "../src/ui/Ask";
import { engine, useEngine } from "../src/useEngine";
import { cause } from "../src/engine/hubload";

const back = () => (router.canGoBack() ? router.back() : router.replace("/"));

/** Where the sign-in stands on this page. */
type Step = { at: "start" } | { at: "opening" } | { at: "code"; url: string } | { at: "checking"; url: string } | { at: "done" };

const say = (f: Failed) => (f.status === 0 ? S.claude.offline : f.status === 409 ? S.claude.expired : S.claude.failed(f.error));

/**
 * Signs Claude in again on the hub: open the sign-in page the hub starts, approve there, paste the
 * code the page shows. The hub does the rest; Gemini answers until it is done.
 */
export default function ClaudeSignIn() {
  const insets = useSafeAreaInsets();
  const split = useSplit();
  const s = useEngine((x) => x);
  const asks = useAsks();
  const m = mood(doing(s, false), asks.length, s.link, cause(s.hubWatch, Date.now()));
  const auth = s.claude;
  const [step, setStep] = useState<Step>(() => (auth?.signing_in && auth.url ? { at: "code", url: auth.url } : { at: "start" }));
  const [code, setCode] = useState("");
  const [error, setError] = useState<{ text: string; status: number } | null>(null);
  const live = useRef(true);

  useEffect(() => {
    live.current = true;
    void engine.refreshClaude();
    return () => {
      live.current = false;
    };
  }, []);

  useEffect(() => {
    if (step.at === "start" && !error && auth?.signing_in && auth.url) setStep({ at: "code", url: auth.url });
  }, [auth?.signing_in, auth?.url, step.at, error]);

  const keyboard = useReanimatedKeyboardAnimation();
  const lift = useAnimatedStyle(() => ({ paddingBottom: -keyboard.height.value }));

  const open = async () => {
    const page = opener();
    setError(null);
    setStep({ at: "opening" });
    const out = await engine.claudeLogin();
    if (!live.current) return page.drop();
    if ("error" in out) {
      page.drop();
      setError({ text: say(out), status: out.status });
      setStep({ at: "start" });
      return;
    }
    page.go(out.url);
    setStep({ at: "code", url: out.url });
  };

  const confirm = async () => {
    if (step.at !== "code" || !code.trim()) return;
    const url = step.url;
    setError(null);
    setStep({ at: "checking", url });
    const out = await engine.claudeCode(code);
    if (!live.current) return;
    if ("error" in out) {
      setError({ text: say(out), status: out.status });
      // A refused code ends setup-token on the hub, so only a new sign-in can follow.
      const over = out.status === 400 || out.status === 409;
      setStep(over ? { at: "start" } : { at: "code", url });
      if (over) setCode("");
      return;
    }
    setCode("");
    setStep(out.needed ? { at: "code", url } : { at: "done" });
  };

  const status =
    step.at === "done" ? S.claude.done : step.at === "opening" ? S.claude.opening : step.at === "checking" ? S.claude.checking : !auth ? (s.link === "online" ? null : S.claude.unknown) : auth.needed ? S.claude.needed : S.claude.fine;
  const offline = s.link !== "online";
  const withCode = step.at === "code" || step.at === "checking";
  const busy = step.at === "opening" || step.at === "checking";

  return (
    <Animated.View style={[{ flex: 1, backgroundColor: color.bg }, split ? null : lift]}>
      <StatusBar style={m.fill === color.attention ? "dark" : "light"} />
      <MoodBlock mood={{ ...m, headline: S.claude.title }} label={S.claude.label} height={118} inset={insets.top} onBack={back} backLabel={S.back} />
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: space(3.5), paddingTop: space(5), paddingBottom: space(6) + insets.bottom, gap: space(4) }} keyboardShouldPersistTaps="handled">
        {status ? <Text style={{ color: step.at === "done" ? tone.ok : busy ? color.sub : color.text, fontFamily: font.medium, ...type.body }}>{status}</Text> : null}
        {error ? <Text style={{ color: color.attention, fontFamily: font.regular, ...type.body }}>{error.text}</Text> : null}

        {step.at === "done" ? (
          <View style={{ flexDirection: "row" }}>
            <Chip label={S.claude.close} strong onPress={back} />
          </View>
        ) : withCode ? (
          <View style={{ gap: space(3), maxWidth: 520 }}>
            <TextInput
              value={code}
              onChangeText={setCode}
              onSubmitEditing={() => void confirm()}
              editable={step.at === "code"}
              autoFocus
              autoCapitalize="none"
              autoCorrect={false}
              autoComplete="off"
              spellCheck={false}
              returnKeyType="done"
              placeholder={S.claude.code}
              placeholderTextColor={color.dim}
              accessibilityLabel={S.claude.code}
              style={{ backgroundColor: color.raised, borderRadius: radius.field, paddingHorizontal: space(3), paddingVertical: space(3), color: color.text, fontFamily: font.medium, ...type.chat, opacity: step.at === "checking" ? 0.6 : 1 }}
            />
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(3) }}>
              <Chip label={error && error.status !== 409 ? S.claude.again : S.claude.confirm} strong disabled={busy || offline || !code.trim()} onPress={() => void confirm()} />
              <Chip label={S.claude.openAgain} disabled={busy} onPress={() => opener().go(step.url)} />
            </View>
          </View>
        ) : (
          <View style={{ flexDirection: "row" }}>
            <Chip
              label={error ? (error.status === 400 || error.status === 409 ? S.claude.startOver : S.claude.again) : S.claude.open}
              strong={Boolean(auth?.needed) || Boolean(error)}
              disabled={busy || offline}
              onPress={() => void open()}
            />
          </View>
        )}
      </ScrollView>
    </Animated.View>
  );
}
