import { useSyncExternalStore } from "react";

import { IO_OFF, type Io, type IoKey, readIo, toggled, writeIo } from "./practiceIO";
import { practiceIo } from "./platform";

let now: Io = IO_OFF;
let touched = false;
const listeners = new Set<() => void>();

const set = (next: Io) => {
  if (next.listening === now.listening && next.speaking === now.speaking && next.handsFree === now.handsFree) return;
  now = next;
  listeners.forEach((fn) => fn());
};

void practiceIo
  .read()
  .then((kept) => {
    if (!touched) set(readIo(kept));
  })
  .catch(() => undefined);

const subscribe = (fn: () => void) => {
  listeners.add(fn);
  return () => void listeners.delete(fn);
};

/** The Listening, Speaking and Hands free toggles of Japanese practice, kept on this device. */
export function usePracticeIo(): Io {
  return useSyncExternalStore(subscribe, () => now, () => now);
}

export function flipPracticeIo(key: IoKey) {
  touched = true;
  set(toggled(now, key));
  void practiceIo.write(writeIo(now)).catch(() => undefined);
}

export const currentPracticeIo = () => now;
