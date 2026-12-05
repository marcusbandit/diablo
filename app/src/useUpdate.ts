import { useEffect, useSyncExternalStore } from "react";
import { AppState } from "react-native";

import { installer } from "./installer";
import { Updater, type UpdateState } from "./update";
import { engine } from "./useEngine";

/** The one updater the app shares; it asks whichever hub the engine is talking to. */
export const updates = new Updater(installer, {
  release: () => engine.appRelease(),
  apk: (tag) => engine.apk(tag),
});

/** Checks once the hub answers after launch, and when due on every return to the front. Mount once, at the root. */
export function useUpdateChecks() {
  useEffect(() => {
    if (!installer.available) return;
    const online = () => {
      if (engine.getState().link === "online" && updates.due()) void updates.check();
    };
    online();
    const unsubscribe = engine.subscribe(online);
    // Before the hub answers, the link coming online does the check.
    const sub = AppState.addEventListener("change", (s) => s === "active" && updates.foreground(engine.getState().link === "online"));
    return () => {
      unsubscribe();
      sub.remove();
    };
  }, []);
}

export function useUpdate(): UpdateState {
  return useSyncExternalStore(updates.subscribe, updates.getState, updates.getState);
}
