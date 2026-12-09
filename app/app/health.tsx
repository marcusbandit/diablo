import { router, useFocusEffect } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useCallback, useEffect, useState } from "react";
import { AppState, BackHandler, Pressable, ScrollView, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { health, lastDay, type HealthDay, type HealthStatus } from "../modules/diablo-health";
import { reportPhone, syncHealth } from "../src/healthSync";
import { MoodBlock } from "../src/MoodBlock";
import { healthIntro } from "../src/platform";
import { S } from "../src/strings";
import { color, font, radius, space, state, type } from "../src/tokens";

type Phase = "ask" | "partial" | "done" | "denied" | "missing";

const GREEN = { fill: state.speaking, ink: "#0c1f15" };
const ORANGE = { fill: color.attention, ink: color.attentionInk };

function phaseOf(status: HealthStatus | null, asked: boolean): Phase {
  if (!status) return "ask";
  if (status.sdk !== "available") return "missing";
  if (status.all && status.location === "always") return "done";
  if (status.kinds.length > 0 || status.location !== "none") return "partial";
  return asked ? "denied" : "ask";
}

function Gain({ title, question, answer }: { title: string; question: string; answer?: string | null }) {
  return (
    <View style={{ width: "100%", gap: space(1), minWidth: 0 }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space(2.5) }}>
        <Text style={{ color: color.dim, fontFamily: font.medium, ...type.sub, width: 72 }}>{title}</Text>
        <View style={{ flex: 1, minWidth: 0, backgroundColor: color.mine, borderRadius: radius.field, paddingHorizontal: space(3), paddingVertical: space(1.5) }}>
          <Text style={{ color: color.mineInk, fontFamily: font.regular, ...type.sub }}>{question}</Text>
        </View>
      </View>
      {answer ? (
        <View style={{ marginLeft: 72 + space(2.5), backgroundColor: color.his, borderRadius: radius.field, paddingHorizontal: space(3), paddingVertical: space(1.5) }}>
          <Text style={{ color: color.text, fontFamily: font.regular, ...type.sub }}>{answer}</Text>
        </View>
      ) : null}
    </View>
  );
}

function Card({ title, value, button, onPress, tone }: { title: string; value: string; button: string; onPress: () => void; tone: { fill: string; ink: string } }) {
  return (
    <View style={{ backgroundColor: color.raised, borderRadius: radius.field, padding: space(3.5), gap: space(3), width: "100%", minWidth: 0 }}>
      <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: space(2) }}>
        <Text style={{ color: color.text, fontFamily: font.display, ...type.title, flexShrink: 1 }}>{title}</Text>
        <Text style={{ color: color.sub, fontFamily: font.medium, ...type.sub, flexShrink: 1, textAlign: "right" }}>{value}</Text>
      </View>
      <Pressable onPress={onPress} accessibilityRole="button" style={({ pressed }) => ({ backgroundColor: tone.fill, borderRadius: radius.field, paddingVertical: space(2.5), alignItems: "center", opacity: pressed ? 0.85 : 1 })}>
        <Text style={{ color: tone.ink, fontFamily: font.heavy, ...type.body }}>{button}</Text>
      </Pressable>
    </View>
  );
}

/**
 * Health Connect and location, introduced: what Diablo can tell him once he may read them, then a card
 * for each ask with its own button, checked on the way back. A partial yes is a yes; the rest can wait.
 * Later leaves it, and Settings keeps the way back here.
 */
export default function Health() {
  const insets = useSafeAreaInsets();
  const [status, setStatus] = useState<HealthStatus | null>(null);
  const [day, setDay] = useState<HealthDay | null>(null);
  const [asked, setAsked] = useState<{ hc: number | null; loc: string | null }>({ hc: null, loc: null });
  const phase = phaseOf(status, asked.hc !== null || asked.loc !== null);

  const read = useCallback(async () => {
    const now = await health.status().catch(() => null);
    if (!now) return;
    setStatus(now);
    if (now.kinds.length > 0) {
      setDay((d) => d ?? lastDay(now));
      const fresh = await syncHealth(true);
      if (fresh) setDay(fresh);
    }
    if (now.location !== "none") void reportPhone(true);
  }, []);

  useEffect(() => {
    void read();
    const sub = AppState.addEventListener("change", (s) => s === "active" && void read());
    return () => sub.remove();
  }, [read]);

  const leave = useCallback(() => {
    void healthIntro.mark();
    if (router.canGoBack()) router.back();
    else router.replace("/");
  }, []);

  useFocusEffect(
    useCallback(() => {
      const sub = BackHandler.addEventListener("hardwareBackPress", () => {
        leave();
        return true;
      });
      return () => sub.remove();
    }, [leave]),
  );

  const kinds = status?.kinds.length ?? 0;
  const total = status?.total ?? 0;
  const hcState = !status || status.sdk !== "available" ? "missing" : kinds === 0 ? "off" : status.all ? "all" : "some";
  const locState = status?.location ?? "none";

  const hc = async () => {
    if (hcState === "missing") {
      health.openStore();
      return;
    }
    if (hcState === "all" || asked.hc === kinds) {
      health.openSettings();
      return;
    }
    setAsked((a) => ({ ...a, hc: kinds }));
    try {
      setStatus(await health.request());
    } catch {
    }
    void read();
  };

  const location = async () => {
    if (locState === "always" || asked.loc === locState) {
      health.openAppSettings();
      return;
    }
    setAsked((a) => ({ ...a, loc: locState }));
    try {
      setStatus(await health.requestLocation(locState === "while_using"));
    } catch {
    }
    void read();
  };

  const tone = phase === "denied" || phase === "missing" ? ORANGE : GREEN;
  const face = phase === "done" ? "delighted" : phase === "ask" ? "expectant" : phase === "partial" ? "delighted" : "sorry";
  const hcValue = hcState === "all" ? S.health.hc.all : hcState === "some" ? S.health.hc.some(kinds, total) : S.health.hc.off;
  const hcButton = hcState === "missing" ? S.health.hc.get : hcState === "all" ? S.health.hc.manage : hcState === "some" ? S.health.hc.rest : asked.hc !== null ? S.health.hc.open : S.health.hc.allow;
  const locValue = locState === "always" ? S.health.loc.always : locState === "while_using" ? S.health.loc.whileUsing : S.health.loc.off;
  const locButton = locState === "always" ? S.health.loc.manage : locState === "while_using" ? S.health.loc.alwaysButton : asked.loc !== null ? S.health.loc.open : S.health.loc.allow;
  const anything = kinds > 0 || locState !== "none";

  return (
    <View style={{ flex: 1, backgroundColor: color.bg }}>
      <StatusBar style="dark" />
      <MoodBlock mood={{ ...tone, face, line: null, headline: S.health.headline[phase] }} label={S.health.label} height={190} inset={insets.top} onBack={leave} backLabel={S.back} />
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ flexGrow: 1, padding: space(3.5), paddingBottom: space(3.5) + insets.bottom, gap: space(4), alignItems: "center" }}>
        <View style={{ backgroundColor: color.raised, borderRadius: radius.field, padding: space(3.5), gap: space(2.5), width: "100%", maxWidth: 420 }}>
          {S.health.gains.map((g, i) => (
            <Gain key={g.title} title={g.title} question={g.question} answer={i === 3 && day?.steps != null ? S.health.steps(day.steps) : null} />
          ))}
        </View>
        <View style={{ gap: space(2.5), width: "100%", maxWidth: 420 }}>
          <Card title={S.health.hc.title} value={hcValue} button={hcButton} onPress={() => void hc()} tone={hcState === "missing" ? ORANGE : GREEN} />
          <Card title={S.health.loc.title} value={locValue} button={locButton} onPress={() => void location()} tone={GREEN} />
        </View>
        <View style={{ width: "100%", maxWidth: 420 }}>
          <Pressable onPress={leave} accessibilityRole="button" style={{ alignItems: "center", paddingVertical: space(2) }}>
            <Text style={{ color: color.sub, fontFamily: font.medium, ...type.body }}>{anything ? S.health.next : S.health.later}</Text>
          </Pressable>
        </View>
      </ScrollView>
    </View>
  );
}
