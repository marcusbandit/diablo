import type { Talk } from "@diablo/hub";
import { useCallback, useEffect, useRef, useState } from "react";
import { useHub, useHubEvents } from "../../lib/hub";

/** The conversations he has with others right now, newest words included. */
export function useLive(): Talk[] {
  const { hub, link } = useHub();
  const [talks, setTalks] = useState<Talk[]>([]);
  const busy = useRef(false);
  const again = useRef(false);
  const load = useCallback(async () => {
    if (busy.current) {
      again.current = true;
      return;
    }
    busy.current = true;
    try {
      do {
        again.current = false;
        setTalks(await hub.liveTalks());
      } while (again.current);
    } catch {
      setTalks([]);
    } finally {
      busy.current = false;
    }
  }, [hub]);
  useEffect(() => {
    if (link === "live") void load();
  }, [link, load]);
  useHubEvents((e) => {
    if (e.kind === "dialogue" || e.kind === "calls") void load();
  });
  return talks;
}
