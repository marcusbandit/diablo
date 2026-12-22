import { HubError, type HubEvent, type QueuedLine } from "@diablo/hub";
import { useCallback, useEffect, useRef, useState } from "react";
import { errorText, useHub, useHubEvents } from "../../lib/hub";
import { moved } from "../../lib/lineup";
import { useToast } from "../../lib/toast";
import { WORDS } from "./words";

/** What became of a change: done, too late because he is at that line, or not reached the hub. */
export type Outcome = "ok" | "late" | "failed";

/** The lines of one room that wait on the hub, in the order he gets to them. */
export function useQueue(id: string) {
  const { hub, link } = useHub();
  const toast = useToast();
  const [lines, setLines] = useState<QueuedLine[]>([]);
  // Counts what the hub said by itself, so an answer that was asked for before that is not put over it.
  const news = useRef(0);

  const read = useCallback(async () => {
    const before = news.current;
    const found = await hub.queue(id);
    if (before === news.current) setLines(found);
    return found;
  }, [hub, id]);

  useEffect(() => {
    if (link === "live") read().catch(() => {});
  }, [link, read]);
  useHubEvents((e: HubEvent) => {
    if (e.kind !== "queue" || e.section !== id || !Array.isArray((e as { lines?: unknown }).lines)) return;
    news.current++;
    setLines((e as unknown as { lines: QueuedLine[] }).lines);
  });

  /** Shows a change at once and asks the hub for it. */
  const change = useCallback(
    async (shown: (have: QueuedLine[]) => QueuedLine[], ask: () => Promise<unknown>): Promise<Outcome> => {
      setLines(shown);
      try {
        await ask();
        return "ok";
      } catch (e) {
        const late = e instanceof HubError && (e.status === 409 || e.status === 404);
        toast(late ? WORDS.tooLate : errorText(e), late ? undefined : "fail");
        read().catch(() => {});
        return late ? "late" : "failed";
      }
    },
    [read, toast],
  );

  const set = (clientId: string, more: Partial<QueuedLine>) => (have: QueuedLine[]) => have.map((x) => (x.client_id === clientId ? { ...x, ...more } : x));
  const edit = useCallback(
    (clientId: string, more: { text?: string; attachments?: string[]; held?: boolean; now?: boolean }) =>
      change(
        set(clientId, { ...(more.text != null ? { text: more.text } : {}), ...(more.held != null ? { state: more.held ? "held" : "waiting" } : {}) }),
        () => hub.changeQueued(clientId, more),
      ),
    [change, hub],
  );
  const move = useCallback(
    (clientId: string, before: string | null) => change((have) => moved(have, clientId, before), () => hub.changeQueued(clientId, { before })),
    [change, hub],
  );
  const remove = useCallback(
    (clientId: string) => change((have) => have.filter((x) => x.client_id !== clientId), () => hub.dropQueued(clientId)),
    [change, hub],
  );
  const now = useCallback((clientId: string) => change((have) => moved(have, clientId, have[0]?.client_id ?? null), () => hub.sendQueuedNow(clientId)), [change, hub]);

  const join = useCallback((clientId: string) => change(set(clientId, { state: "running" }), () => hub.joinQueued(clientId)), [change, hub]);

  return { lines, news, setLines, read, edit, move, remove, now, join };
}

export type Queue = ReturnType<typeof useQueue>;
