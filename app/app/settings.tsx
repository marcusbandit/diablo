import { router } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useCallback, useEffect, useState } from "react";
import { AppState, PermissionsAndroid, Platform, ScrollView, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { assist } from "../modules/diablo-assist";
import { health, type HealthStatus } from "../modules/diablo-health";
import { useAsks } from "../src/answers";
import { doing } from "../src/engine/derive";
import { mood } from "../src/mood";
import { MoodBlock } from "../src/MoodBlock";
import { S } from "../src/strings";
import { color, font, space, type } from "../src/tokens";
import { Chip } from "../src/ui/Ask";
import { UpdateOffer } from "../src/ui/Update";
import { engine, useEngine } from "../src/useEngine";
import { updates, useUpdate } from "../src/useUpdate";

/** How long ago a report went out: 4 min, 2 h. */
function since(ts: number): string {
  const minutes = Math.max(0, Math.floor((Date.now() / 1000 - ts) / 60));
  return minutes < 60 ? S.live.minutes(minutes) : S.live.hours(Math.floor(minutes / 60));
}

const back = () => (router.canGoBack() ? router.back() : router.replace("/"));

/** The installed version, Check for updates with what it found, and Claude's sign-in on the hub. */
export default function Settings() {
  const insets = useSafeAreaInsets();
  const s = useEngine((x) => x);
  const asks = useAsks();
  const m = mood(doing(s, false), asks.length, s.link);
  const u = useUpdate();
  const installed = u.installed;
  const busy = u.phase === "checking" || u.phase === "downloading";
  const status =
    u.phase === "checking" && !u.release ? S.settings.checking : u.phase === "current" ? S.settings.current : u.phase === "offline" ? S.settings.offline : null;
  const claude = s.claude;
  const [ears, setEars] = useState(assist.status());
  const readEars = useCallback(() => setEars(assist.status()), []);
  useEffect(() => {
    const sub = AppState.addEventListener("change", (x) => x === "active" && readEars());
    const tick = setInterval(readEars, 2000);
    return () => {
      sub.remove();
      clearInterval(tick);
    };
  }, [readEars]);
  const toggleEars = async () => {
    if (!ears.wake) {
      if (Platform.OS === "android" && Number(Platform.Version) >= 33) {
        await PermissionsAndroid.request(PermissionsAndroid.PERMISSIONS.POST_NOTIFICATIONS);
      }
      const mic = ears.mic || (await PermissionsAndroid.request(PermissionsAndroid.PERMISSIONS.RECORD_AUDIO)) === "granted";
      if (!mic) return readEars();
    }
    assist.setWake(!ears.wake);
    readEars();
  };

  useEffect(() => {
    void engine.refreshClaude();
  }, []);

  const [body, setBody] = useState<HealthStatus | null>(null);
  useEffect(() => {
    if (!health.available) return;
    const readBody = () => void health.status().then(setBody, () => undefined);
    readBody();
    const sub = AppState.addEventListener("change", (x) => x === "active" && readBody());
    return () => sub.remove();
  }, []);
  const bodyOn = !!body && body.sdk === "available" && body.granted.length > 0;
  const bodyLine = !body ? null : body.sdk !== "available" ? S.health.absent : bodyOn ? S.health.connected(body.lastSync ? since(body.lastSync) : null) : S.health.off;

  return (
    <View style={{ flex: 1, backgroundColor: color.bg }}>
      <StatusBar style={m.fill === color.attention ? "dark" : "light"} />
      <MoodBlock mood={{ ...m, headline: S.settings.title }} label={S.settings.label} height={118} inset={insets.top} onBack={back} backLabel={S.back} />
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: space(3.5), paddingTop: space(5), paddingBottom: space(4) + insets.bottom, gap: space(4) }}>
        <View style={{ flexDirection: "row", alignItems: "baseline", gap: space(3) }}>
          <Text style={{ flex: 1, color: color.text, fontFamily: font.medium, fontSize: 16, lineHeight: 21 }}>{S.settings.version}</Text>
          <Text style={{ color: color.sub, fontFamily: font.regular, ...type.body }}>{installed ? S.settings.build(installed.name, installed.code) : S.settings.web}</Text>
        </View>
        {installed ? (
          <>
            <View style={{ height: 1, backgroundColor: color.line }} />
            {u.release ? <UpdateOffer u={u} /> : null}
            {status ? <Text style={{ color: color.sub, fontFamily: font.regular, ...type.body }}>{status}</Text> : null}
            <View style={{ flexDirection: "row" }}>
              <Chip label={S.settings.check} disabled={busy || s.link !== "online"} onPress={() => void updates.check(true)} />
            </View>
          </>
        ) : null}
        {assist.available ? (
          <>
            <View style={{ height: 1, backgroundColor: color.line }} />
            <View style={{ flexDirection: "row", alignItems: "baseline", gap: space(3) }}>
              <Text style={{ flex: 1, color: color.text, fontFamily: font.medium, fontSize: 16, lineHeight: 21 }}>{S.settings.wake}</Text>
              <Text style={{ color: ears.wake && ears.hearing !== "listening" && ears.hearing !== "paused" ? color.attention : color.sub, fontFamily: font.regular, ...type.body }}>
                {ears.wake ? S.settings.hearing[ears.hearing] ?? S.settings.hearing.starting : S.settings.wakeOff}
              </Text>
            </View>
            <View style={{ flexDirection: "row" }}>
              <Chip label={ears.wake ? S.settings.wakeStop : S.settings.wakeOn} strong={!ears.wake} onPress={() => void toggleEars()} />
            </View>
          </>
        ) : null}
        {health.available && bodyLine ? (
          <>
            <View style={{ height: 1, backgroundColor: color.line }} />
            <View style={{ flexDirection: "row", alignItems: "baseline", gap: space(3) }}>
              <Text style={{ flex: 1, color: color.text, fontFamily: font.medium, fontSize: 16, lineHeight: 21 }}>{S.health.settings}</Text>
              <Text style={{ color: color.sub, fontFamily: font.regular, ...type.body }}>{bodyLine}</Text>
            </View>
            <View style={{ flexDirection: "row" }}>
              <Chip label={bodyOn ? S.health.manage : S.health.connect} strong={!bodyOn} onPress={() => (bodyOn ? health.openSettings() : router.push("/health"))} />
            </View>
          </>
        ) : null}
        {claude ? (
          <>
            <View style={{ height: 1, backgroundColor: color.line }} />
            <View style={{ flexDirection: "row", alignItems: "baseline", gap: space(3) }}>
              <Text style={{ flex: 1, color: color.text, fontFamily: font.medium, fontSize: 16, lineHeight: 21 }}>{S.settings.claude}</Text>
              <Text style={{ color: claude.needed ? color.attention : color.sub, fontFamily: font.regular, ...type.body }}>{claude.needed ? S.settings.claudeNeeded : S.settings.claudeFine}</Text>
            </View>
            <View style={{ flexDirection: "row" }}>
              <Chip label={S.settings.claudeOpen} strong={claude.needed} onPress={() => router.push("/claude")} />
            </View>
          </>
        ) : null}
      </ScrollView>
    </View>
  );
}
