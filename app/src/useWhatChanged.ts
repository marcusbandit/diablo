import { useEffect, useSyncExternalStore } from "react";

import byVersion from "../changes.json";
import { changeList, openingLines } from "./changes";
import { installer } from "./installer";
import { lastVersion, welcome } from "./platform";

const NONE: string[] = [];
let lines = NONE;
let read = false;
const listeners = new Set<() => void>();

function set(next: string[]) {
  lines = next;
  listeners.forEach((fn) => fn());
}

async function load() {
  const installed = installer.available ? installer.installed()?.name : null;
  if (read || !installed) return;
  read = true;
  const [last, welcomed] = await Promise.all([lastVersion.read(), welcome.seen()]);
  if (last === installed) return;
  const found = openingLines(changeList(byVersion), last, installed, welcomed);
  await lastVersion.write(installed);
  if (found.length) set(found);
}

const subscribe = (fn: () => void) => {
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
  };
};

export const closeWhatChanged = () => set(NONE);

/** What changed since the version opened before this one, until it is closed; empty every time after. */
export function useWhatChanged(): string[] {
  useEffect(() => void load().catch(() => undefined), []);
  return useSyncExternalStore(subscribe, () => lines, () => lines);
}
