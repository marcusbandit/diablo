import type { Message, Pin } from "@diablo/hub";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { BlockContext, type BlockCtx } from "../../blocks";
import { errorText, useHub, useHubEvents } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { WORDS } from "../../lib/words";
import { Icon } from "../../ui/Icon";

const W = WORDS.pins;

type Pins = { list: Pin[] | null; has: (id: number) => boolean; set: (id: number, on: boolean) => Promise<void> };

export const PinContext = createContext<Pins>({ list: null, has: () => false, set: async () => {} });

/** The pinned messages of one room, the same on every device. */
export function usePins(room: string): Pins {
  const { hub, link } = useHub();
  const toast = useToast();
  const [list, setList] = useState<Pin[] | null>(null);
  const newest = useRef(0);
  // Two reads may cross on the way: only the last one asked for counts.
  const load = useCallback(() => {
    const mine = ++newest.current;
    return hub.pins(room).then((pins) => mine === newest.current && setList(pins), () => {});
  }, [hub, room]);
  useEffect(() => {
    if (link === "live") load();
  }, [link, load]);
  useHubEvents((e) => {
    if (e.kind === "pins") load();
  });
  const set = useCallback(
    async (id: number, on: boolean) => {
      try {
        await hub.pin(id, on);
        await load();
        toast(on ? W.toast_pinned : W.toast_unpinned);
      } catch (e) {
        toast(errorText(e), "fail");
      }
    },
    [hub, load, toast],
  );
  return useMemo(() => {
    const ids = new Set(list?.map((p) => p.id));
    return { list, has: (id: number) => ids.has(id), set };
  }, [list, set]);
}

export function PinAct({ message }: { message: Message }) {
  const { has, set } = useContext(PinContext);
  const on = has(message.id);
  const label = on ? W.unpin : W.pin;
  return (
    <button type="button" className={`msgact ${on ? "on" : ""}`} title={label} aria-label={label} aria-pressed={on} onClick={() => set(message.id, !on)}>
      <Icon name="pin" size={15} />
    </button>
  );
}

/** What the rows of a room share: how its blocks act, and its pins. */
export function RoomContext({ ctx, pins, children }: { ctx: BlockCtx; pins: Pins; children: ReactNode }) {
  return (
    <BlockContext.Provider value={ctx}>
      <PinContext.Provider value={pins}>{children}</PinContext.Provider>
    </BlockContext.Provider>
  );
}
