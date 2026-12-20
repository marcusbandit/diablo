import { useEffect, useRef, useSyncExternalStore } from "react";
import { AppState, Platform } from "react-native";

import { Engine, type EngineState } from "./engine/engine";
import { assist } from "../modules/diablo-assist";
import { health } from "../modules/diablo-health";
import { phone } from "../modules/diablo-phone";
import { reportPhone, syncHealth } from "./healthSync";
import { assistLink, platform } from "./platform";
import { aloud } from "./useAloud";

/** The one engine the whole app shares. */
export const engine = new Engine({ ...platform(), aloud });

/** Starts the engine and follows the app in and out of the foreground. Mount once, at the root. */
export function useEngineLifecycle() {
  useEffect(() => {
    if (Platform.OS !== "web") return;
    const follow = () => engine.setAttended(document.hasFocus());
    follow();
    window.addEventListener("focus", follow);
    window.addEventListener("blur", follow);
    return () => {
      window.removeEventListener("focus", follow);
      window.removeEventListener("blur", follow);
    };
  }, []);
  useEffect(() => {
    void engine.start();
    engine.setForeground(AppState.currentState !== "background");
    // His ears for his names may only start while the app can be seen: every time it comes to the front.
    assist.resumeWake();
    const sub = AppState.addEventListener("change", (s) => {
      engine.setForeground(s === "active");
      if (s === "active") {
        assist.resumeWake();
        if (engine.getState().link === "online") {
          void syncHealth();
          void reportPhone();
        }
      }
    });
    engine.onPhoneRequest = () => void reportPhone(true);
    const tick = assist.aloud.onTick(() => void engine.nudge());
    // The assistant talks to the hub on its own: hand it the hub and the token whenever they change.
    let handed = "";
    const hand = () => {
      const s = engine.getState();
      const key = `${s.hub}|${s.hubs.join(",")}|${s.device?.id ?? ""}|${s.link}`;
      if (!(assist.available || health.available || phone.available) || key === handed || s.link === "starting") return;
      handed = key;
      void assistLink([s.hub, ...s.hubs]).then(({ hubs, token }) => {
        const paired = s.link === "unpaired" || s.link === "refused" ? null : token;
        assist.configure(hubs, paired);
        assist.resumeWake();
        // Health reports go out on their own too: on open here, and every half hour in the background.
        health.configure(hubs, paired);
        // Trips and phone commands run on the phone's own line to the hub, open while the app or Maps' listener runs.
        phone.configure(hubs, paired);
        if (s.link === "online") {
          void syncHealth();
          void reportPhone();
        }
      });
    };
    hand();
    const unsubscribe = engine.subscribe(hand);
    return () => {
      sub.remove();
      tick.remove();
      engine.onPhoneRequest = null;
      unsubscribe();
    };
  }, []);
}

/**
 * A slice of the engine's state; the component draws again when that slice changes. The slice
 * is worked out once per state, so a pick may build a new array or object; such a pick draws
 * again on every change of state.
 */
export function useEngine<T>(pick: (s: EngineState) => T): T {
  const held = useRef<{ state: EngineState; value: T } | null>(null);
  const read = () => {
    const state = engine.getState();
    if (held.current?.state !== state) held.current = { state, value: pick(state) };
    return held.current.value;
  };
  return useSyncExternalStore(engine.subscribe, read, read);
}
