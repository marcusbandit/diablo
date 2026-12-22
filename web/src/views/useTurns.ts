import type { HubEvent } from "@diablo/hub";
import { useCallback, useEffect, useRef, useSyncExternalStore } from "react";
import { useHub, useHubEvents } from "../lib/hub";
import { TurnStore, type Turn } from "./turns";

const store = new TurnStore();
/** How long the words of a finished reply wait for the stored one. */
const HANDOVER_MS = 5000;

/** Every reply he is working on, in every room. Call it once, in the shell. */
export function useTurns(): Turn[] {
  const { hub, link } = useHub();
  const reading = useRef(false);

  const read = useCallback(() => {
    if (reading.current) return;
    reading.current = true;
    const asked = Date.now() / 1000;
    hub.turns().then((live) => store.load(live, asked), () => true).then((whole) => {
      reading.current = false;
      if (!whole) read();
    });
  }, [hub]);

  useEffect(() => () => store.clear(), [hub]);
  useEffect(() => {
    if (link === "live") read();
  }, [link, read]);
  useHubEvents((e: HubEvent) => {
    if (!store.apply(e, Date.now() / 1000)) read();
  });

  const turns = useSyncExternalStore(store.subscribe, store.list);
  useEffect(() => {
    const done = turns.filter((t) => t.state === "done");
    if (!done.length) return;
    const timer = setTimeout(() => done.forEach((t) => store.drop(t)), HANDOVER_MS);
    return () => clearTimeout(timer);
  }, [turns]);
  return turns;
}

/** What he has written of one reply so far. */
export function useTurnText(id: string): string {
  return useSyncExternalStore(store.subscribe, () => store.text(id));
}
