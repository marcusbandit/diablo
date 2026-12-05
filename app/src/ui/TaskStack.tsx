import { memo } from "react";
import { Linking, Pressable, Text, View } from "react-native";

import { fromTask } from "../asks";
import type { Task } from "../engine/wire";
import { S } from "../strings";
import { type Stack, stackCards, taskTime } from "../tasks";
import { color, font, space, type } from "../tokens";
import { engine } from "../useEngine";
import { Chip, openAsk } from "./Ask";

const open = (url: string) => void Linking.openURL(url).catch(() => undefined);

export const Card = memo(function Card({ t, now }: { t: Task; now: number }) {
  const ask = fromTask(t);
  const finished = t.state === "done" || t.state === "failed";
  const right = t.state === "waiting" ? S.tasks.state.waiting : finished || t.state === "queued" ? S.tasks.state[t.state] : taskTime(t, now);
  const line = t.state === "waiting" ? (ask?.question ?? t.step) : finished ? t.result || t.step : t.step;
  const pr = t.links?.pr;
  return (
    <Pressable
      disabled={!ask}
      onPress={() => ask && openAsk(ask)}
      style={({ pressed }) => ({ paddingVertical: space(3), borderTopWidth: 1, borderTopColor: color.line, gap: space(1), opacity: pressed ? 0.7 : 1 })}
    >
      <View style={{ flexDirection: "row", alignItems: "baseline", gap: space(3) }}>
        <Text style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.medium, ...type.body }}>{t.title}</Text>
        <Text style={{ color: t.state === "waiting" ? color.attention : t.state === "failed" ? color.text : color.sub, fontFamily: font.medium, ...type.sub }}>{right}</Text>
      </View>
      {line ? <Text style={{ color: color.sub, fontFamily: font.regular, ...type.sub }}>{line}</Text> : null}
      {(t.machine || pr || finished) && t.state !== "waiting" ? (
        <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: space(3), marginTop: space(1) }}>
          {t.machine ? <Text style={{ color: color.dim, fontFamily: font.regular, ...type.small }}>{S.tasks.on(t.machine)}</Text> : null}
          {pr ? (
            <Text onPress={() => open(pr)} accessibilityRole="link" style={{ color: color.sub, fontFamily: font.medium, ...type.small, textDecorationLine: "underline" }}>
              {S.tasks.pr(t.links.pr_number)}
            </Text>
          ) : null}
          {finished ? <Chip label={S.tasks.putAway} onPress={() => engine.seen(t.id)} /> : null}
        </View>
      ) : null}
    </Pressable>
  );
});

/**
 * Work he runs, folded into one line ("2 working · 1 needs you") that opens into a card per
 * task: his first, then what runs, then what finished lately.
 */
export function TaskStack({ stack, open: expanded, onToggle, now }: { stack: Stack; open: boolean; onToggle: () => void; now: number }) {
  const cards = stackCards(stack);
  if (!cards.length) return null;
  const failed = stack.finished.filter((t) => t.state === "failed").length;
  const parts: { text: string; loud?: boolean }[] = [
    { text: stack.running.length ? S.tasks.working(stack.running.length) : "" },
    { text: stack.waiting.length ? S.tasks.needs(stack.waiting.length) : "", loud: true },
    { text: failed ? S.tasks.failed(failed) : "" },
    { text: stack.finished.length - failed ? S.tasks.done(stack.finished.length - failed) : "" },
  ].filter((p) => p.text);
  return (
    <View>
      <Pressable
        onPress={onToggle}
        accessibilityRole="button"
        accessibilityState={{ expanded }}
        style={({ pressed }) => ({ flexDirection: "row", alignItems: "center", gap: space(2.5), paddingVertical: space(2), opacity: pressed ? 0.7 : 1 })}
      >
        <Text style={{ flex: 1, minWidth: 0, fontFamily: font.medium, ...type.body, color: color.sub }}>
          {parts.map((p, i) => (
            <Text key={i} style={p.loud ? { color: color.attention } : null}>
              {i ? S.live.sep : ""}
              {p.text}
            </Text>
          ))}
        </Text>
        <View style={{ width: 9, height: 9, borderLeftWidth: 2, borderBottomWidth: 2, borderColor: color.sub, transform: [{ rotate: expanded ? "135deg" : "-45deg" }], marginTop: expanded ? 4 : -4, marginRight: 4 }} />
      </Pressable>
      {expanded ? cards.map((t) => <Card key={t.id} t={t} now={now} />) : null}
    </View>
  );
}
