import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

/** How far from the bottom the way back down is offered. */
const AWAY = 240;

/**
 * The scroll position of the conversation. It stays at the bottom while he is there, holds still
 * once he scrolls up, and keeps the line he reads in place when older messages go in above it.
 * `changed` is everything that can change the height. While `live` is false newer messages are not
 * loaded yet, so the bottom is not the end: it is not held, and `onBottom` asks for more.
 */
export function useStream(changed: unknown[], onTop: () => void, live = true, onBottom?: () => void) {
  const stream = useRef<HTMLDivElement>(null);
  const inner = useRef<HTMLDivElement>(null);
  const anchor = useRef<{ height: number; top: number } | null>(null);
  const stick = useRef(true);
  const lastTop = useRef(0);
  const lastHeight = useRef(0);
  const [away, setAway] = useState(false);
  const atEnd = useRef(live);
  atEnd.current = live;

  useLayoutEffect(() => {
    const el = stream.current;
    if (!el) return;
    if (anchor.current) {
      el.scrollTop = el.scrollHeight - anchor.current.height + anchor.current.top;
      anchor.current = null;
    } else if (stick.current && live) {
      el.scrollTop = el.scrollHeight;
    }
  }, changed);

  // Pictures and pages grow after they load; stay at the bottom while he is there.
  useEffect(() => {
    const el = stream.current;
    const body = inner.current;
    if (!el || !body || typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(() => {
      if (stick.current && atEnd.current && !anchor.current) el.scrollTop = el.scrollHeight;
    });
    watch.observe(body);
    watch.observe(el);
    return () => watch.disconnect();
  }, []);

  const onScroll = () => {
    const el = stream.current;
    if (!el) return;
    // Any scroll up lets go of the bottom at once, however small, so a growing reply never pulls
    // him back. Content that shrinks moves the position up too, and that is not him.
    const left = el.scrollHeight - el.scrollTop - el.clientHeight;
    const up = el.scrollTop < lastTop.current - 1 && el.scrollHeight >= lastHeight.current;
    if (up && left > 1) stick.current = false;
    else if (left < 24) stick.current = live;
    lastTop.current = el.scrollTop;
    lastHeight.current = el.scrollHeight;
    setAway(!stick.current && left > AWAY);
    if (el.scrollTop < 400) onTop();
    if (!live && left < 400) onBottom?.();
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

  /** Puts one message in the middle and lights it up. False when it is not on the page. */
  const show = useCallback((id: number): boolean => {
    const row = inner.current?.querySelector(`[data-id="${id}"]`);
    if (!row) return false;
    stick.current = false;
    anchor.current = null;
    row.scrollIntoView({ block: "center" });
    row.animate(
      [
        { backgroundColor: "color-mix(in srgb, var(--attention) 22%, transparent)", borderRadius: "14px" },
        { backgroundColor: "transparent", borderRadius: "14px" },
      ],
      { duration: 1600, easing: "ease-in" },
    );
    return true;
  }, []);

  const toBottom = useCallback(() => {
    const el = stream.current;
    if (!el) return;
    stick.current = true;
    setAway(false);
    el.scrollTo({ top: el.scrollHeight, behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  }, []);

  return { stream, inner, onScroll, follow, hold, away, toBottom, show };
}
