import { router } from "expo-router";
import { memo, type ReactNode, useState } from "react";
import { type LayoutChangeEvent, Pressable, Text, View } from "react-native";

import { fromTask } from "../asks";
import type { Reminder, Task, Trip } from "../engine/wire";
import { shortDate } from "../flight";
import { focusLine } from "../focus";
import { openTalk } from "../layout";
import { countdown, nextLeg, shopping, ticksBySecond, upcoming, work } from "../glance";
import type { Groceries } from "../groceries";
import { S } from "../strings";
import { type Stack, taskTime } from "../tasks";
import { color, font, radius, space, type } from "../tokens";
import { money, stopped, tightest, type Usage } from "../usage";
import { useNow } from "../useNow";
import { openAsk } from "./Ask";
import { Path, StatusChip } from "./Flight";
import { Chevron as Arrow } from "./Icon";

const NOTCH = 14;
const DASH = 6;
const PAD = space(3.5);
const tabular = { fontVariant: ["tabular-nums"] } as const;


/** A panel on the den: a raised block with its room's name on top; the whole block opens the room. */
function Panel({ title, onPress, right, children, fill }: { title: string; onPress: () => void; right?: ReactNode; children: ReactNode; fill?: boolean }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={title}
      style={({ pressed }) => ({
        flex: fill ? 1 : undefined,
        minWidth: 0,
        backgroundColor: pressed ? color.press : color.raised,
        borderRadius: radius.card,
        padding: PAD,
        gap: space(3),
      })}
    >
      <View style={{ flexDirection: "row", alignItems: "center", gap: space(2) }}>
        <Text numberOfLines={1} style={{ flex: 1, minWidth: 0, color: color.sub, fontFamily: font.medium, ...type.sub }}>
          {title}
        </Text>
        {right}
        <Arrow ink={color.dim} />
      </View>
      {children}
    </Pressable>
  );
}

const Quiet = ({ children }: { children: string }) => <Text style={{ color: color.dim, fontFamily: font.regular, ...type.body }}>{children}</Text>;

/** The next reminders, the soonest with its countdown large, each counting down live. */
export const RemindersPanel = memo(function RemindersPanel({ rows }: { rows: Reminder[] | null }) {
  const soon = rows ? upcoming(rows, Date.now() / 1000) : [];
  const first = soon[0];
  const now = useNow(!!first, first && ticksBySecond(first.due, Date.now() / 1000) ? 1000 : 30_000);
  const live = rows ? upcoming(rows, now) : [];
  const [head, ...rest] = live;
  return (
    <Panel title={S.glance.reminders} onPress={() => router.push("/reminders")} fill>
      {!rows ? null : head ? (
        <View style={{ gap: space(3) }}>
          <View style={{ gap: space(1) }}>
            <Text style={{ color: color.text, fontFamily: font.display, ...type.title, ...tabular }}>{countdown(head.due, now)}</Text>
            <Text numberOfLines={2} style={{ color: color.sub, fontFamily: font.medium, ...type.body }}>
              {head.text}
            </Text>
          </View>
          {rest.slice(0, 2).map((r) => (
            <View key={r.id} style={{ gap: space(0.5), paddingTop: space(2.5), borderTopWidth: 1, borderTopColor: color.line }}>
              <Text numberOfLines={1} style={{ color: color.text, fontFamily: font.medium, ...type.sub }}>
                {r.text}
              </Text>
              <Text style={{ color: color.dim, fontFamily: font.medium, ...type.small, ...tabular }}>{S.glance.in(countdown(r.due, now))}</Text>
            </View>
          ))}
        </View>
      ) : (
        <Quiet>{S.glance.noReminders}</Quiet>
      )}
    </Panel>
  );
});

/** How many things to buy, large, and the first few on the list. */
export const GroceriesPanel = memo(function GroceriesPanel({ g }: { g: Groceries | null }) {
  const list = g ? shopping(g) : null;
  return (
    <Panel title={S.glance.groceries} onPress={() => router.push("/groceries")} fill>
      {!list ? null : list.count ? (
        <View style={{ gap: space(2.5) }}>
          <View style={{ flexDirection: "row", alignItems: "baseline", gap: space(2) }}>
            <Text style={{ color: color.text, fontFamily: font.display, fontSize: 44, lineHeight: 48, letterSpacing: -1, ...tabular }}>{list.count}</Text>
            <Text style={{ color: color.sub, fontFamily: font.medium, ...type.body }}>{S.glance.toBuy}</Text>
          </View>
          <View style={{ gap: space(1) }}>
            {list.top.map((name, i) => (
              <Text key={i} numberOfLines={1} style={{ color: color.text, fontFamily: font.medium, ...type.sub }}>
                {name}
              </Text>
            ))}
            {list.more ? <Text style={{ color: color.dim, fontFamily: font.medium, ...type.sub }}>{S.needs.more(list.more)}</Text> : null}
          </View>
        </View>
      ) : (
        <Quiet>{S.glance.nothingToBuy}</Quiet>
      )}
    </Panel>
  );
});

function Dot({ t }: { t: Task }) {
  const ring = t.state === "queued";
  const fill = t.state === "waiting" ? color.attention : color.sub;
  return <View style={{ width: 8, height: 8, borderRadius: 4, marginTop: 6, borderWidth: ring ? 1.5 : 0, borderColor: color.dim, backgroundColor: ring ? "transparent" : fill }} />;
}

function WorkRow({ t, now }: { t: Task; now: number }) {
  const ask = t.state === "waiting" ? fromTask(t) : null;
  const right = t.state === "working" ? taskTime(t, now) : S.tasks.state[t.state];
  const line = ask ? ask.question : t.step;
  return (
    <Pressable
      onPress={() => (ask ? openAsk(ask) : router.push("/work"))}
      accessibilityRole="button"
      style={({ pressed }) => ({ flexDirection: "row", gap: space(2.5), opacity: pressed ? 0.7 : 1 })}
    >
      <Dot t={t} />
      <View style={{ flex: 1, minWidth: 0, gap: space(0.5) }}>
        <View style={{ flexDirection: "row", alignItems: "baseline", gap: space(3) }}>
          <Text numberOfLines={1} style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.medium, ...type.body }}>
            {t.title}
          </Text>
          <Text style={{ color: t.state === "waiting" ? color.attention : color.dim, fontFamily: font.medium, ...type.sub, ...tabular }}>{right}</Text>
        </View>
        {line ? (
          <Text numberOfLines={ask ? 2 : 1} style={{ color: ask ? color.sub : color.dim, fontFamily: font.regular, ...type.sub }}>
            {line}
          </Text>
        ) : null}
      </View>
    </Pressable>
  );
}

/** Work he runs: what waits on you first, then what runs. Gone when there is none at all. */
export const WorkPanel = memo(function WorkPanel({ stack }: { stack: Stack }) {
  const { cards, more } = work(stack);
  const now = useNow(stack.running.some((t) => t.state === "working"));
  if (!cards.length && !stack.finished.length) return null;
  const failed = stack.finished.filter((t) => t.state === "failed").length;
  const done = stack.finished.length - failed;
  return (
    <Panel title={S.glance.work} onPress={() => router.push("/work")}>
      {cards.length ? (
        <View style={{ gap: space(3) }}>
          {cards.map((t) => (
            <WorkRow key={t.id} t={t} now={now} />
          ))}
        </View>
      ) : null}
      {more || stack.finished.length ? (
        <Text style={{ color: color.dim, fontFamily: font.medium, ...type.sub }}>
          {[more ? S.needs.more(more) : "", failed ? S.tasks.failed(failed) : "", done ? S.glance.done(done) : ""].filter(Boolean).join(S.live.sep)}
        </Text>
      ) : null}
    </Panel>
  );
});

export const UsagePanel = memo(function UsagePanel({ u }: { u: Usage | null }) {
  const out = u?.services.find((s) => s.active && stopped(s));
  const near = u ? tightest(u) : null;
  const limit = out ? { name: out.name, left: 0, state: "out" } : near ? { name: near.service.name, left: near.limit.left, state: near.limit.state } : null;
  return (
    <Panel title={S.rooms.usage} onPress={() => router.push("/usage")}>
      {u ? (
        <View style={{ flexDirection: "row", alignItems: "baseline", gap: space(3) }}>
          <Text numberOfLines={1} style={{ flex: 1, minWidth: 0, color: color.sub, fontFamily: font.medium, ...type.body }}>
            {u.total.cost !== null && u.total.state === "at least" ? S.usage.atLeast("") : ""}
            <Text style={{ color: color.text, fontFamily: font.display, ...type.title }}>{u.total.cost === null ? S.usage.unknown : money(u.total.cost)}</Text>
            {` ${S.usage.spentToday}`}
          </Text>
          {limit ? (
            <Text numberOfLines={1} style={{ flexShrink: 1, color: limit.state === "ok" ? color.sub : color.attention, fontFamily: font.medium, ...type.sub, ...tabular }}>
              {`${limit.name} ${limit.state === "out" ? S.usage.state.out.toLowerCase() : S.usage.left(`${Math.round(limit.left * 100)}%`)}`}
            </Text>
          ) : null}
        </View>
      ) : null}
    </Panel>
  );
});

/** The pass's tear line across the panel, notched at both edges in the den's own colour. */
function Tear() {
  const [width, setWidth] = useState(0);
  const dashes = Math.max(0, Math.floor((width - NOTCH * 2) / (DASH * 2)));
  return (
    <View onLayout={(e: LayoutChangeEvent) => setWidth(e.nativeEvent.layout.width)} style={{ height: NOTCH, flexDirection: "row", alignItems: "center", marginHorizontal: -(PAD + NOTCH / 2) }}>
      <View style={{ width: NOTCH, height: NOTCH, borderRadius: NOTCH / 2, backgroundColor: color.bg }} />
      <View style={{ flex: 1, flexDirection: "row", justifyContent: "space-evenly", overflow: "hidden" }}>
        {Array.from({ length: dashes }, (_, i) => (
          <View key={i} style={{ width: DASH, height: 1.5, backgroundColor: color.line }} />
        ))}
      </View>
      <View style={{ width: NOTCH, height: NOTCH, borderRadius: NOTCH / 2, backgroundColor: color.bg }} />
    </View>
  );
}

/** The nearest flight as a small boarding pass: its next leg's codes and times, the date, and how long until it leaves. Opens the reply it came in. */
export const TripPanel = memo(function TripPanel({ trip, split }: { trip: Trip | null; split: boolean }) {
  const shown = nextLeg(trip);
  const soon = !!trip && trip.departs > Date.now() / 1000 && ticksBySecond(trip.departs, Date.now() / 1000);
  const now = useNow(!!shown, soon ? 1000 : 30_000);
  if (!trip || !shown) return null;
  const { flight, leg } = shown;
  const gone = leg.status === "cancelled";
  const status = flight.legs.length === 1 ? leg.status || flight.status : leg.status;
  const left = trip.departs <= now;
  const code = { color: gone ? color.dim : color.text, fontFamily: font.display, ...type.head, letterSpacing: 1 } as const;
  const time = { color: gone ? color.dim : color.text, fontFamily: font.heavy, ...type.body, ...tabular } as const;
  const open = () => {
    focusLine(trip.section || "diablo", trip.message);
    if (!split) openTalk();
  };
  return (
    <Panel title={S.glance.trip} onPress={open} right={<StatusChip status={status} />}>
      <View accessible accessibilityLabel={S.flight.route(leg.from.city || leg.from.code, leg.to.city || leg.to.code)} style={{ gap: space(1) }}>
        <View style={{ flexDirection: "row", alignItems: "center" }}>
          <Text style={code}>{leg.from.code}</Text>
          <Path duration={leg.duration} />
          <Text style={code}>{leg.to.code}</Text>
        </View>
        <View style={{ flexDirection: "row", justifyContent: "space-between", gap: space(3) }}>
          <Text style={[time, gone ? { textDecorationLine: "line-through" } : null]}>{leg.depart}</Text>
          <Text style={[time, gone ? { textDecorationLine: "line-through" } : null]}>
            {leg.arrive}
            {leg.later ? <Text style={{ color: color.sub, fontFamily: font.medium, ...type.small }}>{leg.later > 0 ? ` +${leg.later}` : ` ${leg.later}`}</Text> : null}
          </Text>
        </View>
      </View>
      <Tear />
      <View style={{ flexDirection: "row", alignItems: "baseline", justifyContent: "space-between", gap: space(3) }}>
        <Text numberOfLines={1} style={{ flex: 1, minWidth: 0, color: color.sub, fontFamily: font.medium, ...type.sub }}>
          {[shortDate(leg.date), leg.flight].filter(Boolean).join(S.live.sep)}
        </Text>
        {gone ? null : <Text style={{ color: color.text, fontFamily: font.heavy, ...type.sub, ...tabular }}>{left ? S.glance.departed : S.glance.in(countdown(trip.departs, now))}</Text>}
      </View>
    </Panel>
  );
});
