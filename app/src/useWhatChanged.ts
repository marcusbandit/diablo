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
  if (found.length) set(found);
  else await lastVersion.write(installed);
}

/** The card has been seen, so the next launch leaves it out. */
export function seenWhatChanged() {
  const installed = installer.installed()?.name;
  if (installed) void lastVersion.write(installed).catch(() => undefined);
}

const subscribe = (fn: () => void) => {
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
  };
};

export function closeWhatChanged() {
  seenWhatChanged();
  set(NONE);
}

/** What changed since the version opened before this one, until it is closed; empty every time after. */
export function useWhatChanged(): string[] {
  useEffect(() => void load().catch(() => undefined), []);
  return useSyncExternalStore(subscribe, () => lines, () => lines);
}
