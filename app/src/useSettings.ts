import { useFocusEffect } from "expo-router";
import { useCallback, useState } from "react";
import { AppState, PermissionsAndroid, Platform } from "react-native";

import { assist } from "../modules/diablo-assist";
import { health, type HealthStatus } from "../modules/diablo-health";
import { phone } from "../modules/diablo-phone";
import type { LinkState } from "./engine/engine";
import type { HubWatch } from "./engine/hubload";
import { span } from "./engine/hubload";
import { S } from "./strings";

/** How long ago a report went out: 4 min, 2 h. */
function since(ts: number): string {
  const minutes = Math.max(0, Math.floor((Date.now() / 1000 - ts) / 60));
  return minutes < 60 ? S.live.minutes(minutes) : S.live.hours(Math.floor(minutes / 60));
}

/** Calls read again whenever the page comes to the front or the app does. */
function useFresh<T>(read: () => T): T {
  const [value, setValue] = useState(read);
  useFocusEffect(
    useCallback(() => {
      setValue(read());
      const sub = AppState.addEventListener("change", (x) => x === "active" && setValue(read()));
      return () => sub.remove();
    }, [read]),
  );
  return value;
}

/** The phone's ears for his names: what they do now, read every 2 s, and the switch. */
export function useEars() {
  const [ears, setEars] = useState(assist.status());
  const read = useCallback(() => setEars(assist.status()), []);
  useFocusEffect(
    useCallback(() => {
      read();
      const sub = AppState.addEventListener("change", (x) => x === "active" && read());
      const tick = setInterval(read, 2000);
      return () => {
        sub.remove();
        clearInterval(tick);
      };
    }, [read]),
  );
  const toggle = async () => {
    if (!ears.wake) {
      if (Platform.OS === "android" && Number(Platform.Version) >= 33) {
        await PermissionsAndroid.request(PermissionsAndroid.PERMISSIONS.POST_NOTIFICATIONS);
      }
      const mic = ears.mic || (await PermissionsAndroid.request(PermissionsAndroid.PERMISSIONS.RECORD_AUDIO)) === "granted";
      if (!mic) return read();
    }
    assist.setWake(!ears.wake);
    read();
  };
  const hearing = ears.wake ? (S.settings.hearing[ears.hearing] ?? S.settings.hearing.starting) : S.settings.hearing.off;
  const trouble = ears.wake && ears.hearing !== "listening" && ears.hearing !== "paused";
  return { on: ears.wake, hearing, trouble, toggle };
}

/** Health Connect and location in one line: connected and when it last reported, partly, or off. */
export function useBody(): string | null {
  const [body, setBody] = useState<HealthStatus | null>(null);
  useFocusEffect(
    useCallback(() => {
      if (!health.available) return;
      const read = () => void health.status().then(setBody, () => undefined);
      read();
      const sub = AppState.addEventListener("change", (x) => x === "active" && read());
      return () => sub.remove();
    }, []),
  );
  if (!body) return null;
  const any = body.sdk === "available" && (body.kinds.length > 0 || body.location !== "none");
  const all = body.all && body.location === "always";
  if (body.sdk !== "available" && body.location === "none") return S.health.absent;
  if (all) return S.health.connected(body.lastSync ? since(body.lastSync) : null);
  return any ? S.health.partial(body.kinds.length, body.total) : S.health.off;
}

const readTrips = () => phone.tripStatus();
const readCalls = () => phone.callStatus();
const readUsage = () => phone.usageAccess();

/** Google Maps trips, calls by name and the bedtime nudge, each as the short line its row shows. */
export function usePhoneLines() {
  const trips = useFresh(readTrips);
  const calls = useFresh(readCalls);
  const usage = useFresh(readUsage);
  return {
    trips: trips.trip?.active && trips.trip.eta ? S.trip.driving(trips.trip.eta) : trips.access ? S.trip.on : S.trip.off,
    calls: !calls.contacts ? S.calls.off : calls.calls ? S.calls.on : S.calls.dialerOnly,
    bedtime: usage && trips.access ? S.bedtime.on : S.bedtime.off,
  };
}

/** Whether the page is in front, so a page under another stops its clocks. */
export function useFocused(): boolean {
  const [focused, setFocused] = useState(true);
  useFocusEffect(
    useCallback(() => {
      setFocused(true);
      return () => setFocused(false);
    }, []),
  );
  return focused;
}

/** The hub in one line for its row: Claude signed out first, then how long it has been away, then how busy it is. */
export function hubLine(watch: HubWatch, link: LinkState, claudeNeeded: boolean, now: number): { value: string | null; warn: boolean } {
  const h = S.hubStatus;
  if (claudeNeeded) return { value: S.settings.claudeNeeded, warn: true };
  if (link === "starting" || link === "unpaired") return { value: null, warn: false };
  if (link !== "online") return { value: watch.okAt != null ? h.ago(span(now - watch.okAt)) : h.never, warn: true };
  const level = watch.snapshot?.level;
  return { value: level ? (h.level[level] ?? level) : null, warn: level === "overloaded" };
}
