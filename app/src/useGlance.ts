import { useFocusEffect } from "expo-router";
import { useCallback, useEffect, useState } from "react";

import type { Block } from "./engine/wire";
import type { Glance } from "./glance";
import { readGroceries } from "./groceries";
import { readUsage } from "./usage";
import { engine, useEngine } from "./useEngine";

/** How often the den reads its panels again while it is in front, beside the hub's panel events. */
const EVERY_MS = 5 * 60_000;

const NONE: Glance = { reminders: null, groceries: null, trip: null, usage: null };

/** The last answers, so the den comes back with its panels drawn instead of empty. */
let kept = NONE;
let recalled = false;
engine.whenWiped(() => {
  kept = NONE;
});

function recall(): Glance {
  if (recalled) return kept;
  recalled = true;
  kept = {
    reminders: kept.reminders ?? (engine.rooms.get("reminders") as Glance["reminders"]),
    groceries: kept.groceries ?? readGroceries(engine.rooms.get("panel:groceries") as Block[] | null),
    trip: kept.trip ?? (engine.rooms.get("trip") as { trip: Glance["trip"] } | null)?.trip ?? null,
    usage: kept.usage ?? readUsage(engine.rooms.get("usage:1")),
  };
  return kept;
}

/**
 * The den's panels: reminders, the grocery list, the next trip and today's usage, read from the hub whenever
 * the den comes to the front, the link comes back, the hub says a panel changed, and every few
 * minutes. A panel the hub did not answer keeps what it showed.
 */
export function useGlance(): Glance {
  const [glance, setGlance] = useState(kept);
  const online = useEngine((s) => s.link === "online");
  const reminderTick = useEngine((s) => s.panelTick.reminders ?? 0);
  const groceryTick = useEngine((s) => s.panelTick.groceries ?? 0);
  useEffect(() => engine.rooms.whenOpen(() => setGlance(recall())), []);
  useEffect(() => engine.whenWiped(() => setGlance(NONE)), []);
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

  const usage = useCallback(() => {
    void engine.usage(1).then((body) => {
      const read = readUsage(body);
      if (read) put({ usage: read });
    });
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
    usage();
    const timer = setInterval(() => {
      reminders();
      groceries();
      trip();
      usage();
    }, EVERY_MS);
    return () => clearInterval(timer);
  }, [online, focused, reminders, groceries, trip, usage]);
  useEffect(() => {
    if (online && focused) reminders();
  }, [online, focused, reminderTick, reminders]);
  useEffect(() => {
    if (online && focused) groceries();
  }, [online, focused, groceryTick, groceries]);

  return glance;
}

