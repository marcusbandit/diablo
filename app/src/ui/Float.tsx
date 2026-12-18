import type { ReactNode } from "react";
import { View } from "react-native";

/** Its child centred just above the box it sits in (or below). The browser lifts it onto the page's top layer instead. */
export function Float({ below, gap, children }: { below?: boolean; gap: number; children: ReactNode }) {
  return (
    <View
      pointerEvents="none"
      style={{ position: "absolute", left: 0, right: 0, alignItems: "center", zIndex: 40, ...(below ? { top: "100%", marginTop: gap } : { bottom: "100%", marginBottom: gap }) }}
    >
      {children}
    </View>
  );
}
