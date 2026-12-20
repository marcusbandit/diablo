import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { type ImageURISource, Platform } from "react-native";

import { engine, useEngine } from "../useEngine";

const WEB = Platform.OS === "web";

/**
 * A picture the hub keeps, or one on its way there by the name of its copy, as something an Image can
 * draw, or null until there is one.
 */
export const useStored: (id: string | null, local?: string) => { source: ImageURISource | null; onLoad: () => void } = WEB ? useFetched : useKept;

/**
 * On the phone it is drawn from the app's own storage, so it is there with no connection, and fetched
 * into it first when it is not there yet. Only when that fails does the Image read it off the hub.
 */
function useKept(id: string | null, local?: string) {
  const uri = useSyncExternalStore(engine.subscribe, () => engine.kept(id, local));
  const hub = useEngine((s) => s.hub);
  const link = useEngine((s) => s.link);
  const [far, setFar] = useState<{ id: string; source: ImageURISource } | null>(null);
  const drawn = useRef<string | null>(null);
  useEffect(() => {
    if (!id || uri || drawn.current === id) return;
    let live = true;
    void engine.keepPicture(id).then((here) => {
      const source = here ? null : engine.file(id);
      if (live && source) setFar({ id, source });
    });
    return () => void (live = false);
  }, [id, uri, hub, link]);
  // One drawn from the phone's own copy is fetched again if that copy makes room for newer ones.
  const onLoad = useCallback(() => void (drawn.current = uri ? null : id), [id, uri]);
  const near = useMemo(() => (uri ? { uri } : null), [uri]);
  return { source: near ?? (far && far.id === id ? far.source : null), onLoad };
}

type Held = { id: string | null; source: ImageURISource | null };

/**
 * The hub wants the token as a header, and a browser's Image cannot send one, so there the picture is
 * fetched first. Once `onLoad` says it was drawn it stays as it is, whichever hub answers after that:
 * the standby has no copy.
 */
function useFetched(stored: string | null, local?: string) {
  const id = local ?? stored;
  const hub = useEngine((s) => s.hub);
  const link = useEngine((s) => s.link);
  const [held, setHeld] = useState<Held>({ id, source: null });
  const drawn = useRef<string | null>(null);
  useEffect(() => {
    if (!id || drawn.current === id) return;
    const src = local ? null : engine.file(id);
    if (!local && !src) return;
    let live = true;
    const bytes = local ? engine.copy(local).then((b) => (b ? new Response(b) : null)) : fetch(src!.uri, { headers: src!.headers });
    void bytes
      .then(async (r) => {
        const blob = r?.ok ? await r.blob() : null;
        if (!blob || !live) return;
        drawn.current = id;
        setHeld({ id, source: { uri: URL.createObjectURL(blob) } });
      })
      .catch(() => undefined);
    return () => void (live = false);
  }, [id, local, hub, link]);
  // A browser keeps the bytes behind an object URL until it is let go.
  useEffect(() => {
    const uri = held.source?.uri;
    return uri ? () => URL.revokeObjectURL(uri) : undefined;
  }, [held]);
  const onLoad = useCallback(() => void (drawn.current = id), [id]);
  return { source: held.id === id ? held.source : null, onLoad };
}
