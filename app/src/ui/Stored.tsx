import { useEffect, useState } from "react";
import { type ImageSourcePropType, Platform } from "react-native";

import { engine, useEngine } from "../useEngine";

/**
 * A picture the hub keeps, as something an Image can draw, or null until there is one. The hub
 * wants the token as a header. The phone's Image sends it; a browser's cannot, so there the
 * picture is fetched first.
 */
export function useStored(id: string | null): ImageSourcePropType | null {
  const hub = useEngine((s) => s.hub);
  const [held, setHeld] = useState<string | null>(null);
  useEffect(() => {
    const src = id && Platform.OS === "web" ? engine.file(id) : null;
    if (!src) return;
    let url: string | null = null;
    let live = true;
    void fetch(src.uri, { headers: src.headers })
      .then(async (r) => {
        if (!r.ok || !live) return;
        const blob = await r.blob();
        if (!live) return;
        url = URL.createObjectURL(blob);
        setHeld(url);
      })
      .catch(() => undefined);
    return () => {
      live = false;
      setHeld(null);
      if (url) URL.revokeObjectURL(url);
    };
  }, [id, hub]);
  if (!id) return null;
  return Platform.OS === "web" ? (held ? { uri: held } : null) : engine.file(id);
}
