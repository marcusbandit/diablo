import React, { type ReactNode, useLayoutEffect, useRef, useState } from "react";
import { View } from "react-native";

// react-dom ships no types here; this is the one call the browser needs from it.
const { createPortal } = require("react-dom") as { createPortal: (node: ReactNode, into: Element) => ReactNode };

/**
 * Its child drawn over the whole page, centred on the box it sits in and just above it (or below). In the browser every
 * view is its own stacking layer, so a label raised inside one is still covered by the next card; on the page's own top
 * layer nothing can cover it.
 */
export function Float({ below, gap, children }: { below?: boolean; gap: number; children: ReactNode }) {
  const anchor = useRef<React.ComponentRef<typeof View>>(null);
  const [at, setAt] = useState<DOMRect | null>(null);
  useLayoutEffect(() => {
    const place = () => {
      const el = anchor.current as unknown as HTMLElement | null;
      if (el) setAt(el.getBoundingClientRect());
    };
    place();
    window.addEventListener("scroll", place, true);
    return () => window.removeEventListener("scroll", place, true);
  }, []);
  return (
    <>
      <View ref={anchor} pointerEvents="none" style={{ position: "absolute", left: 0, right: 0, top: 0, bottom: 0 }} />
      {at
        ? createPortal(
            <div
              style={{
                position: "fixed",
                left: Math.max(8, Math.min(window.innerWidth - 8, at.left + at.width / 2)),
                top: below ? at.bottom + gap : at.top - gap,
                transform: below ? "translateX(-50%)" : "translate(-50%, -100%)",
                zIndex: 1000,
                pointerEvents: "none",
              }}
            >
              {children}
            </div>,
            document.body,
          )
        : null}
    </>
  );
}
