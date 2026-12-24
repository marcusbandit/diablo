import { useFocusEffect } from "expo-router";
import { useCallback } from "react";

import { type Module, readModule } from "./products";
import { engine, useEngine } from "./useEngine";
import { useRoom } from "./useRoom";

/** Whether the hub scans products, as last known, and the switch for it. */
export function useProducts(): { module: Module | null; turn: (on: boolean) => void } {
  const [module, set] = useRoom<Module>("components", readModule);
  const link = useEngine((s) => s.link);
  const read = useCallback(async () => {
    const found = readModule(await engine.components());
    if (found) set(found);
  }, [set]);
  useFocusEffect(useCallback(() => void read(), [read, link]));
  const turn = (on: boolean) => {
    set((was) => was && { ...was, enabled: on });
    void engine.setSetting("components.products", on ? "on" : "off").then((ok) => (ok ? read() : set((was) => was && { ...was, enabled: !on })));
  };
  return { module, turn };
}
