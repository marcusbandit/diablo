import { View } from "react-native";

const bar = (w: number, h: number, ink: string, turn = 0) => (
  <View style={{ position: "absolute", width: w, height: h, borderRadius: Math.min(w, h) / 2, backgroundColor: ink, transform: [{ rotate: `${turn}deg` }] }} />
);

/** An arrow pointing up, for sending. */
export function ArrowUp({ ink }: { ink: string }) {
  return (
    <View style={{ width: 20, height: 20, alignItems: "center", justifyContent: "center" }}>
      {bar(2.5, 16, ink)}
      <View style={{ position: "absolute", top: 4, width: 11, height: 11, borderLeftWidth: 2.5, borderTopWidth: 2.5, borderColor: ink, borderTopLeftRadius: 1.5, transform: [{ rotate: "45deg" }] }} />
    </View>
  );
}

/** A plus, for attaching. */
export function Plus({ ink }: { ink: string }) {
  return (
    <View style={{ width: 20, height: 20, alignItems: "center", justifyContent: "center" }}>
      {bar(2.5, 16, ink)}
      {bar(16, 2.5, ink)}
    </View>
  );
}

/** A small cross, for taking something out. */
export function Cross({ ink }: { ink: string }) {
  return (
    <View style={{ width: 12, height: 12, alignItems: "center", justifyContent: "center" }}>
      {bar(2, 12, ink, 45)}
      {bar(2, 12, ink, -45)}
    </View>
  );
}

/** The box of a checklist item. */
export function Check({ on, ink, mark }: { on: boolean; ink: string; mark: string }) {
  return (
    <View style={{ width: 16, height: 16, borderRadius: 4, borderWidth: 1.5, borderColor: ink, backgroundColor: on ? ink : "transparent", alignItems: "center" }}>
      {on ? <View style={{ width: 5, height: 9, marginTop: 0.5, borderRightWidth: 2, borderBottomWidth: 2, borderColor: mark, transform: [{ rotate: "45deg" }] }} /> : null}
    </View>
  );
}
