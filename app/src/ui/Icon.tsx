import type { ReactNode } from "react";
import { View } from "react-native";
import Svg, { Circle, Path } from "react-native-svg";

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

/** A ring open at the top right with an arrow head, for loading again. */
export function Reload({ ink }: { ink: string }) {
  return (
    <View style={{ width: 22, height: 22 }}>
      <View style={{ position: "absolute", top: 3, left: 3, width: 16, height: 16, borderRadius: 8, borderWidth: 2.2, borderColor: ink, borderRightColor: "transparent", transform: [{ rotate: "-10deg" }] }} />
      <View style={{ position: "absolute", top: 3.5, left: 14, width: 0, height: 0, borderLeftWidth: 6.5, borderBottomWidth: 6.5, borderLeftColor: "transparent", borderBottomColor: ink }} />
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

/** A camera body with its lens. */
export function Camera({ ink, line = 2.2 }: { ink: string; line?: number }) {
  return (
    <View style={{ width: 22, height: 22, alignItems: "center", justifyContent: "center" }}>
      <View style={{ position: "absolute", top: 3.5, left: 7, width: 8, height: 4, borderTopLeftRadius: 1.5, borderTopRightRadius: 1.5, backgroundColor: ink }} />
      <View style={{ position: "absolute", top: 6, width: 20, height: 14, borderRadius: 3.5, borderWidth: line, borderColor: ink, alignItems: "center", justifyContent: "center" }}>
        <View style={{ width: 7.5, height: 7.5, borderRadius: 3.75, borderWidth: line, borderColor: ink }} />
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

export const MicLine = ({ ink }: { ink: string }) => (
  <Glyph ink={ink}>
      <Path d="M12 2.500a3.200 3.200 0 0 1 3.200 3.200v5.600a3.200 3.200 0 0 1-6.400 0V5.700A3.200 3.200 0 0 1 12 2.500Z" />
      <Path d="M5.200 11.200a6.800 6.800 0 0 0 13.600 0" />
      <Path d="M12 18v3.500" />
  </Glyph>
);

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

const STRIPES = [2.2, 1.2, 2.2, 1.2];

/** A barcode between the corners of a viewfinder, for scanning a package. */
export function Barcode({ ink, size = 22 }: { ink: string; size?: number }) {
  const k = size / 22;
  const corner = { position: "absolute", width: 6 * k, height: 6 * k, borderColor: ink } as const;
  const line = 2 * k;
  return (
    <View style={{ width: size, height: size, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 1.6 * k }}>
      <View style={[corner, { top: 1 * k, left: 0, borderTopWidth: line, borderLeftWidth: line, borderTopLeftRadius: 2.5 * k }]} />
      <View style={[corner, { top: 1 * k, right: 0, borderTopWidth: line, borderRightWidth: line, borderTopRightRadius: 2.5 * k }]} />
      <View style={[corner, { bottom: 1 * k, left: 0, borderBottomWidth: line, borderLeftWidth: line, borderBottomLeftRadius: 2.5 * k }]} />
      <View style={[corner, { bottom: 1 * k, right: 0, borderBottomWidth: line, borderRightWidth: line, borderBottomRightRadius: 2.5 * k }]} />
      {STRIPES.map((w, i) => (
        <View key={i} style={{ width: w * k, height: 10 * k, backgroundColor: ink }} />
      ))}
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

/** The frame the sidebar's icons share: one size, one line weight. */
function Glyph({ ink, children }: { ink: string; children: ReactNode }) {
  return (
    <Svg width={22} height={22} viewBox="0 0 24 24" fill="none" stroke={ink} strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      {children}
    </Svg>
  );
}

/** A loudspeaker, for replies read aloud. */
export const Speaker = ({ ink }: { ink: string }) => (
  <Glyph ink={ink}>
      <Path d="M4 9.500h3.500L12 5.500v13l-4.500-4H4Z" />
      <Path d="M15.500 9a4.200 4.200 0 0 1 0 6" />
      <Path d="M18 6.500a7.800 7.800 0 0 1 0 11" />
  </Glyph>
);

/** The loudspeaker with a cross over where its sound would be, for the earpiece. */
export const SpeakerOff = ({ ink }: { ink: string }) => (
  <Glyph ink={ink}>
      <Path d="M4 9.500h3.500L12 5.500v13l-4.500-4H4Z" />
      <Path d="M16 9.500l5 5" />
      <Path d="M21 9.500l-5 5" />
  </Glyph>
);

export const TextLines = ({ ink }: { ink: string }) => (
  <Glyph ink={ink}>
      <Path d="M4 7h16" />
      <Path d="M4 12h16" />
      <Path d="M4 17h9" />
  </Glyph>
);

/** A ring with an exclamation mark, for what needs you. */
export const Alert = ({ ink }: { ink: string }) => (
  <Glyph ink={ink}>
      <Path d="M12 7.5v5" />
      <Path d="M12 16.4v.1" />
      <Circle cx={12} cy={12} r={9} />
  </Glyph>
);

/** A bell, for reminders. */
export const Bell = ({ ink }: { ink: string }) => (
  <Glyph ink={ink}>
      <Path d="M6 10a6 6 0 0 1 12 0c0 4.500 2 5.500 2 7H4c0-1.500 2-2.500 2-7Z" />
      <Path d="M10 20.500a2.300 2.300 0 0 0 4 0" />
  </Glyph>
);

/** A briefcase, for his work. */
export const Briefcase = ({ ink }: { ink: string }) => (
  <Glyph ink={ink}>
      <Path d="M5 8h14a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2Z" />
      <Path d="M8.500 8V6a2 2 0 0 1 2-2h3a2 2 0 0 1 2 2v2" />
      <Path d="M3 13h18" />
  </Glyph>
);

/** A paper plane, for the next trip. */
export const Plane = ({ ink }: { ink: string }) => (
  <Glyph ink={ink}>
      <Path d="M21 3 10.500 13.500" />
      <Path d="M21 3l-6.500 18-4-7.500L3 9.500Z" />
  </Glyph>
);

/** A shopping basket, for groceries. */
export const Basket = ({ ink }: { ink: string }) => (
  <Glyph ink={ink}>
      <Path d="M3 9.500h18l-1.700 8.900a2 2 0 0 1-2 1.600H6.700a2 2 0 0 1-2-1.600Z" />
      <Path d="M7.500 9.500 11 4" />
      <Path d="M16.500 9.500 13 4" />
      <Path d="M9.500 13.500v2.500" />
      <Path d="M14.500 13.500v2.500" />
  </Glyph>
);

/** A fork and a knife, for meals. */
export const Cutlery = ({ ink }: { ink: string }) => (
  <Glyph ink={ink}>
      <Path d="M7 3v18" />
      <Path d="M4 3v4.500a3 3 0 0 0 6 0V3" />
      <Path d="M17 21v-7" />
      <Path d="M17 14h-2.500V8c0-3 1-5 2.500-5Z" />
  </Glyph>
);

/** A dumbbell, for workouts. */
export const Dumbbell = ({ ink }: { ink: string }) => (
  <Glyph ink={ink}>
      <Path d="M7 12h10" />
      <Path d="M7 6.500v11" />
      <Path d="M17 6.500v11" />
      <Path d="M3 9.500v5" />
      <Path d="M21 9.500v5" />
  </Glyph>
);

/** A torii gate, for Japanese. */
export const Torii = ({ ink }: { ink: string }) => (
  <Glyph ink={ink}>
      <Path d="M3 4.500c6 1.500 12 1.500 18 0" />
      <Path d="M5 10h14" />
      <Path d="M7.500 5.500V20.500" />
      <Path d="M16.500 5.500V20.500" />
  </Glyph>
);

/** A calendar page, for his plans over time. */
export const Calendar = ({ ink }: { ink: string }) => (
  <Glyph ink={ink}>
      <Path d="M5 5.500h14a2 2 0 0 1 2 2V19a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7.500a2 2 0 0 1 2-2Z" />
      <Path d="M3 10.500h18" />
      <Path d="M8 3v4.500" />
      <Path d="M16 3v4.500" />
  </Glyph>
);

export const Meter = ({ ink }: { ink: string }) => (
  <Glyph ink={ink}>
      <Path d="M4.600 18.500a9 9 0 1 1 14.800 0" />
      <Path d="M12 14l4-5" />
      <Circle cx={12} cy={14} r={1} />
  </Glyph>
);

/** An open book, for what he knows. */
export const Book = ({ ink }: { ink: string }) => (
  <Glyph ink={ink}>
      <Path d="M12 6.500c-2-1.500-5-2-8.500-2V18c3.500 0 6.500.5 8.500 2 2-1.500 5-2 8.500-2V4.500c-3.500 0-6.500.5-8.500 2Z" />
      <Path d="M12 6.500V20" />
  </Glyph>
);

/** Two sliders, for settings. */
export const Sliders = ({ ink }: { ink: string }) => (
  <Glyph ink={ink}>
      <Path d="M4 7.500h8" />
      <Path d="M17 7.500h3" />
      <Path d="M4 16.500h3" />
      <Path d="M12 16.500h8" />
      <Circle cx={14.5} cy={7.5} r={2.5} />
      <Circle cx={9.5} cy={16.5} r={2.5} />
  </Glyph>
);

/** A question mark in a ring, for asking about the open question. */
export const Question = ({ ink }: { ink: string }) => (
  <Glyph ink={ink}>
      <Circle cx={12} cy={12} r={9} />
      <Path d="M9.500 9.500a2.600 2.600 0 1 1 3.600 2.400c-.700.300-1.100.900-1.100 1.600v.500" />
      <Path d="M12 16.900v.1" />
  </Glyph>
);

/** A triangle pointing right, for playing a recording. */
export const Play = ({ ink }: { ink: string }) => (
  <Glyph ink={ink}>
      <Path d="M8 5.500v13l10.500-6.500Z" fill={ink} />
  </Glyph>
);
