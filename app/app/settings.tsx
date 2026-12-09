import { router } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { Children, type ReactNode, useCallback, useEffect, useState } from "react";
import { AppState, PermissionsAndroid, Platform, Pressable, ScrollView, Switch, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { assist } from "../modules/diablo-assist";
import { health, type HealthStatus } from "../modules/diablo-health";
import { phone } from "../modules/diablo-phone";
import { useAsks } from "../src/answers";
import { doing } from "../src/engine/derive";
import { mood } from "../src/mood";
import { MoodBlock } from "../src/MoodBlock";
import { S } from "../src/strings";
import { color, font, radius, space, state, type } from "../src/tokens";
import { Chevron } from "../src/ui/Icon";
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

  const [trips, setTrips] = useState(() => phone.tripStatus());
  useEffect(() => {
    const sub = AppState.addEventListener("change", (x) => x === "active" && setTrips(phone.tripStatus()));
    return () => sub.remove();
  }, []);
  const tripLine = trips.trip?.active && trips.trip.eta ? S.trip.driving(trips.trip.eta) : trips.access ? S.trip.on : S.trip.off;

  const hearing = ears.wake ? (S.settings.hearing[ears.hearing] ?? S.settings.hearing.starting) : undefined;
  const earsTrouble = ears.wake && ears.hearing !== "listening" && ears.hearing !== "paused";

  return (
    <View style={{ flex: 1, backgroundColor: color.bg }}>
      <StatusBar style="light" />
      <MoodBlock mood={{ ...m, headline: S.settings.title }} label={S.settings.label} inset={insets.top} onBack={back} backLabel={S.back} />
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ paddingHorizontal: space(4), paddingTop: space(1), paddingBottom: space(6) + insets.bottom, gap: space(6) }}>
        <Group title={S.settings.app}>
          <Line label={S.settings.version} value={installed ? S.settings.build(installed.name, installed.code) : S.settings.web} />
          {installed && u.release ? (
            <View style={{ paddingHorizontal: space(4), paddingVertical: space(3.5) }}>
              <UpdateOffer u={u} />
            </View>
          ) : null}
          {installed ? <Line label={S.settings.check} value={status} onPress={busy || s.link !== "online" ? undefined : () => void updates.check(true)} /> : null}
          <Line label={S.settings.intro} onPress={() => router.push({ pathname: "/welcome", params: { again: "1" } })} />
        </Group>
        {assist.available ? (
          <Group title={S.settings.voice}>
            <Line
              label={S.settings.wake}
              value={hearing}
              warn={earsTrouble}
              right={<Switch value={ears.wake} onValueChange={() => void toggleEars()} trackColor={{ false: color.press, true: state.listening }} thumbColor={ears.wake ? color.text : color.sub} accessibilityLabel={S.settings.wake} />}
              onPress={() => void toggleEars()}
            />
            <Line label={S.assist} onPress={() => router.push("/assistant")} />
          </Group>
        ) : null}
        {health.available && bodyLine ? (
          <Group title={S.health.label}>
            <Line label={S.health.settings} value={bodyLine} onPress={() => (bodyOn ? health.openSettings() : router.push("/health"))} />
          </Group>
        ) : null}
        {phone.available ? (
          <Group title={S.settings.phone}>
            <Line label={S.trip.settings} value={tripLine} onPress={() => router.push("/trip")} />
          </Group>
        ) : null}
        {claude ? (
          <Group title={S.settings.hub}>
            <Line label={S.settings.claude} value={claude.needed ? S.settings.claudeNeeded : S.settings.claudeFine} warn={claude.needed} onPress={() => router.push("/claude")} />
          </Group>
        ) : null}
        {phone.available ? (
          <Group title={S.settings.debug}>
            <Line label={S.hooks.run} onPress={() => router.push({ pathname: "/hooks", params: { run: "1" } })} />
          </Group>
        ) : null}
      </ScrollView>
    </View>
  );
}

/** A titled card of rows, the way system settings group them. */
function Group({ title, children }: { title: string; children: ReactNode }) {
  const rows = Children.toArray(children).filter(Boolean);
  return (
    <View style={{ gap: space(2) }}>
      <Text style={{ color: color.sub, fontFamily: font.medium, ...type.sub, paddingHorizontal: space(4) }}>{title}</Text>
      <View style={{ backgroundColor: color.raised, borderRadius: radius.card, overflow: "hidden" }}>
        {rows.map((r, i) => (
          <View key={i}>
            {i ? <View style={{ height: 1, backgroundColor: color.line, marginLeft: space(4) }} /> : null}
            {r}
          </View>
        ))}
      </View>
    </View>
  );
}

/** One setting: its name, what it is now on the right, and a chevron or a control when it does something. */
function Line({ label, value, onPress, right, warn }: { label: string; value?: string | null; onPress?: () => void; right?: ReactNode; warn?: boolean }) {
  return (
    <Pressable
      onPress={onPress}
      disabled={!onPress}
      accessibilityRole={onPress ? "button" : undefined}
      style={({ pressed }) => ({ minHeight: 56, flexDirection: "row", alignItems: "center", gap: space(3), paddingHorizontal: space(4), paddingVertical: space(2), backgroundColor: pressed ? color.press : "transparent" })}
    >
      <Text style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.regular, ...type.row }}>{label}</Text>
      {value ? <Text style={{ flexShrink: 1, color: warn ? color.attention : color.dim, fontFamily: font.regular, ...type.sub, textAlign: "right" }}>{value}</Text> : null}
      {right ?? (onPress ? <Chevron ink={color.dim} /> : null)}
    </Pressable>
  );
}
