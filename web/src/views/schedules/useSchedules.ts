import type { Hook, ModelInfo, OrderList, ScheduleList } from "@diablo/hub";
import { useCallback, useEffect, useRef, useState } from "react";
import { errorText, useHub, useHubEvents } from "../../lib/hub";
import { LEVELS } from "../settings/words";

const LOOK_AGAIN_MS = 15_000;

/** The list and the standing orders, null on a hub without them, read again when the hub says it changed. */
export function useSchedules(): { list: ScheduleList | null; orders: OrderList | null; hooks: Hook[]; error: string; reload: () => Promise<void> } {
  const { hub, link } = useHub();
  const [list, setList] = useState<ScheduleList | null>(null);
  const [orders, setOrders] = useState<OrderList | null>(null);
  const [hooks, setHooks] = useState<Hook[]>([]);
  const [error, setError] = useState("");
  const asked = useRef(0);
  const wait = useRef<ReturnType<typeof setTimeout>>(undefined);

  const reload = useCallback(async () => {
    const mine = ++asked.current;
    try {
      const orNone = (e: unknown) => ((e as { status?: number }).status === undefined ? Promise.reject(e) : null);
      const [found, standing, called] = await Promise.all([hub.schedules(), hub.orders().catch(orNone), hub.hooks().catch(orNone)]);
      if (mine !== asked.current) return;
      setList(found);
      setOrders(standing);
      setHooks(called ?? []);
      setError("");
    } catch (e) {
      if (mine === asked.current) setError(errorText(e));
    }
  }, [hub]);

  useEffect(() => void reload(), [reload]);
  useEffect(() => {
    if (link === "live") void reload();
  }, [link, reload]);
  useEffect(() => () => clearTimeout(wait.current), []);
  // Nothing tells that the reminder service or the hub is back, so the page looks.
  const away = error !== "" || (list !== null && !list.writable);
  useEffect(() => {
    if (!away) return;
    const again = setInterval(() => void reload(), LOOK_AGAIN_MS);
    return () => clearInterval(again);
  }, [away, reload]);
  useHubEvents((e) => {
    if (e.kind !== "schedules" && e.kind !== "question") return;
    clearTimeout(wait.current);
    wait.current = setTimeout(() => void reload(), 250);
  });
  return { list, orders, hooks, error, reload };
}

const USUAL = ["medium", "high", "xhigh"];
/** Until the hub can tell its own list. */
const KNOWN: ModelInfo[] = [
  { id: "claude-opus-5-6", name: "Opus 5.6", levels: USUAL, default_level: "medium", more: false },
  { id: "claude-fable-5-2", name: "Fable 5.2", levels: USUAL, default_level: "medium", more: false },
];

/** What Claude Code offers now, without the older ones. */
export function useModels(): ModelInfo[] {
  const { hub } = useHub();
  const [models, setModels] = useState(KNOWN);
  useEffect(() => {
    hub.brainModels("claude").then(
      (found) => {
        const now = found.filter((m) => !m.more);
        if (now.length) setModels(now);
      },
      () => {},
    );
  }, [hub]);
  return models;
}

/** The levels to offer beside a model; every level any model takes while it follows the hub. */
export function levelsOf(models: ModelInfo[], model: string): string[] {
  const one = models.find((m) => m.id === model);
  if (one) return one.levels;
  const all = new Set(models.flatMap((m) => m.levels));
  return Object.keys(LEVELS).filter((level) => all.has(level));
}
