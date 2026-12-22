import { useCallback, useEffect, useLayoutEffect, useRef } from "react";

/**
 * The scroll position of the conversation. It stays at the bottom while he is there, holds still
 * once he scrolls up, and keeps the line he reads in place when older messages go in above it.
 * `changed` is everything that can change the height.
 */
export function useStream(changed: unknown[], onTop: () => void) {
  const stream = useRef<HTMLDivElement>(null);
  const inner = useRef<HTMLDivElement>(null);
  const anchor = useRef<{ height: number; top: number } | null>(null);
  const stick = useRef(true);
  const lastTop = useRef(0);

  useLayoutEffect(() => {
    const el = stream.current;
    if (!el) return;
    if (anchor.current) {
      el.scrollTop = el.scrollHeight - anchor.current.height + anchor.current.top;
      anchor.current = null;
    } else if (stick.current) {
      el.scrollTop = el.scrollHeight;
    }
  }, changed);

  // Pictures and pages grow after they load; stay at the bottom while he is there.
  useEffect(() => {
    const el = stream.current;
    const body = inner.current;
    if (!el || !body || typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(() => {
      if (stick.current && !anchor.current) el.scrollTop = el.scrollHeight;
    });
    watch.observe(body);
    watch.observe(el);
    return () => watch.disconnect();
  }, []);

  const onScroll = () => {
    const el = stream.current;
    if (!el) return;
    // Only a scroll up lets go of the bottom: content that grows under a programmatic scroll
    // must not read as him scrolling away.
    const near = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
    if (near) stick.current = true;
    else if (el.scrollTop < lastTop.current - 4) stick.current = false;
    lastTop.current = el.scrollTop;
    if (el.scrollTop < 400) onTop();
  };

  /** Go to the bottom on the next change and stay there. */
  const follow = useCallback(() => {
    stick.current = true;
  }, []);

  /** Call right before older messages go in above: what he reads stays where it is. */
  const hold = useCallback(() => {
    const el = stream.current;
    if (el) anchor.current = { height: el.scrollHeight, top: el.scrollTop };
  }, []);

  return { stream, inner, onScroll, follow, hold };
}
