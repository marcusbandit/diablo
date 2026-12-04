import { useCallback, useEffect, useRef, useState } from "react";
import { type ImageURISource, Platform } from "react-native";

import { engine, useEngine } from "../useEngine";

const WEB = Platform.OS === "web";

type Held = { id: string | null; source: ImageURISource | null };

/**
 * A picture the hub keeps, as something an Image can draw, or null until there is one. The hub
 * wants the token as a header. The phone's Image sends it; a browser's cannot, so there the
 * picture is fetched first. Once `onLoad` says it was drawn it stays as it is, whichever hub
 * answers after that: the standby has no copy.
 */
export function useStored(id: string | null): { source: ImageURISource | null; onLoad: () => void } {
  const hub = useEngine((s) => s.hub);
  const link = useEngine((s) => s.link);
  const [held, setHeld] = useState<Held>(() => ({ id, source: id && !WEB ? engine.file(id) : null }));
  const drawn = useRef<string | null>(null);
  useEffect(() => {
    if (!id || drawn.current === id) return;
    const src = engine.file(id);
    if (!src) return;
    if (!WEB) {
      const same = (h: Held) => h.id === id && h.source?.uri === src.uri && JSON.stringify(h.source.headers) === JSON.stringify(src.headers);
      setHeld((h) => (same(h) ? h : { id, source: src }));
      return;
    }
    let live = true;
    void fetch(src.uri, { headers: src.headers })
      .then(async (r) => {
        const blob = r.ok ? await r.blob() : null;
        if (!blob || !live) return;
        drawn.current = id;
        setHeld({ id, source: { uri: URL.createObjectURL(blob) } });
      })
      .catch(() => undefined);
    return () => void (live = false);
  }, [id, hub, link]);
  // A browser keeps the bytes behind an object URL until it is let go.
  useEffect(() => {
    const uri = WEB ? held.source?.uri : null;
    return uri ? () => URL.revokeObjectURL(uri) : undefined;
  }, [held]);
  const onLoad = useCallback(() => void (drawn.current = id), [id]);
  return { source: held.id === id ? held.source : null, onLoad };
}
