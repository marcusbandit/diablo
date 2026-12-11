import { router, useFocusEffect } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { Children, type ReactNode, useCallback, useEffect, useState } from "react";
import { AppState, PermissionsAndroid, Platform, Pressable, ScrollView, Switch, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { assist } from "../modules/diablo-assist";
import { health, type HealthStatus } from "../modules/diablo-health";
import { phone } from "../modules/diablo-phone";
import { useAsks } from "../src/answers";
import { doing } from "../src/engine/derive";
import { cause, span, size, type HubWatch } from "../src/engine/hubload";
import { mood } from "../src/mood";
import { MoodBlock } from "../src/MoodBlock";
import { S } from "../src/strings";
import { color, font, radius, space, state, type } from "../src/tokens";
import { Chevron } from "../src/ui/Icon";
import { UpdateOffer } from "../src/ui/Update";
import { engine, useEngine } from "../src/useEngine";
import { useNow } from "../src/useNow";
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
  const m = mood(doing(s, false), asks.length, s.link, cause(s.hubWatch, Date.now()));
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
  const bodyAny = !!body && body.sdk === "available" && (body.kinds.length > 0 || body.location !== "none");
  const bodyAll = !!body && body.all && body.location === "always";
  const bodyLine = !body
    ? null
    : body.sdk !== "available" && body.location === "none"
      ? S.health.absent
      : bodyAll
        ? S.health.connected(body.lastSync ? since(body.lastSync) : null)
        : bodyAny
          ? S.health.partial(body.kinds.length, body.total)
          : S.health.off;

  const [trips, setTrips] = useState(() => phone.tripStatus());
  useEffect(() => {
    const sub = AppState.addEventListener("change", (x) => x === "active" && setTrips(phone.tripStatus()));
    return () => sub.remove();
  }, []);
  const tripLine = trips.trip?.active && trips.trip.eta ? S.trip.driving(trips.trip.eta) : trips.access ? S.trip.on : S.trip.off;
  const [calls, setCalls] = useState(() => phone.callStatus());
  useFocusEffect(
    useCallback(() => {
      setCalls(phone.callStatus());
      const sub = AppState.addEventListener("change", (x) => x === "active" && setCalls(phone.callStatus()));
      return () => sub.remove();
    }, []),
  );
  const callsLine = !calls.contacts ? S.calls.off : calls.calls ? S.calls.on : S.calls.dialerOnly;
  const [usage, setUsage] = useState(() => phone.usageAccess());
  useFocusEffect(
    useCallback(() => {
      setUsage(phone.usageAccess());
      const sub = AppState.addEventListener("change", (x) => x === "active" && setUsage(phone.usageAccess()));
      return () => sub.remove();
    }, []),
  );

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
            <Line label={S.health.settings} value={bodyLine} onPress={() => router.push("/health")} />
          </Group>
        ) : null}
        {phone.available ? (
          <Group title={S.settings.phone}>
            <Line label={S.trip.settings} value={tripLine} onPress={() => router.push("/trip")} />
            <Line label={S.calls.settings} value={callsLine} onPress={() => router.push("/calls")} />
            <Line label={S.bedtime.settings} value={usage && trips.access ? S.bedtime.on : S.bedtime.off} onPress={() => router.push("/bedtime")} />
          </Group>
        ) : null}
        <HubStatus watch={s.hubWatch} online={s.link === "online"} />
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

/** 06:36 today, 7/12 06:36 before. */
function clock(ms: number): string {
  const d = new Date(ms);
  const hm = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  return d.toDateString() === new Date().toDateString() ? hm : `${d.getDate()}/${d.getMonth() + 1} ${hm}`;
}

/** How busy the hub's box was at the last check, when it last answered, and when it did not. */
function HubStatus({ watch, online }: { watch: HubWatch; online: boolean }) {
  const now = useNow(true, 5000) * 1000;
  const h = S.hubStatus;
  const snap = watch.snapshot;
  const away = online ? null : cause(watch, now);
  const level = snap ? (h.level[snap.level] ?? snap.level) : null;
  const sentence = away && watch.downSince != null ? h.line[away](span(now - watch.downSince)) : level && online ? h.fine(level.toLowerCase()) : null;
  const box = snap?.box;
  const hub = snap?.hub;
  const count = (n: number | null | undefined) => (n == null ? null : String(n));
  const outages = [...watch.outages].reverse();
  return (
    <>
      <Group title={h.section}>
        {sentence ? (
          <Text style={{ color: away ? color.attention : color.text, fontFamily: font.regular, ...type.row, paddingHorizontal: space(4), paddingVertical: space(3.5) }}>{sentence}</Text>
        ) : null}
        {level ? <Line label={h.status} value={level} warn={snap?.level === "overloaded"} /> : null}
        <Line label={h.lastContact} value={watch.okAt != null ? h.ago(span(now - watch.okAt)) : h.never} warn={!online} />
        <Line label={h.reconnect} onPress={() => void engine.reconnect()} right={<></>} />
        {hub ? <Line label={h.turns} value={count(hub.turns)} /> : null}
        {hub ? <Line label={h.sessions} value={count(hub.sessions)} /> : null}
        {hub ? <Line label={h.subagents} value={count(hub.subagents)} /> : null}
        {hub && hub.watched_threads != null ? <Line label={h.watched} value={count(hub.watched_threads)} /> : null}
        {hub ? <Line label={h.mcp} value={count(hub.mcp)} /> : null}
        {hub?.processes != null ? <Line label={h.started} value={h.startedValue(hub.processes, size(hub.memory_mb ?? 0))} /> : null}
        {hub ? <Line label={h.processes} value={count(hub.box_processes)} /> : null}
        {box?.load && box.cores ? <Line label={h.cpu} value={h.cpuValue(box.load[0].toFixed(1), box.cores)} /> : null}
        {box?.memory_available_mb != null && box.memory_total_mb != null ? (
          <Line label={h.memory} value={h.memoryValue(size(box.memory_available_mb), size(box.memory_total_mb))} />
        ) : null}
        {box?.swap_used_mb != null ? <Line label={h.swap} value={h.swapValue(size(box.swap_used_mb))} /> : null}
        {hub?.restarts ? <Line label={h.restarts} value={String(hub.restarts.day)} /> : null}
      </Group>
      <Group title={h.failures}>
        {outages.length ? (
          outages.map((o) => <Line key={o.from} label={clock(o.from)} value={o.to == null ? h.failureOngoing : h.failureValue(span(o.to - o.from))} warn={o.to == null} />)
        ) : (
          <Line label={h.noFailures} />
        )}
      </Group>
    </>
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
