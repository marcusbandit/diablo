import { useEffect, useState } from "react";
import { type ImageURISource, Platform } from "react-native";

import { engine, useEngine } from "../useEngine";

const WEB = Platform.OS === "web";

/**
 * A picture the hub keeps, as something an Image can draw, or null until there is one. The hub
 * wants the token as a header. The phone's Image sends it; a browser's cannot, so there the
 * picture is fetched first. Once drawn it stays while the hub is away.
 */
export function useStored(id: string | null): ImageURISource | null {
  const hub = useEngine((s) => s.hub);
  const [held, setHeld] = useState(() => ({ id, source: id && !WEB ? engine.file(id) : null }) as { id: string | null; source: ImageURISource | null });
  useEffect(() => {
    const src = id ? engine.file(id) : null;
    if (!src) return;
    if (!WEB) {
      setHeld((h) => (h.id === id && h.source?.uri === src.uri ? h : { id, source: src }));
      return;
    }
    let live = true;
    void fetch(src.uri, { headers: src.headers })
      .then(async (r) => {
        const blob = r.ok ? await r.blob() : null;
        if (blob && live) setHeld({ id, source: { uri: URL.createObjectURL(blob) } });
      })
      .catch(() => undefined);
    return () => void (live = false);
  }, [id, hub]);
  // A browser keeps the bytes behind an object URL until it is let go.
  useEffect(() => {
    const uri = WEB ? held.source?.uri : null;
    return uri ? () => URL.revokeObjectURL(uri) : undefined;
  }, [held]);
  return held.id === id ? held.source : null;
}
