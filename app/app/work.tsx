import { router } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useMemo, useState } from "react";
import { ScrollView, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useAsks, useTasks } from "../src/answers";
import { doing } from "../src/engine/derive";
import { cause } from "../src/engine/hubload";
import { mood } from "../src/mood";
import { MoodBlock } from "../src/MoodBlock";
import { S } from "../src/strings";
import { board, boardLine, young } from "../src/tasks";
import { color, space } from "../src/tokens";
import { Away, EndedRow, Group, NeedsCard, Nothing, RunningRow } from "../src/ui/Work";
import { LiveStrip } from "../src/ui/Talking";
import { useSplit } from "../src/layout";
import { useEngine } from "../src/useEngine";
import { useNow } from "../src/useNow";

/** From this width of the page in dp, what ended stands beside what is open instead of under it. */
const TWO_COLUMNS = 800;
const COLUMN = 720;

const openLive = (href: string) => router.push(href as never);
const back = () => (router.canGoBack() ? router.back() : router.replace("/"));

/** Every task card in four groups: what waits on you, what runs, what failed and what is done. */
export default function Work() {
  const insets = useSafeAreaInsets();
  const split = useSplit();
  const [width, setWidth] = useState(0);
  const s = useEngine((x) => x);
  const asks = useAsks();
  const cards = useTasks();
  const away = s.link !== "online" && s.link !== "starting";
  const why = cause(s.hubWatch, Date.now());
  const m = mood(doing(s, false), asks.length, s.link, why);
  const tick = useNow(true, young(cards, Date.now() / 1000) ? 1000 : 30_000);
  // Away, a running card's time stands at the last word from the hub.
  const heard = away && s.hubWatch.okAt != null ? Math.min(tick, s.hubWatch.okAt / 1000) : tick;
  const b = useMemo(() => board(cards, tick), [cards, tick]);
  const openWork = b.needs.length + b.running.length > 0;
  const ended = b.failed.length + b.done.length > 0;
  const beside = width >= TWO_COLUMNS && openWork && ended;
  const lost = away ? mood("resting", 0, s.link, why).headline : "";
  const gap = space(6);

  return (
    <View onLayout={(e) => setWidth(e.nativeEvent.layout.width)} style={{ flex: 1, backgroundColor: color.bg }}>
      <StatusBar style="light" />
      <MoodBlock mood={{ ...m, headline: S.work.title }} label={boardLine(b) ?? (away || asks.length ? " " : S.work.label)} height={118} inset={insets.top} onBack={back} backLabel={S.backToDen} />
      {split ? null : <LiveStrip go={openLive} />}
      {openWork || ended ? (
        <ScrollView style={{ flex: 1 }} contentContainerStyle={{ paddingHorizontal: space(5), paddingTop: space(2), paddingBottom: space(8) + insets.bottom, gap: space(5) }}>
          {away ? <Away text={lost} /> : null}
          <View style={{ flexDirection: beside ? "row" : "column", gap: beside ? space(10) : gap }}>
            {openWork ? (
              <View style={{ ...(beside ? { flex: 1 } : null), minWidth: 0, maxWidth: COLUMN, gap }}>
                {b.needs.length ? (
                  <Group title={S.work.needs} count={b.needs.length}>
                    <View style={{ gap: space(3), paddingTop: space(1) }}>
                      {b.needs.map((t) => (
                        <NeedsCard key={t.id} t={t} now={tick} />
                      ))}
                    </View>
                  </Group>
                ) : null}
                {b.running.length ? (
                  <Group title={S.work.running} count={b.running.length}>
                    {b.running.map((t, i) => (
                      <RunningRow key={t.id} t={t} now={heard} first={!i} live={!away} />
                    ))}
                  </Group>
                ) : null}
              </View>
            ) : null}
            {ended ? (
              <View style={{ ...(beside ? { flex: 1 } : null), minWidth: 0, maxWidth: COLUMN, gap }}>
                {b.failed.length ? (
                  <Group title={S.work.failed} count={b.failed.length}>
                    {b.failed.map((t, i) => (
                      <EndedRow key={t.id} t={t} now={tick} first={!i} />
                    ))}
                  </Group>
                ) : null}
                {b.done.length ? (
                  <Group title={S.work.done} count={b.done.length}>
                    {b.done.map((t, i) => (
                      <EndedRow key={t.id} t={t} now={tick} first={!i} />
                    ))}
                  </Group>
                ) : null}
              </View>
            ) : null}
          </View>
        </ScrollView>
      ) : (
        <Nothing away={away} text={away ? lost : asks.length ? m.headline : S.work.empty} onPress={asks.length && !away ? () => router.push("/needs") : undefined} />
      )}
    </View>
  );
}
