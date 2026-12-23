import { useSyncExternalStore } from "react";
import { PermissionsAndroid, Platform } from "react-native";

import { assist } from "../modules/diablo-assist";
import type { ReadAloud } from "./engine/engine";
import { readAloud } from "./platform";

let on = false;
let touched = false;
let quiet = !assist.talk.aloud();
const listeners = new Set<() => void>();

const reads = () => on && !quiet;

function set(next: boolean) {
  if (next === on) return;
  on = next;
  listeners.forEach((fn) => fn());
}

export function setTextOnly(next: boolean) {
  if (next === quiet) return;
  quiet = next;
  assist.talk.setTalkAloud(!next);
  if (next) {
    if (assist.talk.aloud()) assist.talk.stopSpeaking();
    assist.aloud.off();
  }
  listeners.forEach((fn) => fn());
}

void readAloud
  .read()
  .then((kept) => {
    if (!touched) set(kept);
  })
  .catch(() => undefined);

const subscribe = (fn: () => void) => {
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
  };
};

/** The engine's way to it. */
export const aloud: ReadAloud = {
  on: () => reads() && assist.available,
  waiting: assist.aloud.waiting,
  say: assist.aloud.say,
};

export function setReadAloud(next: boolean) {
  touched = true;
  if (next) setTextOnly(false);
  set(next);
  void readAloud.write(next).catch(() => undefined);
  if (!next) return assist.aloud.off();
  // Its notification is where he stops a reply while another app is in front.
  if (Platform.OS === "android" && Number(Platform.Version) >= 33) {
    void PermissionsAndroid.request(PermissionsAndroid.PERMISSIONS.POST_NOTIFICATIONS).catch(() => undefined);
  }
}

/** Whether replies to what he sends from this phone are read out loud. Kept on this device, off until he turns it on. */
export function useReadAloud(): boolean {
  return useSyncExternalStore(subscribe, reads, reads);
}

export function useTextOnly(): boolean {
  return useSyncExternalStore(subscribe, () => quiet, () => quiet);
}

const watchPhase = (fn: () => void) => {
  const sub = assist.aloud.watch(fn);
  return () => sub.remove();
};

/** Whether a reply is being read out loud right now. */
export function useReading(): boolean {
  return useSyncExternalStore(watchPhase, () => assist.aloud.now() === "speaking", () => false);
}
