import { useFocusEffect } from "expo-router";
import { useCallback, useEffect, useState } from "react";

import type { Glance } from "./glance";
import { readGroceries } from "./groceries";
import { engine, useEngine } from "./useEngine";

/** How often the den reads its panels again while it is in front, beside the hub's panel events. */
const EVERY_MS = 5 * 60_000;

/** The last answers, so the den comes back with its panels drawn instead of empty. */
let kept: Glance = { reminders: null, groceries: null, trip: null };

/**
 * The den's panels: reminders, the grocery list and the next trip, read from the hub whenever
 * the den comes to the front, the link comes back, the hub says a panel changed, and every few
 * minutes. A panel the hub did not answer keeps what it showed.
 */
export function useGlance(): Glance {
  const [glance, setGlance] = useState(kept);
  const online = useEngine((s) => s.link === "online");
  const reminderTick = useEngine((s) => s.panelTick.reminders ?? 0);
  const groceryTick = useEngine((s) => s.panelTick.groceries ?? 0);
  const [focused, setFocused] = useState(false);

  const put = useCallback((part: Partial<Glance>) => {
    kept = { ...kept, ...part };
    setGlance(kept);
  }, []);

  const reminders = useCallback(() => {
    void engine.reminders().then((rows) => rows && put({ reminders: rows }));
  }, [put]);
  const groceries = useCallback(() => {
    void engine.panel("groceries").then((blocks) => {
      const g = readGroceries(blocks);
      if (g) put({ groceries: g });
    });
  }, [put]);
  const trip = useCallback(() => {
    void engine.nextTrip().then((t) => t !== undefined && put({ trip: t }));
  }, [put]);

  useFocusEffect(
    useCallback(() => {
      setFocused(true);
      return () => setFocused(false);
    }, []),
  );

  useEffect(() => {
    if (!online || !focused) return;
    trip();
    const timer = setInterval(() => {
      reminders();
      groceries();
      trip();
    }, EVERY_MS);
    return () => clearInterval(timer);
  }, [online, focused, reminders, groceries, trip]);
  useEffect(() => {
    if (online && focused) reminders();
  }, [online, focused, reminderTick, reminders]);
  useEffect(() => {
    if (online && focused) groceries();
  }, [online, focused, groceryTick, groceries]);

  return glance;
}

