import { useContext, useState } from "react";
import { Linking, Text, View, type LayoutChangeEvent } from "react-native";

import { parseFlight, shortDate, toneOf, type FlightStatus, type Leg, type Notice } from "../flight";
import { S } from "../strings";
import { color, font, radius, space, tone, type } from "../tokens";
import { engine } from "../useEngine";
import { Chip } from "./Ask";
import { BlockSection } from "./section";

const small = { color: color.sub, fontFamily: font.medium, ...type.small } as const;
const PASS = color.bg;
const NOTCH = 14;
const DASH = 6;

export function StatusChip({ status }: { status: FlightStatus | "" }) {
  if (!status) return null;
  return (
    <View style={{ backgroundColor: tone[toneOf(status)], borderRadius: radius.control, paddingHorizontal: space(2.5), paddingVertical: space(1) }}>
      <Text style={{ color: tone.ink, fontFamily: font.heavy, ...type.small }}>{S.flight.status[status]}</Text>
    </View>
  );
}

/** A time with its zone under it, and the old time struck through when the airline moved it. */
function Time({ time, tz, was, later, end, gone, moved, at }: { time: string; tz: string; was: string; later: number; end?: boolean; gone: boolean; moved: boolean; at?: string }) {
  if (!time) return <View />;
  const ink = gone ? color.dim : moved && was ? tone.warn : color.text;
  return (
    <View style={{ alignItems: end ? "flex-end" : "flex-start" }}>
      <View style={{ flexDirection: "row", alignItems: "flex-start", gap: space(0.5) }}>
        <View>
          <Text style={{ color: ink, fontFamily: font.display, ...type.title }}>{time}</Text>
          {gone ? <View style={{ position: "absolute", left: -2, right: -2, top: "50%", height: 2.5, marginTop: -1, borderRadius: 1.25, backgroundColor: tone.fail }} /> : null}
        </View>
        {later ? <Text style={{ ...small, color: ink }}>{later === 1 ? S.flight.nextDay : later > 0 ? `+${later}` : `${later}`}</Text> : null}
      </View>
      {was && was !== time ? <Text style={{ ...small, color: color.dim, textDecorationLine: "line-through" }}>{S.flight.was(was)}</Text> : null}
      {tz ? <Text style={{ ...small, color: color.dim }}>{tz}</Text> : null}
      {at ? <Text style={{ ...small, color: color.sub, textAlign: end ? "right" : "left" }}>{at}</Text> : null}
    </View>
  );
}

/** The plane's path between the two codes: a hairline with a dot at each end and the flight time on it. */
export function Path({ duration }: { duration: string }) {
  return (
    <View style={{ flex: 1, minWidth: space(6), alignItems: "center", justifyContent: "center", paddingHorizontal: space(2) }}>
      <Text numberOfLines={1} style={small}>{duration || " "}</Text>
      <View style={{ width: "100%", flexDirection: "row", alignItems: "center" }}>
        <View style={{ width: 6, height: 6, borderRadius: 3, borderWidth: 1.5, borderColor: color.sub }} />
        <View style={{ flex: 1, height: 1.5, backgroundColor: color.sub }} />
        <View style={{ width: 6, height: 6, borderRadius: 3, backgroundColor: color.sub }} />
      </View>
      <Text numberOfLines={1} style={{ ...small, opacity: 0 }}>{duration || " "}</Text>
    </View>
  );
}

function Cell({ k, v }: { k: string; v: string }) {
  return (
    <View style={{ minWidth: space(12) }}>
      <Text style={{ ...small, color: color.dim }}>{k}</Text>
      <Text style={{ color: color.text, fontFamily: font.heavy, ...type.body }}>{v}</Text>
    </View>
  );
}

function LegView({ leg, first, chip }: { leg: Leg; first: boolean; chip: boolean }) {
  const gone = leg.status === "cancelled";
  const moved = leg.status === "changed" || leg.status === "delayed";
  const head = [leg.flight, leg.airline, shortDate(leg.date)].filter(Boolean).join("  ·  ");
  const cells = [
    [S.flight.terminal, leg.from.terminal],
    [S.flight.gate, leg.from.gate],
    [S.flight.seat, leg.seat],
  ].filter(([, v]) => v);
  const landing = [leg.to.terminal && `${S.flight.terminal} ${leg.to.terminal}`, leg.to.gate && `${S.flight.gate} ${leg.to.gate}`].filter(Boolean).join("  ·  ");
  const route = S.flight.route(leg.from.city || leg.from.code, leg.to.city || leg.to.code);
  const code = { color: gone ? color.dim : color.text, fontFamily: font.display, fontSize: 36, lineHeight: 40, letterSpacing: 1 } as const;
  return (
    <View style={{ gap: space(2.5), paddingTop: first ? 0 : space(4), marginTop: first ? 0 : space(4), borderTopWidth: first ? 0 : 1, borderTopColor: color.line }}>
      {head || chip ? (
        <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: space(2) }}>
          <Text style={{ ...small, flexShrink: 1 }}>{head}</Text>
          {chip ? <StatusChip status={leg.status} /> : null}
        </View>
      ) : null}
      <View accessible accessibilityLabel={route} style={{ flexDirection: "row", alignItems: "center" }}>
        <Text style={code}>{leg.from.code}</Text>
        <Path duration={leg.duration} />
        <Text style={code}>{leg.to.code}</Text>
      </View>
      <View style={{ flexDirection: "row", justifyContent: "space-between", gap: space(3) }}>
        <View style={{ flexShrink: 1 }}>
          {leg.from.city ? <Text style={{ ...small, color: color.sub }}>{leg.from.city}</Text> : null}
          <Time time={leg.depart} tz={leg.departTz} was={leg.wasDepart} later={0} gone={gone} moved={moved} />
        </View>
        <View style={{ flexShrink: 1, alignItems: "flex-end" }}>
          {leg.to.city ? <Text style={{ ...small, color: color.sub, textAlign: "right" }}>{leg.to.city}</Text> : null}
          <Time time={leg.arrive} tz={leg.arriveTz} was={leg.wasArrive} later={leg.later} end gone={gone} moved={moved} at={landing} />
        </View>
      </View>
      {cells.length ? (
        <View style={{ flexDirection: "row", flexWrap: "wrap", columnGap: space(6), rowGap: space(2) }}>
          {cells.map(([k, v]) => (
            <Cell key={k} k={k} v={v} />
          ))}
        </View>
      ) : null}
    </View>
  );
}

/** The tear line of the pass: a notch cut out at each side and a dashed line between them. */
function Tear() {
  const [width, setWidth] = useState(0);
  const dashes = Math.max(0, Math.floor((width - NOTCH * 2) / (DASH * 2)));
  return (
    <View onLayout={(e: LayoutChangeEvent) => setWidth(e.nativeEvent.layout.width)} style={{ height: NOTCH, flexDirection: "row", alignItems: "center", marginHorizontal: -(space(4) + NOTCH / 2) }}>
      <View style={{ width: NOTCH, height: NOTCH, borderRadius: NOTCH / 2, backgroundColor: color.his }} />
      <View style={{ flex: 1, flexDirection: "row", justifyContent: "space-evenly", overflow: "hidden" }}>
        {Array.from({ length: dashes }, (_, i) => (
          <View key={i} style={{ width: DASH, height: 1.5, backgroundColor: color.line }} />
        ))}
      </View>
      <View style={{ width: NOTCH, height: NOTCH, borderRadius: NOTCH / 2, backgroundColor: color.his }} />
    </View>
  );
}

function NoticeView({ n }: { n: Notice }) {
  const section = useContext(BlockSection);
  const bar = n.tone === "fail" ? tone.fail : n.tone === "warn" ? tone.warn : color.hisLine;
  const tap = (o: Notice["options"][number]) => {
    if (o.url) void Linking.openURL(o.url).catch(() => undefined);
    else if (o.say) void engine.send(o.say, section);
  };
  const acts = n.options.filter((o) => o.url || o.say);
  return (
    <View style={{ flexDirection: "row", gap: space(3) }}>
      <View style={{ width: 3, borderRadius: 1.5, backgroundColor: bar }} />
      <View style={{ flex: 1, minWidth: 0, gap: space(1.5) }}>
        {n.title ? <Text style={{ color: color.text, fontFamily: font.heavy, ...type.body }}>{n.title}</Text> : null}
        {n.text ? <Text style={{ color: color.sub, fontFamily: font.regular, ...type.sub }}>{n.text}</Text> : null}
        {n.deadline ? <Text style={{ ...small, color: bar === color.hisLine ? color.sub : bar }}>{S.flight.by(shortDate(n.deadline))}</Text> : null}
        {acts.length ? (
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(2), marginTop: space(1) }}>
            {acts.map((o, i) => (
              <Chip key={i} label={o.label} strong={i === 0 && n.tone === "fail"} onBubble onPress={() => tap(o)} />
            ))}
          </View>
        ) : null}
      </View>
    </View>
  );
}

/** A booking as a boarding pass: every leg with its route, times and seat, then the booking and who flies, then what the airline says. */
export function FlightCard({ b }: { b: Record<string, unknown> }) {
  const f = parseFlight(b);
  if (!f.legs.length) return null;
  const several = f.legs.length > 1;
  const top = f.title || f.airline || f.legs[0].airline;
  return (
    <View style={{ gap: space(3), maxWidth: 560, width: "100%" }}>
      <View style={{ backgroundColor: PASS, borderRadius: radius.field + 4, paddingHorizontal: space(4), paddingVertical: space(4), gap: space(4) }}>
        {top || f.status ? (
          <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: space(2) }}>
            <Text numberOfLines={1} style={{ color: color.text, fontFamily: font.heavy, ...type.body, flexShrink: 1 }}>{top}</Text>
            <StatusChip status={f.status} />
          </View>
        ) : null}
        <View>
          {f.legs.map((l, i) => (
            <LegView key={i} leg={l} first={i === 0} chip={several && l.status !== "" && l.status !== f.status} />
          ))}
        </View>
        {f.booking || f.passengers.length ? (
          <>
            <Tear />
            <View style={{ flexDirection: "row", flexWrap: "wrap", justifyContent: "space-between", columnGap: space(6), rowGap: space(2) }}>
              {f.booking ? <Cell k={S.flight.booking} v={f.booking} /> : null}
              {f.passengers.length ? (
                <View style={{ flexShrink: 1, alignItems: "flex-end" }}>
                  {f.passengers.map((p, i) => (
                    <Text key={i} style={{ color: color.text, fontFamily: font.medium, ...type.sub, textAlign: "right" }}>{p}</Text>
                  ))}
                </View>
              ) : null}
            </View>
          </>
        ) : null}
      </View>
      {f.notices.map((n, i) => (
        <NoticeView key={i} n={n} />
      ))}
    </View>
  );
}
