import { useSyncExternalStore } from "react";

import { voiceCues } from "./platform";

let on = false;
let touched = false;
const listeners = new Set<() => void>();

function set(next: boolean) {
  if (next === on) return;
  on = next;
  listeners.forEach((fn) => fn());
}

void voiceCues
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

export function showVoiceCues(next: boolean) {
  touched = true;
  set(next);
  void voiceCues.write(next).catch(() => undefined);
}

/** Whether replies show the cues their voice was given. Kept on this device, off until he turns it on. */
export function useVoiceCues(): boolean {
  return useSyncExternalStore(subscribe, () => on, () => on);
}
