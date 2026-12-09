import { useCallback, useEffect, useRef, useState } from "react";
import { AppState, type ImageURISource, Platform } from "react-native";

import type { CameraStatus } from "./engine/wire";
import { engine } from "./useEngine";
import { aspect, STALL_MS, why, type Why } from "./cameraState";

export { fit, type Why } from "./cameraState";

const WEB = Platform.OS === "web";

type Signal = { live: boolean };

type Slot = { n: number; source: ImageURISource; loop: Signal } | null;

export type Feed = {
  /** Two layers: the one on show and the one loading the next frame behind it. */
  slots: [Slot, Slot];
  shown: 0 | 1;
  onLoad: (slot: 0 | 1) => void;
  onError: (slot: 0 | 1) => void;
  /** Null while the picture is live. */
  trouble: Why | null;
  host: string;
  ratio: number;
  /** Whether a frame has been drawn since the page opened. */
  drawn: boolean;
};

const FRAME_TIMEOUT_MS = 12_000;

function dataUrl(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(blob);
  });
}

/**
 * The next frame, held in memory so a redraw at another size or in another place never asks the
 * hub again: an object URL in a browser, a data URL on a phone. Null while unpaired.
 */
async function sourceFor(n: number, signal: Signal): Promise<ImageURISource | null> {
  const src = engine.cameraFrame(n);
  if (!src) return null;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), FRAME_TIMEOUT_MS);
  try {
    const r = await fetch(src.uri, { headers: src.headers, signal: controller.signal });
    if (!r.ok) throw new Error(String(r.status));
    const blob = await r.blob();
    if (!signal.live) return null;
    return { uri: WEB ? URL.createObjectURL(blob) : await dataUrl(blob) };
  } finally {
    clearTimeout(timer);
  }
}

/**
 * The room camera, live: each frame is drawn behind the one on show and takes its place once drawn,
 * so the picture never blinks. Asking for frames is what keeps the camera on; leaving the page or
 * the app lets it go dark. A frame that does not come asks the hub why and tries again.
 */
export function useCameraFeed(): Feed {
  const [slots, setSlots] = useState<[Slot, Slot]>([null, null]);
  const [shown, setShown] = useState<0 | 1>(0);
  const [trouble, setTrouble] = useState<Why | null>("waking");
  const [status, setStatus] = useState<CameraStatus | null>(null);
  const [drawn, setDrawn] = useState(false);
  const [active, setActive] = useState(AppState.currentState !== "background");
  const n = useRef(0);
  const live = useRef<Signal>({ live: true });
  const retry = useRef<ReturnType<typeof setTimeout> | null>(null);
  const lastFrame = useRef(0);
  const failRef = useRef<(slot: 0 | 1) => void>(() => undefined);
  const held = useRef<[Slot, Slot]>([null, null]);
  const front = useRef<0 | 1>(0);
  const newest = useRef(0);

  const ask = useCallback((slot: 0 | 1) => {
    const signal = live.current;
    if (!signal.live) return;
    const k = ++n.current;
    sourceFor(k, signal)
      .then((source) => {
        if (!signal.live) return;
        if (!source) {
          setTrouble("hub");
          retry.current = setTimeout(() => signal.live && ask(slot), 2000);
          return;
        }
        const next: [Slot, Slot] = [held.current[0], held.current[1]];
        const old = next[slot];
        if (WEB && old?.source.uri) URL.revokeObjectURL(old.source.uri);
        next[slot] = { n: k, source, loop: signal };
        held.current = next;
        setSlots(next);
      })
      .catch(() => signal.live && failRef.current(slot));
  }, []);

  const fail = useCallback(
    (slot: 0 | 1) => {
      const signal = live.current;
      if (!signal.live) return;
      void engine.camera().then((st) => {
        if (!signal.live) return;
        setStatus(st);
        setTrouble(why(st));
        retry.current = setTimeout(() => signal.live && ask(slot), st && st.state !== "away" ? 1000 : 3000);
      });
    },
    [ask],
  );
  failRef.current = fail;

  useEffect(() => {
    const sub = AppState.addEventListener("change", (s) => setActive(s !== "background"));
    return () => sub.remove();
  }, []);

  useEffect(() => {
    if (!active) return;
    const signal = { live: true };
    live.current = signal;
    void engine.camera().then((st) => signal.live && setStatus(st));
    ask(front.current === 0 ? 1 : 0);
    const watch = setInterval(() => {
      if (lastFrame.current && Date.now() - lastFrame.current > STALL_MS) setTrouble((t) => t ?? "waking");
    }, 1000);
    return () => {
      signal.live = false;
      clearInterval(watch);
      if (retry.current) clearTimeout(retry.current);
    };
  }, [active, ask]);

  useEffect(
    () => () => {
      if (WEB) for (const x of held.current) if (x?.source.uri) URL.revokeObjectURL(x.source.uri);
    },
    [],
  );

  const onLoad = useCallback(
    (slot: 0 | 1) => {
      const it = held.current[slot];
      if (!it || it.loop !== live.current || it.n <= newest.current) return;
      const k = it.n;
      newest.current = k;
      lastFrame.current = Date.now();
      front.current = slot;
      setShown(slot);
      setDrawn(true);
      setTrouble(null);
      ask(slot === 0 ? 1 : 0);
    },
    [ask],
  );

  const onError = useCallback(
    (slot: 0 | 1) => {
      if (held.current[slot]?.loop === live.current) fail(slot);
    },
    [fail],
  );

  return { slots, shown, onLoad, onError, trouble, host: status?.host ?? "", ratio: aspect(status?.size), drawn };
}
