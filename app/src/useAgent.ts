import { useSyncExternalStore } from "react";

import type { Persona } from "./persona";
import { agentPick } from "./platform";

let picked: Persona | null = null;
let touched = false;
const listeners = new Set<() => void>();

function set(next: Persona | null) {
  if (next === picked) return;
  picked = next;
  listeners.forEach((fn) => fn());
}

void agentPick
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

export function pickAgent(next: Persona | null) {
  touched = true;
  set(next);
  void agentPick.write(next).catch(() => undefined);
}

/** Who he picked to answer what he writes, or null while the hub decides. Kept on this device, automatic until he picks. */
export function useAgent(): Persona | null {
  return useSyncExternalStore(subscribe, () => picked, () => picked);
}
