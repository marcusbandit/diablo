import { router, useFocusEffect } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useCallback, useEffect, useState } from "react";
import { AppState, BackHandler, Pressable, ScrollView, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { health, lastDay, type HealthDay, type HealthStatus } from "../modules/diablo-health";
import { syncHealth } from "../src/healthSync";
import { MoodBlock } from "../src/MoodBlock";
import { healthIntro } from "../src/platform";
import { S } from "../src/strings";
import { color, font, radius, space, state, type } from "../src/tokens";
import { bubble } from "../src/ui/Bubble";
import { engine, useEngine } from "../src/useEngine";

type Phase = "ask" | "done" | "denied" | "missing";

const GREEN = { fill: state.speaking, ink: "#0c1f15" };
const ORANGE = { fill: color.attention, ink: color.attentionInk };

function phaseOf(status: HealthStatus | null, asked: boolean): Phase {
  if (!status) return "ask";
  if (status.sdk !== "available") return "missing";
  if (status.granted.length > 0) return "done";
  return asked ? "denied" : "ask";
}

function Stat({ label, value, dim }: { label: string; value: string; dim?: boolean }) {
  return (
    <View style={{ width: "50%", paddingVertical: space(2), paddingRight: space(2), minWidth: 0 }}>
      <Text style={{ color: color.dim, fontFamily: font.medium, ...type.sub }}>{label}</Text>
      <Text style={{ color: dim ? color.dim : color.text, fontFamily: font.display, ...type.title }}>{value}</Text>
    </View>
  );
}

/** Today as he will see it: the question he can ask, and the numbers Diablo answers from. */
function Preview({ day, eaten }: { day: HealthDay | null; eaten: number | null }) {
  const burned = day?.total_kcal ?? null;
  const net = burned != null && eaten != null ? eaten - burned : null;
  return (
    <View style={{ backgroundColor: color.raised, borderRadius: radius.field, padding: space(3.5), gap: space(3), width: "100%", maxWidth: 420, alignSelf: "center" }}>
      <View style={[bubble(true, true), { alignSelf: "flex-end", maxWidth: "88%", backgroundColor: color.mine }]}>
        <Text style={{ color: color.mineInk, fontFamily: font.regular, ...type.chat }}>{S.health.question}</Text>
      </View>
      {burned != null && eaten != null ? (
        <View style={[bubble(false, true), { alignSelf: "flex-start", maxWidth: "88%", backgroundColor: color.his }]}>
          <Text style={{ color: color.text, fontFamily: font.regular, ...type.chat }}>{S.health.answer(burned, eaten)}</Text>
        </View>
      ) : null}
      <View style={{ flexDirection: "row", flexWrap: "wrap" }}>
        <Stat label={S.health.eaten} value={eaten != null ? S.health.kcal(eaten) : S.health.unknown} dim={eaten == null} />
        <Stat label={S.health.burned} value={burned != null ? S.health.kcal(burned) : S.health.unknown} dim={burned == null} />
        <Stat label={S.health.net} value={net != null ? S.health.kcal(net) : S.health.unknown} dim={net == null} />
        <Stat label={S.health.steps} value={day?.steps != null ? S.health.count(day.steps) : S.health.unknown} dim={day?.steps == null} />
      </View>
    </View>
  );
}

/**
 * Health Connect, introduced: what Diablo can tell him once he may read it (today's eaten beside a
 * burned that waits for the yes), then Health Connect's own page for the four reads, checked on the
 * way back. Later leaves it; Settings keeps the way back here.
 */
export default function Health() {
  const insets = useSafeAreaInsets();
  const [status, setStatus] = useState<HealthStatus | null>(null);
  const [day, setDay] = useState<HealthDay | null>(null);
  const [eaten, setEaten] = useState<number | null>(null);
  const [asked, setAsked] = useState(false);
  const link = useEngine((s) => s.link);
  const phase = phaseOf(status, asked);

  const read = useCallback(async () => {
    const now = await health.status().catch(() => null);
    if (!now) return;
    setStatus(now);
    if (now.granted.length > 0) {
      setDay((d) => d ?? lastDay(now));
      const fresh = await syncHealth(true);
      if (fresh) {
        setDay(fresh);
        if (fresh.eaten_kcal != null) setEaten(fresh.eaten_kcal);
      }
    }
  }, []);

  useEffect(() => {
    if (link !== "online") return;
    void engine.eaten().then((kcal) => kcal != null && setEaten((e) => e ?? kcal));
  }, [link]);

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

  const act = async () => {
    if (phase === "done") return leave();
    if (phase === "missing") {
      health.openStore();
      return;
    }
    if (phase === "denied") {
      health.openSettings();
      return;
    }
    try {
      const now = await health.request();
      setStatus(now);
      if (now.granted.length > 0) void read();
    } catch {
      void read();
    }
    setAsked(true);
  };

  const tone = phase === "denied" || phase === "missing" ? ORANGE : GREEN;
  const headline = { ask: S.health.ask, done: S.health.done, denied: S.health.denied, missing: S.health.missing }[phase];
  const face = phase === "done" ? "delighted" : phase === "ask" ? "expectant" : "sorry";
  const button = { ask: S.health.allow, done: S.health.next, denied: S.health.open, missing: S.health.get }[phase];

  return (
    <View style={{ flex: 1, backgroundColor: color.bg }}>
      <StatusBar style="dark" />
      <MoodBlock mood={{ ...tone, face, line: null, headline }} label={S.health.label} height={190} inset={insets.top} onBack={leave} backLabel={S.back} />
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ flexGrow: 1, padding: space(3.5), paddingBottom: space(3.5) + insets.bottom, gap: space(4) }}>
        <View style={{ flex: 1, justifyContent: "center" }}>
          <Preview day={day} eaten={eaten} />
        </View>
        {phase === "ask" ? (
          <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", justifyContent: "center", gap: space(1.5) }}>
            {(status?.backgroundAvailable ? S.health.clicksBackground : S.health.clicks).map((c, i) => (
              <View key={`${c}-${i}`} style={{ flexDirection: "row", alignItems: "center", gap: space(1.5) }}>
                {i > 0 ? <Text style={{ color: color.dim, fontFamily: font.medium, ...type.sub }}>{S.health.then}</Text> : null}
                <Text style={{ color: color.text, fontFamily: font.medium, ...type.sub, backgroundColor: color.raised, borderRadius: radius.control, paddingHorizontal: space(2), paddingVertical: space(1) }}>{c}</Text>
              </View>
            ))}
          </View>
        ) : null}
        <View style={{ gap: space(1), width: "100%", maxWidth: 420, alignSelf: "center" }}>
          <Pressable onPress={() => void act()} accessibilityRole="button" style={({ pressed }) => ({ backgroundColor: tone.fill, borderRadius: radius.field, paddingVertical: space(3), alignItems: "center", opacity: pressed ? 0.85 : 1 })}>
            <Text style={{ color: tone.ink, fontFamily: font.heavy, ...type.body }}>{button}</Text>
          </Pressable>
          {phase === "done" ? null : (
            <Pressable onPress={leave} accessibilityRole="button" style={{ alignItems: "center", paddingVertical: space(2) }}>
              <Text style={{ color: color.sub, fontFamily: font.medium, ...type.body }}>{S.health.later}</Text>
            </Pressable>
          )}
        </View>
      </ScrollView>
    </View>
  );
}
