import { router, useFocusEffect } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ActivityIndicator, Pressable, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { KeyboardAwareScrollView } from "react-native-keyboard-controller";

import { doing, needsYou } from "../src/engine/derive";
import { cause } from "../src/engine/hubload";
import { countdown } from "../src/glance";
import { headTime } from "../src/groups";
import { mood } from "../src/mood";
import { MoodBlock } from "../src/MoodBlock";
import { S } from "../src/strings";
import { color, font, radius, space, type } from "../src/tokens";
import { Meter } from "../src/ui/Charts";
import { LeftControl } from "../src/ui/LeftControl";
import { SetupNotice } from "../src/ui/SetupNotice";
import { UsageChart } from "../src/ui/UsageChart";
import { amountIn, calls, compact, type Counted, costText, type Limit, METRICS, type Metric, meterLook, modelRows, money, pace, planText, ranked, readUsage, type Service, serviceText, slots, slotText, SPANS, tintOf, type Unread, type Usage } from "../src/usage";
import { engine, useEngine } from "../src/useEngine";
import { useNow } from "../src/useNow";
import { useWhere } from "../src/where";

const SECTION = "home";
const MAX = 880;
const TWO_COLUMNS = 620;
const EVERY_MS = 5 * 60_000;
const DOT = 9;
const T = S.usage;
const tabular = { fontVariant: ["tabular-nums"] } as const;
const midline = (text: string) => text.charAt(0).toLowerCase() + text.slice(1);
const back = () => (router.canGoBack() ? router.back() : router.replace("/"));

const kept = new Map<number, Usage>();
const choice: { metric: Metric; days: number } = { metric: "cost", days: 30 };

function Segments<K extends string | number>({ options, value, label, onPick }: { options: { key: K; name: string }[]; value: K; label: string; onPick: (key: K) => void }) {
  return (
    <View accessibilityRole="radiogroup" accessibilityLabel={label} style={{ flexDirection: "row", padding: 3, borderRadius: radius.control, backgroundColor: color.raised }}>
      {options.map((o) => {
        const on = o.key === value;
        return (
          <Pressable
            key={o.key}
            onPress={() => onPick(o.key)}
            accessibilityRole="radio"
            accessibilityState={{ checked: on }}
            hitSlop={{ top: 4, bottom: 4 }}
            style={({ pressed }) => ({ flex: 1, height: 38, alignItems: "center", justifyContent: "center", borderRadius: radius.control - 3, backgroundColor: on ? color.press : pressed ? color.line : "transparent" })}
          >
            <Text numberOfLines={1} style={{ color: on ? color.text : color.sub, fontFamily: font.medium, ...type.sub }}>
              {o.name}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}

const Heading = ({ children }: { children: string }) => <Text style={{ color: color.text, fontFamily: font.display, ...type.title }}>{children}</Text>;
const Rule = () => <View style={{ height: 1, backgroundColor: color.line }} />;
const Dot = ({ id }: { id: string }) => <View style={{ width: DOT, height: DOT, borderRadius: DOT / 2, backgroundColor: tintOf(id) }} />;

function Total({ u, metric }: { u: Usage; metric: Counted }) {
  const t = u.total;
  const flat = u.services.filter((s) => s.state === "plan").map((s) => s.name).join(", ");
  const least = metric === "cost" && t.cost !== null && t.state === "at least";
  const figure = metric === "tokens" ? compact(t.tokens) : t.cost === null ? T.unknown : money(t.cost);
  return (
    <View>
      {least ? <Text style={{ color: color.sub, fontFamily: font.medium, ...type.body }}>{T.atLeast("").trim()}</Text> : null}
      <Text style={{ color: color.text, fontFamily: font.display, ...type.big, letterSpacing: -1 }}>{figure}</Text>
      {metric === "cost" && flat ? <Text style={{ color: color.sub, fontFamily: font.medium, ...type.body }}>{t.plan && !t.planUnknown ? T.plus(planText(t.plan), flat) : T.plusFlat(flat)}</Text> : null}
      {metric === "tokens" ? <Text style={{ color: color.sub, fontFamily: font.medium, ...type.body }}>{T.tokens}</Text> : null}
      <Text style={{ color: color.dim, fontFamily: font.regular, ...type.body }}>{calls(t.calls, "call")}</Text>
    </View>
  );
}

function Failure({ s }: { s: Service }) {
  if (!s.error) return null;
  return <Text style={{ color: color.attention, fontFamily: font.regular, ...type.sub }}>{s.checked ? T.failedSince(s.name, s.error, headTime(s.checked)) : T.failed(s.name, s.error)}</Text>;
}

function ServiceRow({ s, metric, on, dimmed, onPress }: { s: Service; metric: Counted; on: boolean; dimmed: boolean; onPress: () => void }) {
  const value = serviceText(s, metric);
  const told = metric === "tokens" ? s.tokens > 0 : s.cost !== null || s.state === "plan";
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityState={{ selected: on }}
      accessibilityLabel={`${s.name}, ${value}, ${calls(s.calls, s.word)}`}
      style={({ pressed }) => ({ marginHorizontal: -space(3), paddingHorizontal: space(3), paddingVertical: space(2.5), borderRadius: radius.field, backgroundColor: on ? color.raised : pressed ? color.press : "transparent", opacity: dimmed ? 0.5 : 1 })}
    >
      <View style={{ flexDirection: "row", alignItems: "center", gap: space(2.5) }}>
        <Dot id={s.id} />
        <Text numberOfLines={1} style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.medium, ...type.row }}>
          {s.name}
        </Text>
        <Text style={{ color: told ? color.text : color.dim, fontFamily: font.medium, ...type.row, ...tabular }}>{value}</Text>
      </View>
      <View style={{ paddingLeft: DOT + space(2.5) }}>
        <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub, ...tabular }}>{calls(s.calls, s.word)}</Text>
        <Failure s={s} />
      </View>
    </Pressable>
  );
}

function Breakdown({ u, list, metric }: { u: Usage; list: Service[]; metric: Counted }) {
  const [by, setBy] = useState<"model" | "time">("model");
  const models = useMemo(() => modelRows(list, metric), [list, metric]);
  const times = useMemo(() => slots(u.chart, list, metric).filter((s) => s.parts.length).reverse(), [u, list, metric]);
  const loose = metric === "cost" ? list.reduce((sum, s) => sum + s.unplaced, 0) : 0;
  const row = (key: string, id: string | null, name: string, under: string, value: string, known: boolean) => (
    <View key={key}>
      <Rule />
      <View accessible style={{ flexDirection: "row", gap: space(2.5), paddingVertical: space(2.5) }}>
        {id ? (
          <View style={{ height: type.body.lineHeight, justifyContent: "center" }}>
            <Dot id={id} />
          </View>
        ) : null}
        <View style={{ flex: 1, minWidth: 0 }}>
          <Text style={{ color: color.text, fontFamily: font.medium, ...type.body }}>{name}</Text>
          {under ? <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub, ...tabular }}>{under}</Text> : null}
        </View>
        <Text style={{ color: known ? color.text : color.dim, fontFamily: font.medium, ...type.body, ...tabular }}>{value}</Text>
      </View>
    </View>
  );
  return (
    <View style={{ gap: space(3) }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space(4) }}>
        <View style={{ flex: 1, minWidth: 0 }}>
          <Heading>{T.breakdown}</Heading>
        </View>
        <View style={{ width: 168 }}>
          <Segments
            label={T.breakdown}
            value={by}
            onPick={setBy}
            options={[
              { key: "model", name: T.by.model },
              { key: "time", name: T.by[u.chart.step] },
            ]}
          />
        </View>
      </View>
      <View>
        {by === "model"
          ? models.map((m, i) =>
              row(`${m.service.id}${m.name ?? ""}${i}`, m.service.id, m.name ?? T.rest, [m.service.name, m.calls ? calls(m.calls, m.service.word) : ""].filter(Boolean).join(S.live.sep), metric === "tokens" ? compact(m.tokens) : costText(m.cost, m.state), metric === "tokens" || m.cost !== null),
            )
          : times.map((t) =>
              row(String(t.at), null, t.name, list.length === 1 ? "" : t.parts.map((p) => (t.parts.length > 1 ? `${p.service.name} ${midline(slotText(p.value, p.unpriced, metric))}` : p.service.name)).join(S.live.sep), slotText(t.total, t.state !== "exact", metric), t.state !== "unknown"),
            )}
        {by === "time" && loose >= 0.005 ? row("loose", null, T.unplaced[u.chart.step], "", money(loose), true) : null}
        {(by === "model" ? models : times).length ? null : <Text style={{ color: color.dim, fontFamily: font.regular, ...type.body }}>{by === "model" ? T.noModels : T.nothing}</Text>}
      </View>
    </View>
  );
}

function Spending({ u, metric, wide }: { u: Usage; metric: Counted; wide: boolean }) {
  const [only, setOnly] = useState<string | null>(null);
  const all = useMemo(() => ranked(u.services, metric), [u, metric]);
  const one = all.find((s) => s.id === only);
  const list = useMemo(() => (one ? [one] : all), [one, all]);
  if (!all.length) return <Text style={{ color: color.sub, fontFamily: font.regular, ...type.body }}>{T.empty}</Text>;
  const chart = (
    <View style={{ flex: wide ? 1.7 : undefined, minWidth: 0, gap: space(2) }}>
      <Heading>{T.chart[metric][u.chart.step]}</Heading>
      <UsageChart chart={u.chart} services={list} metric={metric} height={wide ? 340 : 200} />
    </View>
  );
  const services = (
    <View>
      {all.map((s) => (
        <ServiceRow key={s.id} s={s} metric={metric} on={s.id === one?.id} dimmed={!!one && s.id !== one.id} onPress={() => setOnly(s.id === one?.id ? null : s.id)} />
      ))}
    </View>
  );
  return (
    <View style={{ gap: space(6) }}>
      {wide ? (
        <View style={{ flexDirection: "row", gap: space(8) }}>
          <View style={{ flex: 1, minWidth: 0, gap: space(4) }}>
            <Total u={u} metric={metric} />
            {services}
          </View>
          {chart}
        </View>
      ) : (
        <>
          <Total u={u} metric={metric} />
          <View style={{ gap: space(3) }}>
            {chart}
            {services}
          </View>
        </>
      )}
      {u.total.calls ? <Breakdown u={u} list={list} metric={metric} /> : null}
    </View>
  );
}

function LimitRow({ l, id, now }: { l: Limit; id: string; now: number }) {
  const ink = l.state === "ok" ? color.text : color.attention;
  const look = meterLook(id, l.state);
  const left = l.amount === null ? `${Math.round(l.left * 100)}%` : amountIn(l.amount, l.unit);
  const speed = pace(l);
  const resets = l.resets === null ? "" : l.resets > now ? T.resets(countdown(l.resets, now)) : T.resetNow;
  const under = [l.state === "near" ? T.state.near : "", resets, speed ? T.pace[speed] : ""].filter(Boolean).join(S.live.sep);
  return (
    <View accessible style={{ gap: space(2) }}>
      <View style={{ flexDirection: "row", alignItems: "baseline", gap: space(3) }}>
        <Text style={{ flex: 1, minWidth: 0, color: color.sub, fontFamily: font.medium, ...type.body }}>{l.label}</Text>
        <Text style={{ color: ink, fontFamily: font.medium, ...type.row, ...tabular }}>{l.state === "out" ? T.state.out : T.left(left)}</Text>
      </View>
      <Meter share={l.left} tick={l.state === "out" ? null : l.even} tickInk={look.tick} tickEdge={look.tickEdge} edge={look.edge} ink={look.fill} height={10} />
      {under ? <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub, ...tabular }}>{under}</Text> : null}
    </View>
  );
}

function UnreadRow({ u }: { u: Unread }) {
  return (
    <View accessible style={{ gap: space(2) }}>
      <View style={{ flexDirection: "row", alignItems: "baseline", gap: space(3) }}>
        <Text style={{ flex: 1, minWidth: 0, color: color.sub, fontFamily: font.medium, ...type.body }}>{u.label}</Text>
        <Text style={{ color: color.dim, fontFamily: font.medium, ...type.row }}>{T.notReported}</Text>
      </View>
      <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub }}>{T.notReportedWhy}</Text>
    </View>
  );
}

function Limits({ u, reload }: { u: Usage; reload: () => void }) {
  const now = useNow(true, 30_000);
  const list = u.services.filter((s) => s.limits.length || s.unread.length || s.balance || s.status === "out" || s.error || s.setup || s.figure?.editable);
  if (!list.length) return <Text style={{ color: color.sub, fontFamily: font.regular, ...type.body }}>{T.noLimits}</Text>;
  return (
    <View style={{ gap: space(3) }}>
      {list.map((s) => (
        <View key={s.id} style={{ gap: space(4), padding: space(4), borderRadius: radius.card, backgroundColor: color.raised }}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: space(2.5) }}>
            <Dot id={s.id} />
            <Text numberOfLines={1} style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.display, ...type.title }}>
              {s.name}
            </Text>
            {s.balance ? <Text style={{ color: color.text, fontFamily: font.medium, ...type.row, ...tabular }}>{T.left(amountIn(s.balance.amount, s.balance.unit))}</Text> : s.status === "out" && !s.limits.length ? <Text style={{ color: color.attention, fontFamily: font.medium, ...type.row }}>{T.state.out}</Text> : null}
          </View>
          {s.unread.map((u) => (
            <UnreadRow key={u.name} u={u} />
          ))}
          {s.limits.map((l, i) => (
            <LimitRow key={`${l.label}${i}`} l={l} id={s.id} now={now} />
          ))}
          {s.figure ? (
            <LeftControl
              figure={s.figure}
              name={s.name}
              asOf={s.setup?.code === "unreachable" ? s.checked : null}
              onSave={(value) => engine.setUsageLeft(s.id, value).then((ok) => (ok ? (reload(), null) : T.saveFailed))}
            />
          ) : null}
          {s.setup ? (
            <SetupNotice
              problem={s.setup}
              onCheck={() => engine.checkUsage(s.id).then((ok) => (ok && reload(), ok))}
            />
          ) : (
            <Failure s={s} />
          )}
        </View>
      ))}
    </View>
  );
}

export default function UsageRoom() {
  const insets = useSafeAreaInsets();
  const s = useEngine((x) => x);
  const now = doing(s, false);
  const m = mood(now, needsYou(s), s.link, cause(s.hubWatch, Date.now()));
  const online = s.link === "online";

  const [metric, setMetric] = useState<Metric>(choice.metric);
  const [days, setDays] = useState(choice.days);
  const [got, setGot] = useState<Usage | null>(() => kept.get(choice.days) ?? null);
  const [failed, setFailed] = useState(false);
  const [width, setWidth] = useState(0);
  const asked = useRef(0);
  useWhere(SECTION, [S.rooms.usage, T.metric[metric], metric === "limits" ? "" : T.spans[days]]);

  const load = useCallback(() => {
    const id = ++asked.current;
    void engine.usage(days).then((body) => {
      const read = readUsage(body);
      if (read) kept.set(days, read);
      if (id !== asked.current) return;
      if (read) setGot(read);
      setFailed(!read);
    });
  }, [days]);

  useFocusEffect(
    useCallback(() => {
      const had = kept.get(days);
      if (had) setGot(had);
      load();
      const timer = setInterval(load, EVERY_MS);
      return () => clearInterval(timer);
    }, [load, days]),
  );
  useEffect(() => {
    if (online) load();
  }, [online, load]);

  const pick = (next: Partial<typeof choice>) => {
    Object.assign(choice, next);
    setMetric(choice.metric);
    setDays(choice.days);
  };

  const wide = width >= TWO_COLUMNS;
  const other = !!got && got.days !== days;
  const starting = s.link === "starting";
  const show = got && !(other && failed && metric !== "limits") ? got : null;
  return (
    <View style={{ flex: 1, backgroundColor: color.bg }}>
      <StatusBar style={m.fill === color.attention ? "dark" : "light"} />
      <MoodBlock mood={{ ...m, headline: S.rooms.usage }} label={S.state[now]} height={118} inset={insets.top} onBack={back} backLabel={S.back} />
      <KeyboardAwareScrollView style={{ flex: 1 }} keyboardShouldPersistTaps="handled" bottomOffset={space(30)} contentContainerStyle={{ paddingHorizontal: space(5), paddingTop: space(1), paddingBottom: space(8) + insets.bottom }}>
        <View onLayout={(e) => setWidth(e.nativeEvent.layout.width)} style={{ gap: space(5), width: "100%", maxWidth: MAX, alignSelf: "center" }}>
          <View style={{ flexDirection: wide ? "row" : "column", gap: space(2) }}>
            <View style={{ flex: wide ? 1 : undefined }}>
              <Segments label={T.show} value={metric} onPick={(k) => pick({ metric: k })} options={METRICS.map((key) => ({ key, name: T.metric[key] }))} />
            </View>
            {metric === "limits" ? (
              wide ? <View style={{ flex: 1 }} /> : null
            ) : (
              <View style={{ flex: wide ? 1 : undefined }}>
                <Segments label={T.span} value={days} onPick={(k) => pick({ days: k })} options={SPANS.map((key) => ({ key: key as number, name: T.spans[key] }))} />
              </View>
            )}
          </View>
          {failed && !starting ? (
            <Pressable onPress={load} accessibilityRole="button">
              <Text style={{ color: color.attention, fontFamily: font.regular, ...type.body }}>{show ? T.stale(headTime(show.at)) : T.offline}</Text>
            </Pressable>
          ) : null}
          {show ? (
            <View style={{ opacity: other && metric !== "limits" ? 0.5 : 1 }}>{metric === "limits" ? <Limits u={show} reload={load} /> : <Spending u={show} metric={metric} wide={wide} />}</View>
          ) : !failed || starting ? (
            <View style={{ paddingVertical: space(16) }}>
              <ActivityIndicator color={color.dim} accessibilityLabel={T.loading} />
            </View>
          ) : null}
        </View>
      </KeyboardAwareScrollView>
    </View>
  );
}
