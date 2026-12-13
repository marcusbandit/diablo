import { router, useFocusEffect } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useCallback, useEffect, useState } from "react";
import { AppState, BackHandler, Pressable, ScrollView, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { health, type HealthStatus } from "../modules/diablo-health";
import { syncHealth } from "../src/healthSync";
import { type Meal, type MealSync, readMeals, readMealSync } from "../src/meals";
import { MoodBlock } from "../src/MoodBlock";
import { mealsIntro } from "../src/platform";
import { S } from "../src/strings";
import { color, font, radius, space, state, type } from "../src/tokens";
import { engine, useEngine } from "../src/useEngine";

type Phase = "ask" | "done" | "denied" | "missing";

const T = S.mealSync;
const GREEN = { fill: state.speaking, ink: "#0c1f15" };
const ORANGE = { fill: color.attention, ink: color.attentionInk };
const QUIET = { fill: color.press, ink: color.text };
const SHOWN = 3;

const clock = (ts: number) => new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });

function Card({ title, value, children }: { title: string; value?: string; children: React.ReactNode }) {
  return (
    <View style={{ backgroundColor: color.raised, borderRadius: radius.field, padding: space(3.5), gap: space(3), width: "100%", minWidth: 0 }}>
      <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: space(2) }}>
        <Text style={{ color: color.text, fontFamily: font.display, ...type.title, flexShrink: 1 }}>{title}</Text>
        {value ? <Text style={{ color: color.sub, fontFamily: font.medium, ...type.sub, flexShrink: 1, textAlign: "right" }}>{value}</Text> : null}
      </View>
      {children}
    </View>
  );
}

function Go({ text, onPress, tone }: { text: string; onPress: () => void; tone: { fill: string; ink: string } }) {
  return (
    <Pressable onPress={onPress} accessibilityRole="button" style={({ pressed }) => ({ backgroundColor: tone.fill, borderRadius: radius.field, paddingVertical: space(2.5), alignItems: "center", opacity: pressed ? 0.85 : 1 })}>
      <Text style={{ color: tone.ink, fontFamily: font.heavy, ...type.body }}>{text}</Text>
    </Pressable>
  );
}

function Count({ label, value }: { label: string; value: string }) {
  return (
    <View style={{ flex: 1, minWidth: 0 }}>
      <Text style={{ color: color.dim, fontFamily: font.medium, ...type.sub }}>{label}</Text>
      <Text style={{ color: color.text, fontFamily: font.display, ...type.title }}>{value}</Text>
    </View>
  );
}

/**
 * Google Health, introduced: his latest meals as they will stand there, the one ask this needs, how
 * many have gone each way once he said yes, and Google Health's own switch, which only he can turn on.
 * Later leaves it, and the Meals room keeps the way back here.
 */
export default function MealSyncIntro() {
  const insets = useSafeAreaInsets();
  const tick = useEngine((s) => s.panelTick.meals ?? 0);
  const [status, setStatus] = useState<HealthStatus | null>(null);
  const [latest, setLatest] = useState<Meal[]>([]);
  const [counts, setCounts] = useState<MealSync | null>(null);
  const [asked, setAsked] = useState(false);
  const allowed = !!status?.mealsWrite && status.mealsRead;
  const missing = !!status && status.sdk !== "available";
  const phase: Phase = missing ? "missing" : allowed ? "done" : asked ? "denied" : "ask";

  const count = useCallback(() => void engine.mealSync().then((x) => setCounts(readMealSync(x)), () => undefined), []);

  const read = useCallback(async () => {
    const now = await health.status().catch(() => null);
    if (!now) return;
    setStatus(now);
    if (!now.mealsWrite) return;
    await syncHealth(true);
    count();
  }, [count]);

  useEffect(() => {
    void read();
    const sub = AppState.addEventListener("change", (s) => s === "active" && void read());
    return () => sub.remove();
  }, [read]);

  useEffect(() => {
    void engine.panel("meals").then((got) => setLatest((readMeals(got)?.meals ?? []).filter((m) => !m.app).slice(0, SHOWN)), () => undefined);
  }, [tick]);

  useEffect(() => {
    if (allowed) count();
  }, [allowed, tick, count]);

  const moving = allowed && (!counts || counts.waiting > 0);
  useEffect(() => {
    if (!moving) return;
    const every = setInterval(count, 2000);
    return () => clearInterval(every);
  }, [moving, count]);

  const leave = useCallback(() => {
    void mealsIntro.mark();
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

  const allow = async () => {
    if (missing) return void health.openStore();
    if (allowed || asked) return void health.openSettings();
    setAsked(true);
    try {
      setStatus(await health.requestMeals());
    } catch {
    }
    void read();
  };

  const tone = phase === "denied" || phase === "missing" ? ORANGE : GREEN;
  const face = phase === "done" ? "delighted" : phase === "ask" ? "expectant" : "sorry";

  return (
    <View style={{ flex: 1, backgroundColor: color.bg }}>
      <StatusBar style="light" />
      <MoodBlock mood={{ ...tone, face, line: null, headline: T.headline[phase] }} label={T.label} height={190} inset={insets.top} onBack={leave} backLabel={S.back} />
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ flexGrow: 1, padding: space(3.5), paddingBottom: space(3.5) + insets.bottom, gap: space(2.5), alignItems: "center" }}>
        <View style={{ width: "100%", maxWidth: 420, gap: space(2.5) }}>
          {latest.length ? (
            <Card title={T.inGoogle}>
              <View style={{ gap: space(2) }}>
                {latest.map((m) => (
                  <View key={m.id} style={{ flexDirection: "row", alignItems: "baseline", gap: space(3) }}>
                    <Text style={{ width: 44, color: color.dim, fontFamily: font.medium, ...type.sub }}>{clock(m.ts)}</Text>
                    <Text style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.medium, ...type.body }}>{m.what}</Text>
                    {m.kcal !== null ? <Text style={{ color: color.sub, fontFamily: font.medium, ...type.sub }}>{`${m.kcal} kcal`}</Text> : null}
                  </View>
                ))}
              </View>
            </Card>
          ) : null}
          <Card title={T.step.diablo} value={!allowed ? T.notAllowed : status?.mealsWater ? T.allowed : T.noWater}>
            {allowed && counts ? (
              <View style={{ flexDirection: "row", gap: space(3) }}>
                <Count label={T.sent} value={T.of(counts.written, counts.logged)} />
                <Count label={T.received} value={String(counts.read)} />
              </View>
            ) : null}
            <Go text={missing ? T.get : allowed ? T.manage : asked ? T.openHealthConnect : T.allow} onPress={() => void allow()} tone={allowed ? QUIET : tone} />
          </Card>
          <Card title={T.step.google}>
            <View style={{ gap: space(1.5) }}>
              {T.clicks.map((c, i) => (
                <View key={c} style={{ flexDirection: "row", alignItems: "center", gap: space(2.5) }}>
                  <Text style={{ width: 16, color: color.dim, fontFamily: font.medium, ...type.sub, textAlign: "right" }}>{i + 1}</Text>
                  <Text style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.medium, ...type.body }}>{c}</Text>
                </View>
              ))}
            </View>
            <Go text={T.openGoogle} onPress={() => void health.openGoogleHealth()} tone={allowed ? GREEN : QUIET} />
          </Card>
          <Pressable onPress={leave} accessibilityRole="button" style={{ alignItems: "center", paddingVertical: space(2) }}>
            <Text style={{ color: color.sub, fontFamily: font.medium, ...type.body }}>{allowed ? T.done : T.later}</Text>
          </Pressable>
        </View>
      </ScrollView>
    </View>
  );
}
