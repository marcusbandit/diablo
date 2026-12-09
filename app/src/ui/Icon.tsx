import { View } from "react-native";

const bar = (w: number, h: number, ink: string, turn = 0, extra: object = {}) => (
  <View style={{ position: "absolute", width: w, height: h, borderRadius: Math.min(w, h) / 2, backgroundColor: ink, transform: [{ rotate: `${turn}deg` }], ...extra }} />
);

/** An arrow pointing up, for sending. */
export function ArrowUp({ ink }: { ink: string }) {
  return (
    <View style={{ width: 20, height: 20, alignItems: "center", justifyContent: "center" }}>
      {bar(2.4, 15, ink, 0, { top: 3 })}
      <View style={{ position: "absolute", top: 3.5, width: 10, height: 10, borderLeftWidth: 2.4, borderTopWidth: 2.4, borderColor: ink, borderTopLeftRadius: 1.5, transform: [{ rotate: "45deg" }] }} />
    </View>
  );
}

/** An arrow pointing down, for jumping to the newest line. */
export function ArrowDown({ ink }: { ink: string }) {
  return (
    <View style={{ width: 20, height: 20, transform: [{ rotate: "180deg" }] }}>
      <ArrowUp ink={ink} />
    </View>
  );
}

/** An arrow pointing left, for going back. */
export function Back({ ink }: { ink: string }) {
  return (
    <View style={{ width: 22, height: 22, alignItems: "center", justifyContent: "center" }}>
      {bar(16, 2.2, ink, 0, { left: 4 })}
      <View style={{ position: "absolute", left: 4.5, width: 10, height: 10, borderLeftWidth: 2.2, borderBottomWidth: 2.2, borderColor: ink, borderBottomLeftRadius: 1.5, transform: [{ rotate: "45deg" }] }} />
    </View>
  );
}

/** Two lines, the short one under, for the menu. */
export function Menu({ ink }: { ink: string }) {
  return (
    <View style={{ width: 22, height: 22, justifyContent: "center", gap: 6 }}>
      <View style={{ width: 18, height: 2.2, borderRadius: 1.1, backgroundColor: ink, marginLeft: 2 }} />
      <View style={{ width: 11, height: 2.2, borderRadius: 1.1, backgroundColor: ink, marginLeft: 2 }} />
    </View>
  );
}

/** A camera body with its lens, for the room camera. */
export function Camera({ ink }: { ink: string }) {
  return (
    <View style={{ width: 22, height: 22, alignItems: "center", justifyContent: "center" }}>
      <View style={{ position: "absolute", top: 3.5, left: 7, width: 8, height: 4, borderTopLeftRadius: 1.5, borderTopRightRadius: 1.5, backgroundColor: ink }} />
      <View style={{ position: "absolute", top: 6, width: 20, height: 14, borderRadius: 3.5, borderWidth: 2.2, borderColor: ink, alignItems: "center", justifyContent: "center" }}>
        <View style={{ width: 7.5, height: 7.5, borderRadius: 3.75, borderWidth: 2.2, borderColor: ink }} />
      </View>
    </View>
  );
}

/** The power sign: a ring open at the top with a bar through the gap, for turning the camera on and off. */
export function Power({ ink, size = 22 }: { ink: string; size?: number }) {
  const k = size / 22;
  return (
    <View style={{ width: size, height: size }}>
      <View style={{ position: "absolute", top: 3.5 * k, left: 2.5 * k, width: 17 * k, height: 17 * k, borderRadius: 8.5 * k, borderWidth: 2.2 * k, borderColor: ink, borderTopColor: "transparent", transform: [{ rotate: "0deg" }] }} />
      {bar(2.2 * k, 9.5 * k, ink, 0, { top: 1 * k, left: 9.9 * k })}
    </View>
  );
}

/** A stick figure with an arm up, for the pose overlay on the camera. */
export function Figure({ ink }: { ink: string }) {
  return (
    <View style={{ width: 22, height: 22 }}>
      <View style={{ position: "absolute", top: 1, left: 8, width: 6, height: 6, borderRadius: 3, borderWidth: 2, borderColor: ink }} />
      {bar(2.2, 8, ink, 0, { top: 7.5, left: 9.9 })}
      {bar(2.2, 7, ink, -35, { top: 3, left: 14 })}
      {bar(2.2, 6, ink, 40, { top: 7.5, left: 6.5 })}
      {bar(2.2, 7, ink, 20, { top: 14.5, left: 8 })}
      {bar(2.2, 7, ink, -20, { top: 14.5, left: 12 })}
    </View>
  );
}

/** A plus, for attaching. */
export function Plus({ ink, size = 18 }: { ink: string; size?: number }) {
  return (
    <View style={{ width: 20, height: 20, alignItems: "center", justifyContent: "center" }}>
      {bar(2.2, size, ink)}
      {bar(size, 2.2, ink)}
    </View>
  );
}

/** A small cross, for taking something out or closing. */
export function Cross({ ink, size = 12 }: { ink: string; size?: number }) {
  const w = size > 14 ? 2.2 : 2;
  return (
    <View style={{ width: size, height: size, alignItems: "center", justifyContent: "center" }}>
      {bar(w, size * 1.2, ink, 45)}
      {bar(w, size * 1.2, ink, -45)}
    </View>
  );
}

/** A microphone. */
export function Mic({ ink }: { ink: string }) {
  return (
    <View style={{ width: 22, height: 24, alignItems: "center" }}>
      <View style={{ width: 9, height: 14, borderRadius: 4.5, backgroundColor: ink, marginTop: 1 }} />
      <View style={{ position: "absolute", top: 7, width: 15, height: 11, borderLeftWidth: 2, borderRightWidth: 2, borderBottomWidth: 2, borderColor: ink, borderBottomLeftRadius: 8, borderBottomRightRadius: 8 }} />
      <View style={{ position: "absolute", top: 18, width: 2, height: 5, backgroundColor: ink }} />
    </View>
  );
}

/** Four short bars of different heights: his voice, for opening voice mode. */
export function Wave({ ink }: { ink: string }) {
  return (
    <View style={{ width: 22, height: 22, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 2.6 }}>
      {[8, 16, 12, 6].map((h, i) => (
        <View key={i} style={{ width: 2.6, height: h, borderRadius: 1.3, backgroundColor: ink }} />
      ))}
    </View>
  );
}

/** A filled square, for stopping. */
export function Stop({ ink }: { ink: string }) {
  return <View style={{ width: 12, height: 12, borderRadius: 2.5, backgroundColor: ink }} />;
}

/** A chevron pointing right, at the end of a row that opens a page. */
export function Chevron({ ink }: { ink: string }) {
  return <View style={{ width: 8, height: 8, borderRightWidth: 1.8, borderTopWidth: 1.8, borderColor: ink, transform: [{ rotate: "45deg" }], marginRight: 3 }} />;
}

/** The box of a checklist item. */
export function Check({ on, ink, mark }: { on: boolean; ink: string; mark: string }) {
  return (
    <View style={{ width: 18, height: 18, borderRadius: 5, borderWidth: 1.6, borderColor: ink, backgroundColor: on ? ink : "transparent", alignItems: "center" }}>
      {on ? <View style={{ width: 5, height: 10, marginTop: 1, borderRightWidth: 2, borderBottomWidth: 2, borderColor: mark, transform: [{ rotate: "45deg" }] }} /> : null}
    </View>
  );
}

/** A framed picture with a hill and the sun, for photos. */
export function Picture({ ink }: { ink: string }) {
  return (
    <View style={{ width: 22, height: 22, alignItems: "center", justifyContent: "center" }}>
      <View style={{ width: 20, height: 16, borderRadius: 3.5, borderWidth: 1.8, borderColor: ink, overflow: "hidden" }}>
        <View style={{ position: "absolute", top: 2.5, right: 3, width: 4, height: 4, borderRadius: 2, backgroundColor: ink }} />
        <View style={{ position: "absolute", bottom: -7, left: 1, width: 11, height: 11, borderLeftWidth: 1.8, borderTopWidth: 1.8, borderColor: ink, transform: [{ rotate: "45deg" }] }} />
      </View>
    </View>
  );
}

/** A folder, for files. */
export function Folder({ ink }: { ink: string }) {
  return (
    <View style={{ width: 22, height: 22, alignItems: "center", justifyContent: "center" }}>
      <View style={{ position: "absolute", top: 3.5, left: 1, width: 9, height: 5, borderTopLeftRadius: 2.5, borderTopRightRadius: 2.5, borderWidth: 1.8, borderBottomWidth: 0, borderColor: ink }} />
      <View style={{ position: "absolute", top: 6.5, left: 1, width: 20, height: 13, borderRadius: 3, borderWidth: 1.8, borderColor: ink }} />
    </View>
  );
}
