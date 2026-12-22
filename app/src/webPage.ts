import { useCallback, useEffect, useRef, useState } from "react";
import { AppState, type ImageURISource, Platform } from "react-native";

import { base64, Parts } from "./cameraState";
import type { WebTouch, WebView } from "./engine/wire";
import { S } from "./strings";
import { streamFetch } from "./streamFetch";
import { newer, TouchLine, within } from "./touchLine";
import { engine } from "./useEngine";

const WEB = Platform.OS === "web";
const AGAIN_MS = 1200;
const DRAW_MS = 1500;
const LEAVE_MS = 5000;

type Slot = { n: number; source: ImageURISource } | null;

export type WebPage = {
  view: WebView | null;
  slots: [Slot, Slot];
  shown: 0 | 1;
  drawn: boolean;
  trouble: string;
  onDrawn: (slot: 0 | 1) => void;
  touch: (what: WebTouch) => void;
  scroll: (x: number, y: number, dx: number, dy: number) => void;
  /** Gives the page back to Diablo, once all he did has arrived or the hub took too long to answer. */
  leave: () => Promise<void>;
};

const picture = (bytes: Uint8Array): ImageURISource => ({ uri: WEB ? URL.createObjectURL(new Blob([bytes as BlobPart], { type: "image/jpeg" })) : `data:image/jpeg;base64,${base64(bytes)}` });

/** What went wrong, in the hub's words when it had any. */
const words = (e: unknown) => (e instanceof Error && e.message ? e.message : S.webPage.lost);

/**
 * The page of Diablo's browser in his hands, at the size it is shown at: pictures as they come, each drawn behind the one on
 * show, and what he does sent one after another. A page of another size, after a fold say, is taken over again at that size.
 */
export function useWebPage(conv: string, width: number, height: number): WebPage {
  const [view, setView] = useState<WebView | null>(null);
  const [slots, setSlots] = useState<[Slot, Slot]>([null, null]);
  const [shown, setShown] = useState<0 | 1>(0);
  const [drawn, setDrawn] = useState(false);
  const [trouble, setTrouble] = useState("");
  const [active, setActive] = useState(AppState.currentState !== "background");
  const held = useRef<[Slot, Slot]>([null, null]);
  const front = useRef<0 | 1>(0);
  const busy = useRef(0);
  const waiting = useRef<Uint8Array | null>(null);
  const count = useRef(0);
  const hold = useRef("");
  const line = useRef<TouchLine | null>(null);
  const told = useCallback((next: WebView) => setView((before) => newer(before, next)), []);

  const draw = useCallback(() => {
    if ((busy.current && Date.now() - busy.current < DRAW_MS) || !waiting.current) return;
    const bytes = waiting.current;
    waiting.current = null;
    busy.current = Date.now();
    const behind = front.current === 0 ? 1 : 0;
    const next: [Slot, Slot] = [held.current[0], held.current[1]];
    const old = next[behind];
    if (WEB && old?.source.uri) URL.revokeObjectURL(old.source.uri);
    next[behind] = { n: ++count.current, source: picture(bytes) };
    held.current = next;
    setSlots(next);
  }, []);

  const onDrawn = useCallback(
    (slot: 0 | 1) => {
      if (slot === front.current || !held.current[slot]) return;
      front.current = slot;
      busy.current = 0;
      setShown(slot);
      setDrawn(true);
      setTrouble("");
      draw();
    },
    [draw],
  );

  useEffect(() => {
    const sub = AppState.addEventListener("change", (s) => setActive(s !== "background"));
    return () => sub.remove();
  }, []);

  useEffect(() => {
    if (!active || width < 1 || height < 1) return;
    const stop = new AbortController();
    /** Whether it is worth reading again: a page that is gone or no longer his is not. */
    const read = async (): Promise<boolean> => {
      const from = engine.webStream(conv, hold.current);
      if (!from) throw new Error(S.webPage.lost);
      const reply = await streamFetch(from.uri, { headers: from.headers, signal: stop.signal });
      if (!reply.ok || !reply.body) {
        setTrouble(S.webPage.lost);
        return reply.status >= 500;
      }
      const reader = reply.body.getReader();
      const parts = new Parts();
      for (;;) {
        const { done, value } = await reader.read();
        if (done || !value) return true;
        const came = parts.push(value);
        for (const each of came) if (each.headers["content-type"] === "application/json" && !stop.signal.aborted) told(JSON.parse(new TextDecoder().decode(each.body)) as WebView);
        const last = came.filter((each) => each.headers["content-type"] === "image/jpeg").at(-1);
        if (!last || stop.signal.aborted) continue;
        waiting.current = last.body;
        draw();
      }
    };
    void (async () => {
      try {
        const taken = await engine.webTake(conv, Math.round(width), Math.round(height));
        if (stop.signal.aborted) return;
        hold.current = taken.hold;
        setView(taken);
      } catch (e) {
        if (!stop.signal.aborted) setTrouble(words(e));
        return;
      }
      while (!stop.signal.aborted) {
        try {
          if (!(await read())) return;
        } catch (e) {
          if (!stop.signal.aborted) setTrouble(words(e));
        }
        await new Promise((r) => setTimeout(r, AGAIN_MS));
      }
    })();
    return () => {
      stop.abort();
      waiting.current = null;
      busy.current = 0;
    };
  }, [active, conv, width, height, draw, told]);

  useEffect(
    () => () => {
      if (WEB) for (const each of held.current) if (each?.source.uri) URL.revokeObjectURL(each.source.uri);
    },
    [],
  );

  const touch = useCallback(
    (what: WebTouch) => {
      line.current ??= new TouchLine(async (next) => {
        try {
          told(await engine.webTouch(conv, hold.current, next));
        } catch (e) {
          setTrouble(words(e));
        }
      });
      line.current.push(what);
    },
    [conv, told],
  );

  const scroll = useCallback((x: number, y: number, dx: number, dy: number) => touch({ do: "scroll", x, y, dx, dy }), [touch]);

  const leave = useCallback(async () => {
    await line.current?.finish(LEAVE_MS);
    if (hold.current) await within(LEAVE_MS, engine.webDone(conv, hold.current));
  }, [conv]);

  return { view, slots, shown, drawn, trouble, onDrawn, touch, scroll, leave };
}
