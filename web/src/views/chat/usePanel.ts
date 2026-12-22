import type { Block, HubEvent, Section } from "@diablo/hub";
import { useCallback, useEffect, useRef, useState } from "react";
import { useHub, useHubEvents } from "../../lib/hub";
import { panelTouched } from "../../lib/messages";

/** The room's panel, read again whenever one of its modules changes. */
export function usePanel(section: Section) {
  const { hub } = useHub();
  const id = section.id;
  const [panel, setPanel] = useState<Block[]>([]);
  const [read, setRead] = useState(false);
  const current = useRef(id);
  const asked = useRef(0);
  current.current = id;
  const panelled = (section.panels?.length ?? 0) > 0;

  const load = useCallback(() => {
    if (!panelled) return;
    const ask = ++asked.current;
    hub.panel(id).then(
      (blocks) => {
        if (current.current !== id || ask !== asked.current) return;
        setPanel(blocks);
        setRead(true);
      },
      () => {},
    );
  }, [hub, id, panelled]);

  useEffect(() => {
    setPanel([]);
    setRead(false);
    load();
  }, [load]);

  useHubEvents((e: HubEvent) => {
    if (e.kind === "panel" && panelTouched(section.panels, e.modules)) load();
  });

  /** A panel that came back with a tap. It wins over a read still on its way. */
  const put = useCallback((blocks: Block[]) => {
    asked.current++;
    setPanel(blocks);
    setRead(true);
  }, []);

  return { panel, put, shown: panelled && (panel.length > 0 || !read) };
}
