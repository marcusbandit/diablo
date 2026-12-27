import { router } from "expo-router";
import { memo, type ReactNode, useState } from "react";
import { Pressable, Text, View } from "react-native";

import { answer, useAnswers } from "../answers";
import { type Ask, simple } from "../asks";
import type { Approval } from "../engine/wire";
import { S } from "../strings";
import { color, font, radius, space, type } from "../tokens";

/** Opens one ask on its own page, with an option already picked when one was tapped. */
export function openAsk(ask: Ask, pick?: number) {
  router.push({ pathname: "/ask", params: { key: ask.key, ...(pick != null ? { pick: String(pick) } : {}) } });
}

/** Opens the page an ask is about, in Diablo's browser. */
export function openWebPage(ask: Ask) {
  router.push({ pathname: "/webpage", params: { conv: String(ask.q?.conv ?? "main"), key: ask.key } });
}

/** A short answer button. His pick is filled in the attention colour; the rest sit quiet, darker on a bubble so they show. */
export function Chip({ label, strong, onPress, disabled, onBubble, icon }: { label: string; strong?: boolean; onPress: () => void; disabled?: boolean; onBubble?: boolean; icon?: ReactNode }) {
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="button"
      hitSlop={{ top: space(1.5), bottom: space(1.5) }}
      style={({ pressed }) => ({
        backgroundColor: strong ? color.attention : color.press,
        borderRadius: radius.control,
        paddingHorizontal: space(4),
        paddingVertical: space(2.25),
        opacity: disabled ? 0.5 : pressed ? 0.75 : 1,
        ...(icon ? { flexDirection: "row" as const, alignItems: "center" as const, gap: space(2) } : null),
      })}
    >
      {icon}
      <Text style={{ color: strong ? color.attentionInk : color.text, fontFamily: font.medium, ...type.sub }}>{label}</Text>
    </Pressable>
  );
}

/**
 * What a yes on an approval does, as the hub sends it: each field as a label and its value
 * between hairlines, then the first lines of what will be sent. `brief` keeps it to the fields,
 * one line each, for a row in the den. Ported from nod's ApprovalFields (app/NOTICE).
 */
export function ApprovalFields({ approval, brief = false }: { approval: Approval; brief?: boolean }) {
  const fields = approval.fields ?? [];
  if (!fields.length && (brief || !approval.body)) return null;
  return (
    <View>
      {fields.map((f, i) => (
        <View
          key={`${f.label}:${i}`}
          style={{
            flexDirection: "row",
            gap: space(3),
            paddingVertical: brief ? space(0.5) : space(2),
            borderTopWidth: brief || i === 0 ? 0 : 1,
            borderTopColor: color.line,
          }}
        >
          <Text numberOfLines={brief ? 1 : undefined} style={{ width: 84, color: color.dim, fontFamily: font.medium, ...type.sub }}>
            {f.label}
          </Text>
          <Text numberOfLines={brief ? 1 : undefined} style={{ flex: 1, minWidth: 0, color: brief ? color.sub : color.text, fontFamily: font.regular, ...(brief ? type.sub : type.body) }}>
            {f.value}
          </Text>
        </View>
      ))}
      {!brief && approval.body ? (
        <View style={{ borderTopWidth: fields.length ? 1 : 0, borderTopColor: color.line, paddingTop: fields.length ? space(3) : 0 }}>
          <Text style={{ color: color.sub, fontFamily: font.regular, fontSize: 15, lineHeight: 22 }}>{approval.body}</Text>
        </View>
      ) : null}
    </View>
  );
}

/**
 * One thing that waits on him, as a row: what kind of ask it is, the question, what an approval
 * does, and its options as buttons, with Always where the hub offers it. A simple one is answered
 * with a tap right here; anything else opens on its own page with the tapped option picked.
 */
export const AskRow = memo(function AskRow({ ask, showKind = true }: { ask: Ask; showKind?: boolean }) {
  const { failed } = useAnswers();
  const [busy, setBusy] = useState(false);
  const error = failed.get(ask.key);
  const quick = simple(ask);

  const tap = (i: number) => {
    if (!quick) return openAsk(ask, i);
    setBusy(true);
    void answer(ask, [i], "").finally(() => setBusy(false));
  };

  const always = () => {
    if (!quick) return openAsk(ask, ask.always ?? undefined);
    setBusy(true);
    void answer(ask, [], "", true).finally(() => setBusy(false));
  };

  return (
    <View style={{ gap: space(1.5) }}>
      {showKind ? (
        <Text numberOfLines={1} style={{ color: color.dim, fontFamily: font.medium, ...type.small }}>
          {ask.kind}
        </Text>
      ) : null}
      <Pressable onPress={() => openAsk(ask)} accessibilityRole="button" style={({ pressed }) => ({ opacity: pressed ? 0.7 : 1 })}>
        <Text style={{ color: color.text, fontFamily: font.medium, fontSize: 16, lineHeight: 21 }}>{ask.question}</Text>
      </Pressable>
      {ask.approval ? (
        <Pressable onPress={() => openAsk(ask)} accessibilityRole="button" style={({ pressed }) => ({ opacity: pressed ? 0.7 : 1 })}>
          <ApprovalFields approval={ask.approval} brief />
        </Pressable>
      ) : null}
      {ask.options.length ? (
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(2), marginTop: space(1) }}>
          {ask.q?.page === "browser" ? <Chip label={S.webPage.open} strong disabled={busy} onPress={() => openWebPage(ask)} /> : null}
          {ask.options.map((o, i) => (
            <Chip key={i} label={o.label} strong={o.recommended} disabled={busy} onPress={() => tap(i)} />
          ))}
          {ask.always != null ? <Chip label={ask.approval?.always_label || S.ask.always} disabled={busy} onPress={always} /> : null}
        </View>
      ) : null}
      {error ? <Text style={{ color: color.attention, fontFamily: font.regular, ...type.sub }}>{error}</Text> : null}
    </View>
  );
});
