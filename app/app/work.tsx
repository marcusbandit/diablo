import { router } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useMemo } from "react";
import { ScrollView, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useAsks } from "../src/answers";
import { doing } from "../src/engine/derive";
import { mood } from "../src/mood";
import { MoodBlock } from "../src/MoodBlock";
import { S } from "../src/strings";
import { stack, stackCards } from "../src/tasks";
import { color, font, space, type } from "../src/tokens";
import { Card } from "../src/ui/TaskStack";
import { useEngine } from "../src/useEngine";
import { useNow } from "../src/useNow";
import { cause } from "../src/engine/hubload";

const back = () => (router.canGoBack() ? router.back() : router.replace("/"));

/** Every task card: what waits on you, what runs, and what finished lately with Put away. */
export default function Work() {
  const insets = useSafeAreaInsets();
  const s = useEngine((x) => x);
  const asks = useAsks();
  const m = mood(doing(s, false), asks.length, s.link, cause(s.hubWatch, Date.now()));
  const running = s.tasks.some((t) => t.state === "working");
  const now = useNow(running);
  const cards = useMemo(() => stackCards(stack(s.tasks, now)), [s.tasks, now]);
  return (
    <View style={{ flex: 1, backgroundColor: color.bg }}>
      <StatusBar style={m.fill === color.attention ? "dark" : "light"} />
      <MoodBlock mood={{ ...m, headline: S.work.title }} label={S.work.label} height={118} inset={insets.top} onBack={back} backLabel={S.backToDen} />
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ paddingHorizontal: space(3.5), paddingTop: space(2), paddingBottom: space(4) + insets.bottom }}>
        {cards.length ? (
          <View style={{ borderBottomWidth: 1, borderBottomColor: color.line }}>
            {cards.map((t) => (
              <Card key={t.id} t={t} now={now} />
            ))}
          </View>
        ) : (
          <Text style={{ color: color.sub, fontFamily: font.regular, ...type.body, paddingTop: space(3) }}>{S.work.empty}</Text>
        )}
      </ScrollView>
    </View>
  );
}
