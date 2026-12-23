import { useSyncExternalStore } from "react";

import type { AppHooks } from "../modules/diablo-phone";
import { naming, type Names } from "./hooks";
import { engine } from "./useEngine";

let names: Names = {};
let loaded = false;
const busy = new Set<string>();
const listeners = new Set<() => void>();

engine.whenWiped(() => {
  names = {};
  loaded = false;
  listeners.forEach((l) => l());
});

function put(pkg: string, got: Record<string, string>) {
  names = { ...names, [pkg]: { ...names[pkg], ...got } };
  listeners.forEach((l) => l());
}

/**
 * Plain names of hooks. The hub makes each one once and keeps it; the app reads them
 * all once per visit and asks for an app's missing ones when its page opens.
 */
export const hookNames = {
  get: () => names,
  subscribe: (fn: () => void) => {
    listeners.add(fn);
    return () => listeners.delete(fn);
  },
  /** Every saved name, read once. */
  load: async () => {
    if (loaded) return;
    const got = await engine.hookNames();
    if (!got) return;
    loaded = true;
    names = Object.fromEntries([...new Set([...Object.keys(got), ...Object.keys(names)])].map((pkg) => [pkg, { ...got[pkg], ...names[pkg] }]));
    listeners.forEach((l) => l());
  },
  /** Names the app's hooks that have none yet; the hub skips the ones it already named. */
  name: async (app: AppHooks) => {
    if (busy.has(app.package)) return;
    const body = naming(app);
    const have = names[app.package] ?? {};
    if (body.hooks.every((h) => have[h.id])) return;
    busy.add(app.package);
    try {
      const got = (await engine.nameHooks(body)) ?? (await engine.hookNames(app.package))?.[app.package];
      if (got) put(app.package, got);
    } finally {
      busy.delete(app.package);
    }
  },
};

export function useHookNames(): Names {
  return useSyncExternalStore(hookNames.subscribe, hookNames.get, hookNames.get);
}
