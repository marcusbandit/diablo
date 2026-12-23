import { router, useFocusEffect } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { Fragment, useCallback, useEffect, useMemo, useState } from "react";
import { BackHandler, Pressable, ScrollView, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useAsks } from "../src/answers";
import { fromQuestion, settledLine } from "../src/asks";
import type { Question, Task } from "../src/engine/wire";
import { MoodBlock } from "../src/MoodBlock";
import { S } from "../src/strings";
import { stack } from "../src/tasks";
import { color, font, space, type } from "../src/tokens";
import { AskRow } from "../src/ui/Ask";
import { engine, useEngine } from "../src/useEngine";
import { useDoing, useMood } from "../src/useMood";
import { useRoom } from "../src/useRoom";

type Tab = "open" | "done";

const back = () => (router.canGoBack() ? router.back() : router.replace("/"));

function Hairline() {
  return <View style={{ height: 1, backgroundColor: color.line }} />;
}

function TabButton({ label, on, onPress }: { label: string; on: boolean; onPress: () => void }) {
  return (
    <Pressable onPress={onPress} accessibilityRole="tab" accessibilityState={{ selected: on }} hitSlop={space(2)}>
      <Text style={{ color: on ? color.text : color.dim, fontFamily: font.heavy, ...type.body, paddingBottom: space(1), borderBottomWidth: 2, borderBottomColor: on ? color.text : "transparent" }}>
        {label}
      </Text>
    </Pressable>
  );
}

/** One thing that no longer waits: what was asked, and how it ended. */
function Settled({ kind, question, end }: { kind: string; question: string; end: string }) {
  return (
    <View style={{ gap: space(1) }}>
      <Text numberOfLines={1} style={{ color: color.dim, fontFamily: font.medium, ...type.small }}>
        {kind}
      </Text>
      <Text style={{ color: color.sub, fontFamily: font.medium, fontSize: 16, lineHeight: 21 }}>{question}</Text>
      <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub }}>{end}</Text>
    </View>
  );
}

/**
 * Every open ask, answered in place, and a Done tab for what was asked before. Back from Done
 * returns to Open, then to where Needs you was opened from.
 */
export default function NeedsYou() {
  const insets = useSafeAreaInsets();
  const [tab, setTab] = useState<Tab>("open");
  const [settled, setSettled] = useRoom<Question[]>("settled", (raw: Question[]) => raw);
  const s = useEngine(({ link, questions, tasks }) => ({ link, questions, tasks }));
  const asks = useAsks();
  const state = useDoing();
  const m = useMood();
  const finished = useMemo<Task[]>(() => stack(s.tasks, Date.now() / 1000).finished, [s.tasks]);

  useEffect(() => {
    if (tab !== "done") return;
    void engine.settled().then((got) => got && setSettled(got));
  }, [tab, s.link, s.questions]);

  useFocusEffect(
    useCallback(() => {
      const sub = BackHandler.addEventListener("hardwareBackPress", () => {
        if (tab === "open") return false;
        setTab("open");
        return true;
      });
      return () => sub.remove();
    }, [tab]),
  );

  const done: { key: string; kind: string; question: string; end: string; at: number }[] = [
    ...(settled ?? []).map((q) => ({ key: `q:${q.id}`, kind: fromQuestion(q).kind, question: q.question, end: settledLine(q), at: q.answer?.at ?? q.created ?? 0 })),
    ...finished.map((t) => ({ key: `t:${t.id}`, kind: t.title, question: t.result || t.step || S.tasks.state[t.state], end: S.tasks.state[t.state], at: t.finished_at ?? 0 })),
  ].sort((a, b) => b.at - a.at);

  return (
    <View style={{ flex: 1, backgroundColor: color.bg }}>
      <StatusBar style={m.fill === color.attention ? "dark" : "light"} />
      <MoodBlock mood={{ ...m, headline: S.needs.title }} label={S.needs.label} height={118} inset={insets.top} onBack={back} backLabel={S.backToDen} />
      <View style={{ flexDirection: "row", gap: space(5), paddingHorizontal: space(3.5), paddingTop: space(4) }} accessibilityRole="tablist">
        <TabButton label={S.needs.open(asks.length)} on={tab === "open"} onPress={() => setTab("open")} />
        <TabButton label={S.needs.done} on={tab === "done"} onPress={() => setTab("done")} />
      </View>
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: space(3.5), paddingTop: space(4), paddingBottom: space(4) + insets.bottom, gap: space(4) }}>
        {tab === "open" ? (
          asks.length ? (
            asks.map((a, i) => (
              <Fragment key={a.key}>
                {i ? <Hairline /> : null}
                <AskRow ask={a} />
              </Fragment>
            ))
          ) : (
            <Text style={{ color: color.sub, fontFamily: font.regular, ...type.body }}>{S.needs.nothing}</Text>
          )
        ) : done.length ? (
          done.map((d, i) => (
            <Fragment key={d.key}>
              {i ? <Hairline /> : null}
              <Settled kind={d.kind} question={d.question} end={d.end} />
            </Fragment>
          ))
        ) : settled ? (
          <Text style={{ color: color.sub, fontFamily: font.regular, ...type.body }}>{S.needs.nothingDone}</Text>
        ) : null}
        {tab === "done" ? (
          <Pressable onPress={() => router.push("/approvals")} accessibilityRole="button" hitSlop={space(2)} style={({ pressed }) => ({ marginTop: space(2), opacity: pressed ? 0.7 : 1 })}>
            <Text style={{ color: color.text, fontFamily: font.heavy, ...type.body }}>{S.rules.open}</Text>
          </Pressable>
        ) : null}
      </ScrollView>
    </View>
  );
}
