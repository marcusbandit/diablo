import type { Message } from "@diablo/hub";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import type { Found } from "./FindBar";
import { highlight } from "./highlight";

type Chat = { messages: Message[]; loaded: boolean; newer: boolean; open: (around?: number) => Promise<void> };
type Stream = { inner: React.RefObject<HTMLDivElement | null>; show: (id: number) => boolean; follow: () => void; toBottom: () => void };

/**
 * Brings one message of a room into view, reading the page around it when it is not loaded. `route`
 * names one in the address; it is a new object on every visit, so the same link works twice.
 */
export function useJump(route: { at?: number }, chat: Chat, stream: Stream) {
  const { messages, loaded, newer, open } = chat;
  const { inner, show, follow, toBottom } = stream;
  const [found, setFound] = useState<Found>({ query: "", at: null });
  const wanted = useRef<{ id: number; asked?: boolean; read?: boolean } | null>(null);
  const [, again] = useState(0);
  const behind = useRef(newer);
  behind.current = newer;

  const jump = useCallback((id: number) => {
    wanted.current = { id };
    again((n) => n + 1);
  }, []);

  const latest = useCallback(() => {
    wanted.current = null;
    if (!behind.current) return toBottom();
    follow();
    open();
  }, [follow, open, toBottom]);

  const first = useRef(true);
  useEffect(() => {
    if (route.at) jump(route.at);
    else if (!first.current) latest();
    first.current = false;
  }, [route, jump, latest]);

  useLayoutEffect(() => {
    const want = wanted.current;
    if (!want || !loaded) return;
    if (show(want.id) || want.read) wanted.current = null;
    else if (!want.asked) {
      want.asked = true;
      open(want.id).then(() => {
        want.read = true;
        again((n) => n + 1);
      });
    }
  });

  const find = useCallback(
    (next: Found) => {
      setFound(next);
      if (next.at) jump(next.at);
    },
    [jump],
  );

  useEffect(() => {
    highlight(inner.current, found.query, found.at);
    return () => highlight(null, "", null);
  }, [inner, messages, found]);

  return { jump, latest, find };
}
