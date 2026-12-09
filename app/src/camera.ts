import { useCallback, useEffect, useRef, useState } from "react";
import { AppState, type ImageURISource, Platform } from "react-native";

import type { CameraStatus } from "./engine/wire";
import { engine } from "./useEngine";
import { aspect, base64, Parts, readVision, STALL_MS, why, type Vision, type Why } from "./cameraState";
import { streamFetch } from "./streamFetch";

export { fit, type Vision, type Why } from "./cameraState";

const WEB = Platform.OS === "web";

type Slot = { n: number; source: ImageURISource } | null;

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
  /** What the detector saw last, or null when it says nothing. */
  vision: Vision | null;
};

/** How long the hub may take to send the first frame: it waits 8 s for a camera that is waking. */
const CONNECT_MS = 15_000;

/** A frame that has not drawn in this long is given up on, so the next one can go. */
const DRAW_MS = 1500;

/** What the detector saw goes from the picture when it has said nothing new for this long. */
const VISION_KEEP_MS = 2000;

const sleep = (ms: number, signal: AbortSignal) =>
  new Promise<void>((resolve) => {
    const t = setTimeout(resolve, ms);
    signal.addEventListener("abort", () => (clearTimeout(t), resolve()), { once: true });
  });

function sourceOf(bytes: Uint8Array): ImageURISource {
  return { uri: WEB ? URL.createObjectURL(new Blob([bytes as BlobPart], { type: "image/jpeg" })) : `data:image/jpeg;base64,${base64(bytes)}` };
}

/**
 * The room camera, live, from one stream the hub holds open: each frame is drawn behind the one on
 * show and takes its place once drawn, so the picture never blinks, and a frame that comes while
 * one is still being drawn replaces the one waiting, so the picture is never behind. Reading the
 * stream is what keeps the camera on; leaving the page or the app lets it go dark. When the stream
 * ends or stalls the page asks the hub why and opens it again.
 */
export function useCameraFeed(): Feed {
  const [slots, setSlots] = useState<[Slot, Slot]>([null, null]);
  const [shown, setShown] = useState<0 | 1>(0);
  const [trouble, setTrouble] = useState<Why | null>("waking");
  const [status, setStatus] = useState<CameraStatus | null>(null);
  const [drawn, setDrawn] = useState(false);
  const [vision, setVision] = useState<Vision | null>(null);
  const [active, setActive] = useState(AppState.currentState !== "background");
  const held = useRef<[Slot, Slot]>([null, null]);
  const front = useRef<0 | 1>(0);
  const loading = useRef(0);
  const waiting = useRef<Uint8Array | null>(null);
  const n = useRef(0);
  const newest = useRef(0);
  const forget = useRef<ReturnType<typeof setTimeout> | null>(null);

  const saw = useCallback((v: Vision) => {
    setVision(v);
    if (forget.current) clearTimeout(forget.current);
    forget.current = setTimeout(() => setVision(null), VISION_KEEP_MS);
  }, []);

  const draw = useCallback(() => {
    if ((loading.current && Date.now() - loading.current < DRAW_MS) || !waiting.current) return;
    const bytes = waiting.current;
    waiting.current = null;
    loading.current = Date.now();
    const back = front.current === 0 ? 1 : 0;
    const next: [Slot, Slot] = [held.current[0], held.current[1]];
    const old = next[back];
    if (WEB && old?.source.uri) URL.revokeObjectURL(old.source.uri);
    next[back] = { n: ++n.current, source: sourceOf(bytes) };
    held.current = next;
    setSlots(next);
  }, []);

  useEffect(() => {
    const sub = AppState.addEventListener("change", (s) => setActive(s !== "background"));
    return () => sub.remove();
  }, []);

  useEffect(() => {
    if (!active) return;
    const stop = new AbortController();
    void engine.camera().then((st) => !stop.signal.aborted && setStatus(st));
    const run = async () => {
      while (!stop.signal.aborted) {
        const src = engine.cameraStream();
        if (!src) {
          setTrouble("hub");
          await sleep(2000, stop.signal);
          continue;
        }
        const one = new AbortController();
        const quit = () => one.abort();
        stop.signal.addEventListener("abort", quit, { once: true });
        let stall: ReturnType<typeof setTimeout> | null = null;
        const watch = (ms: number) => {
          if (stall) clearTimeout(stall);
          stall = setTimeout(() => one.abort(), ms);
        };
        try {
          watch(CONNECT_MS);
          const r = await streamFetch(src.uri, { headers: src.headers, signal: one.signal });
          if (r.ok && r.body) {
            watch(CONNECT_MS);
            const reader = r.body.getReader();
            const parts = new Parts();
            for (;;) {
              const { done, value } = await reader.read();
              if (done || !value) break;
              watch(STALL_MS);
              for (const p of parts.push(value)) {
                const v = readVision(p.headers["x-vision"]);
                if (v) saw(v);
                waiting.current = p.body;
              }
              draw();
            }
          }
        } catch {
          // A broken or stalled stream is answered below, the same as one the hub ended.
        } finally {
          if (stall) clearTimeout(stall);
          stop.signal.removeEventListener("abort", quit);
        }
        if (stop.signal.aborted) return;
        const st = await engine.camera();
        if (stop.signal.aborted) return;
        setStatus(st);
        setTrouble(why(st));
        await sleep(st && st.state !== "away" ? 1000 : 3000, stop.signal);
      }
    };
    void run();
    return () => {
      stop.abort();
      waiting.current = null;
      loading.current = 0;
      if (forget.current) clearTimeout(forget.current);
      setVision(null);
    };
  }, [active, draw, saw]);

  useEffect(
    () => () => {
      if (WEB) for (const x of held.current) if (x?.source.uri) URL.revokeObjectURL(x.source.uri);
    },
    [],
  );

  const onLoad = useCallback(
    (slot: 0 | 1) => {
      const it = held.current[slot];
      if (!it || slot === front.current || it.n <= newest.current) return;
      newest.current = it.n;
      front.current = slot;
      loading.current = 0;
      setShown(slot);
      setDrawn(true);
      setTrouble(null);
      draw();
    },
    [draw],
  );

  const onError = useCallback(
    (slot: 0 | 1) => {
      if (slot === front.current) return;
      loading.current = 0;
      draw();
    },
    [draw],
  );

  return { slots, shown, onLoad, onError, trouble, host: status?.host ?? "", ratio: aspect(status?.view ?? status?.size), drawn, vision };
}
