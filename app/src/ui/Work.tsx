import { memo, type ReactNode, useEffect, useState } from "react";
import { Image, Linking, Pressable, Text, View } from "react-native";
import Animated, { Easing, cancelAnimation, useAnimatedStyle, useReducedMotion, useSharedValue, withRepeat, withTiming } from "react-native-reanimated";
import Svg, { Circle, Path } from "react-native-svg";

import { answer, useAnswers } from "../answers";
import { type Ask, fromTask, simple } from "../asks";
import type { Task } from "../engine/wire";
import { face } from "../faces";
import { elapsed } from "../live";
import { S } from "../strings";
import { changed, taskTime } from "../tasks";
import { color, font, radius, space, tone, type } from "../tokens";
import { engine } from "../useEngine";
import { Chip, openAsk } from "./Ask";
import { Chevron } from "./Icon";

const MARK = 20;
const SPIN = 1600;
/** A question longer than this is read at body size, so a card never fills the screen with one sentence. */
const LONG = 90;
const tabular = { fontVariant: ["tabular-nums"] } as const;
const open = (url: string) => void Linking.openURL(url).catch(() => undefined);

const since = (at: number, now: number) => (now - at < 60 ? S.work.now : S.work.ago(elapsed(now - at)));

type Shape = "spin" | "still" | "ring" | "check" | "cross";

/** A card's state as one round mark: an arc that turns while it works, a ring while it waits its turn, a tick or a cross once it ended. */
function Mark({ shape }: { shape: Shape }) {
  const reduce = useReducedMotion();
  const turn = useSharedValue(0);
  const spins = shape === "spin" && !reduce;
  useEffect(() => {
    if (!spins) return;
    turn.value = 0;
    turn.value = withRepeat(withTiming(360, { duration: SPIN, easing: Easing.linear }), -1, false);
    return () => cancelAnimation(turn);
  }, [spins, turn]);
  const style = useAnimatedStyle(() => ({ transform: [{ rotate: `${turn.value}deg` }] }));
  const ink = shape === "check" ? tone.ok : shape === "cross" ? tone.fail : color.text;
  const arc = shape === "spin" || shape === "still";
  return (
    <Animated.View style={[{ width: MARK, height: MARK }, spins ? style : null]} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      <Svg width={MARK} height={MARK} viewBox="0 0 20 20" fill="none" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round">
        {arc || shape === "ring" ? <Circle cx={10} cy={10} r={7.5} stroke={arc ? color.hisLine : color.dim} /> : null}
        {arc ? <Path d="M10 2.5a7.5 7.5 0 0 1 7.5 7.5" stroke={ink} /> : null}
        {shape === "check" ? <Path d="M4 10.5l4 4 8-9" stroke={ink} /> : null}
        {shape === "cross" ? <Path d="M5 5l10 10M15 5L5 15" stroke={ink} /> : null}
      </Svg>
    </Animated.View>
  );
}

/** A group's name with how many it holds, over its cards. */
export function Group({ title, count, children }: { title: string; count: number; children: ReactNode }) {
  return (
    <View>
      <View accessibilityRole="header" style={{ flexDirection: "row", alignItems: "baseline", gap: space(2), paddingBottom: space(2) }}>
        <Text style={{ color: color.text, fontFamily: font.display, ...type.title }}>{title}</Text>
        <Text style={{ color: color.dim, fontFamily: font.display, ...type.title, ...tabular }}>{count}</Text>
      </View>
      {children}
    </View>
  );
}

/** One answer as a full row, so answers of any length line up; his pick is filled in the attention colour. */
function Option({ label, strong, disabled, share, onPress }: { label: string; strong: boolean; disabled: boolean; share: boolean; onPress: () => void }) {
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="button"
      style={({ pressed }) => ({
        ...(share ? { flex: 1, minWidth: 0 } : null),
        minHeight: 44,
        justifyContent: "center",
        borderRadius: radius.field,
        paddingHorizontal: space(4),
        paddingVertical: space(2.5),
        backgroundColor: strong ? color.attention : color.press,
        opacity: disabled ? 0.5 : pressed ? 0.75 : 1,
      })}
    >
      <Text style={{ color: strong ? color.attentionInk : color.text, fontFamily: font.medium, ...type.body }}>{label}</Text>
    </Pressable>
  );
}

function Answers({ ask }: { ask: Ask }) {
  const { failed } = useAnswers();
  const [busy, setBusy] = useState(false);
  const error = failed.get(ask.key);
  const stuck = engine.answerLine(ask.key);
  const tap = (i: number) => {
    if (!simple(ask)) return openAsk(ask, i);
    setBusy(true);
    void answer(ask, [i], "").finally(() => setBusy(false));
  };
  if (stuck?.state === "failed")
    return (
      <View style={{ gap: space(2) }}>
        <Text style={{ color: color.attention, fontFamily: font.regular, ...type.sub }}>{stuck.error || S.ask.failed}</Text>
        <Option label={S.work.again} strong disabled={false} share={false} onPress={() => void engine.retry(stuck.clientId)} />
      </View>
    );
  const share = ask.options.length === 2 && ask.options.every((o) => o.label.length <= 12);
  return (
    <View style={{ gap: space(2) }}>
      <View style={{ flexDirection: share ? "row" : "column", gap: space(2) }}>
        {ask.options.length ? (
          ask.options.map((o, i) => <Option key={i} label={o.label} strong={o.recommended} disabled={busy} share={share} onPress={() => tap(i)} />)
        ) : (
          <Option label={S.work.answer} strong disabled={busy} share={false} onPress={() => openAsk(ask)} />
        )}
      </View>
      {error ? <Text style={{ color: color.attention, fontFamily: font.regular, ...type.sub }}>{error}</Text> : null}
    </View>
  );
}

/**
 * A card that waits on him, the only outlined block on the page: the work it is about, the
 * question large, and its answers. The question opens on its own page, where his own words count.
 */
export const NeedsCard = memo(function NeedsCard({ t, now }: { t: Task; now: number }) {
  const ask = fromTask(t);
  const text = ask ? ask.question : t.title;
  return (
    <View style={{ backgroundColor: color.raised, borderRadius: radius.card, borderWidth: 2, borderColor: color.attention, padding: space(4), gap: space(3) }}>
      <Pressable disabled={!ask} onPress={() => ask && openAsk(ask)} accessibilityRole={ask ? "button" : undefined} style={({ pressed }) => ({ gap: space(1), opacity: pressed ? 0.7 : 1 })}>
        <View style={{ flexDirection: "row", gap: space(3) }}>
          <Text numberOfLines={ask ? 2 : undefined} style={{ flex: 1, minWidth: 0, color: color.sub, fontFamily: font.medium, ...type.sub }}>
            {ask ? t.title : t.step || S.tasks.state.waiting}
          </Text>
          <Text style={{ color: color.sub, fontFamily: font.regular, ...type.sub, ...tabular }}>{since(changed(t), now)}</Text>
        </View>
        <View style={{ flexDirection: "row", gap: space(3) }}>
          <Text style={{ flex: 1, minWidth: 0, color: color.text, ...(text.length > LONG ? { fontFamily: font.medium, ...type.row } : { fontFamily: font.display, ...type.title }) }}>{text}</Text>
          {ask ? (
            <View style={{ height: type.title.lineHeight, justifyContent: "center" }}>
              <Chevron ink={color.sub} />
            </View>
          ) : null}
        </View>
      </Pressable>
      {ask ? <Answers ask={ask} /> : null}
      {t.links?.pr ? <Meta t={t} /> : null}
    </View>
  );
});

/** Where a card runs and its pull request, on one line that shortens rather than wraps. */
function Meta({ t, lead = "" }: { t: Task; lead?: string }) {
  const pr = t.links?.pr;
  const bits: ReactNode[] = [];
  if (lead) bits.push(lead);
  if (pr)
    bits.push(
      <Text key="pr" onPress={() => open(pr)} accessibilityRole="link" accessibilityLabel={S.tasks.prSpoken(t.links.pr_number)} style={{ color: color.sub, fontFamily: font.medium, textDecorationLine: "underline" }}>
        {S.tasks.pr(t.links.pr_number)}
      </Text>,
    );
  if (t.machine) bits.push(S.tasks.on(t.machine));
  if (!bits.length) return null;
  return (
    <Text numberOfLines={1} style={{ color: color.dim, fontFamily: font.regular, ...type.sub, ...tabular }}>
      {bits.flatMap((b, i) => (i ? [S.live.sep, b] : [b]))}
    </Text>
  );
}

/** A row under its mark; a tap opens what is shortened and shuts it again. */
function Row({ mark, first, title, right, line, lines, children }: { mark: Shape; first: boolean; title: string; right?: string; line: string; lines: number; children?: ReactNode }) {
  const [all, setAll] = useState(false);
  return (
    <View style={{ flexDirection: "row", gap: space(3), paddingVertical: space(3.5), borderTopWidth: first ? 0 : 1, borderTopColor: color.line }}>
      <View style={{ paddingTop: 1 }}>
        <Mark shape={mark} />
      </View>
      <View style={{ flex: 1, minWidth: 0, gap: space(1) }}>
        <Pressable onPress={() => setAll((x) => !x)} accessibilityRole="button" accessibilityState={{ expanded: all }} style={{ gap: space(1) }}>
          <View style={{ flexDirection: "row", gap: space(3) }}>
            <Text numberOfLines={all ? undefined : 2} style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.medium, ...type.body }}>
              {title}
            </Text>
            {right ? <Text style={{ color: color.sub, fontFamily: font.medium, ...type.body, ...tabular }}>{right}</Text> : null}
          </View>
          {line ? (
            <Text numberOfLines={all ? undefined : lines} style={{ color: color.sub, fontFamily: font.regular, ...type.sub }}>
              {line}
            </Text>
          ) : null}
        </Pressable>
        {children}
      </View>
    </View>
  );
}

/** A card that runs or waits its turn: what it does right now and for how long. `live` is off while the hub is away, so nothing turns on old news. */
export const RunningRow = memo(function RunningRow({ t, now, first, live }: { t: Task; now: number; first: boolean; live: boolean }) {
  const works = t.state === "working";
  return (
    <Row mark={works ? (live ? "spin" : "still") : "ring"} first={first} title={t.title} right={works ? taskTime(t, now) : S.tasks.state.queued} line={t.step} lines={2}>
      <Meta t={t} />
    </Row>
  );
});

/** A card that ended: how it went, when, and Put away at the same edge on every row. */
export const EndedRow = memo(function EndedRow({ t, now, first }: { t: Task; now: number; first: boolean }) {
  return (
    <Row mark={t.state === "failed" ? "cross" : "check"} first={first} title={t.title} line={t.result || t.step} lines={3}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space(3), marginTop: space(1) }}>
        <View style={{ flex: 1, minWidth: 0 }}>
          <Meta t={t} lead={since(t.finished_at ?? changed(t), now)} />
        </View>
        <Chip label={S.tasks.putAway} onPress={() => engine.seen(t.id)} />
      </View>
    </Row>
  );
});

/** His face and one line in the middle of an empty page; a tap leads on when something else waits. */
export function Nothing({ away, text, onPress }: { away: boolean; text: string; onPress?: () => void }) {
  return (
    <Pressable onPress={onPress} disabled={!onPress} accessibilityRole={onPress ? "button" : undefined} style={{ flex: 1, alignItems: "center", justifyContent: "center", gap: space(4), padding: space(6), paddingBottom: space(20) }}>
      <Image source={face(away ? "sorry" : "asleep")} style={{ width: 88, height: 88, tintColor: color.dim }} accessibilityIgnoresInvertColors />
      <Text style={{ color: color.sub, fontFamily: font.display, ...type.title, textAlign: "center" }}>{text}</Text>
    </Pressable>
  );
}

/** The hub is away: one quiet block over cards that may be old. */
export function Away({ text }: { text: string }) {
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: space(3), backgroundColor: color.raised, borderRadius: radius.field, paddingHorizontal: space(4), paddingVertical: space(3) }}>
      <Image source={face("sorry")} style={{ width: 24, height: 24, tintColor: color.text }} accessibilityIgnoresInvertColors />
      <Text style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.medium, ...type.body }}>{text}</Text>
    </View>
  );
}
