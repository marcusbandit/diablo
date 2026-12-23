import { Redirect, router, useLocalSearchParams } from "expo-router";
import { useEffect } from "react";
import { Platform, Switch, Text, View } from "react-native";

import { assist } from "../../modules/diablo-assist";
import { phone } from "../../modules/diablo-phone";
import { cause, span, size, type HubWatch } from "../../src/engine/hubload";
import { S } from "../../src/strings";
import { color, font, space, state, type } from "../../src/tokens";
import { Group, Line, SettingsPage } from "../../src/ui/SettingsRows";
import { UpdateOffer } from "../../src/ui/Update";
import { setReadAloud, setTextOnly, useReadAloud, useTextOnly } from "../../src/useAloud";
import { engine, useEngine } from "../../src/useEngine";
import { useNow } from "../../src/useNow";
import { useProducts } from "../../src/useProducts";
import { useEars, useFocused, usePhoneLines } from "../../src/useSettings";
import { updates, useUpdate } from "../../src/useUpdate";
import { showVoiceCues, useVoiceCues } from "../../src/useVoiceCues";
import { versionName } from "../../src/version";

// Only the browser's switch knows this one; without it the thumb is teal there.
const WEB_THUMB = Platform.OS === "web" ? { activeThumbColor: color.text } : null;

const back = () => (router.canGoBack() ? router.back() : router.replace("/settings"));

/** One category of Settings, opened from its row on the first page. */
export default function SettingsCategory() {
  const { page } = useLocalSearchParams<{ page: string }>();
  if (page === "voice") return <Voice />;
  if (page === "phone" && phone.available) return <Phone />;
  if (page === "hub") return <Hub />;
  if (page === "meals") return <Meals />;
  if (page === "app") return <App />;
  return <Redirect href="/settings" />;
}

function Voice() {
  const ears = useEars();
  const cues = useVoiceCues();
  const aloud = useReadAloud();
  const quiet = useTextOnly();
  return (
    <SettingsPage title={S.settings.voice} label={S.settings.title} onBack={back}>
      {assist.available ? (
        <Group>
          <Line
            label={S.settings.wake}
            value={ears.on ? ears.hearing : null}
            warn={ears.trouble}
            right={<Switch value={ears.on} onValueChange={() => void ears.toggle()} trackColor={{ false: color.press, true: state.listening }} thumbColor={ears.on ? color.text : color.sub} accessibilityLabel={S.settings.wake} />}
            onPress={() => void ears.toggle()}
          />
          <Line label={S.assist} onPress={() => router.push("/assistant")} />
        </Group>
      ) : null}
      <Group>
        {assist.available ? (
          <Line
            label={S.textOnly}
            right={<Switch value={quiet} onValueChange={setTextOnly} trackColor={{ false: color.press, true: state.listening }} thumbColor={quiet ? color.text : color.sub} accessibilityLabel={S.textOnly} />}
            onPress={() => setTextOnly(!quiet)}
          />
        ) : null}
        {assist.available ? (
          <Line
            label={S.aloud.title}
            right={<Switch value={aloud} onValueChange={setReadAloud} trackColor={{ false: color.press, true: state.listening }} thumbColor={aloud ? color.text : color.sub} accessibilityLabel={S.aloud.title} />}
            onPress={() => setReadAloud(!aloud)}
          />
        ) : null}
        <Line
          label={S.voiceCues.title}
          right={<Switch value={cues} onValueChange={showVoiceCues} trackColor={{ false: color.press, true: state.listening }} thumbColor={cues ? color.text : color.sub} accessibilityLabel={S.voiceCues.title} {...WEB_THUMB} />}
          onPress={() => showVoiceCues(!cues)}
        />
      </Group>
    </SettingsPage>
  );
}

function Phone() {
  const lines = usePhoneLines();
  return (
    <SettingsPage title={S.settings.phone} label={S.settings.title} onBack={back}>
      <Group>
        <Line label={S.trip.settings} value={lines.trips} onPress={() => router.push("/trip")} />
        <Line label={S.calls.settings} value={lines.calls} onPress={() => router.push("/calls")} />
        <Line label={S.bedtime.settings} value={lines.bedtime} onPress={() => router.push("/bedtime")} />
      </Group>
    </SettingsPage>
  );
}

function Meals() {
  const { module, turn } = useProducts();
  const on = !!module?.enabled;
  return (
    <SettingsPage title={S.rooms.meals} label={S.settings.title} onBack={back}>
      {module?.has ? (
        <Group>
          <Line
            label={S.products.setting}
            right={<Switch value={on} onValueChange={turn} trackColor={{ false: color.press, true: state.listening }} thumbColor={on ? color.text : color.sub} accessibilityLabel={S.products.setting} {...WEB_THUMB} />}
            onPress={() => turn(!on)}
          />
        </Group>
      ) : null}
    </SettingsPage>
  );
}

function Hub() {
  const s = useEngine(({ claude, hubWatch, link }) => ({ claude, hubWatch, link }));
  const claude = s.claude;
  useEffect(() => {
    void engine.refreshClaude();
    engine.kick();
  }, []);
  return (
    <SettingsPage title={S.settings.hub} label={S.settings.title} onBack={back}>
      {claude ? (
        <Group>
          <Line label={S.settings.claude} value={claude.needed ? S.settings.claudeNeeded : S.settings.claudeFine} warn={claude.needed} onPress={() => router.push("/claude")} />
        </Group>
      ) : null}
      <HubStatus watch={s.hubWatch} online={s.link === "online"} />
    </SettingsPage>
  );
}

function App() {
  const s = useEngine(({ link }) => ({ link }));
  const u = useUpdate();
  const installed = u.installed;
  const busy = u.phase === "checking" || u.phase === "downloading";
  const status =
    u.phase === "checking" && !u.release ? S.settings.checking : u.phase === "current" ? S.settings.current : u.phase === "offline" ? S.settings.offline : null;
  return (
    <SettingsPage title={S.settings.app} label={S.settings.title} onBack={back}>
      <Group>
        <Line label={S.settings.version} value={installed ? S.settings.build(installed.name, installed.code) : versionName(null)} />
        {installed && u.release ? (
          <View style={{ paddingHorizontal: space(4), paddingVertical: space(3.5) }}>
            <UpdateOffer u={u} />
          </View>
        ) : null}
        {installed ? <Line label={S.settings.check} value={status} onPress={busy || s.link !== "online" ? undefined : () => void updates.check(true)} /> : null}
        <Line label={S.settings.intro} onPress={() => router.push({ pathname: "/welcome", params: { again: "1" } })} />
      </Group>
      {phone.available ? (
        <Group title={S.settings.debug}>
          <Line label={S.hooks.run} onPress={() => router.push({ pathname: "/hooks", params: { run: "1" } })} />
        </Group>
      ) : null}
    </SettingsPage>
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
  const now = useNow(useFocused(), 5000) * 1000;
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
