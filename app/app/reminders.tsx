import { router } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useCallback, useEffect, useState } from "react";
import { Pressable, ScrollView, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { doing, needsYou } from "../src/engine/derive";
import type { Reminder } from "../src/engine/wire";
import { countdown, ticksBySecond, upcoming } from "../src/glance";
import { mood } from "../src/mood";
import { MoodBlock } from "../src/MoodBlock";
import { S } from "../src/strings";
import { color, font, space, type } from "../src/tokens";
import { Chip } from "../src/ui/Ask";
import { engine, useEngine } from "../src/useEngine";
import { useNow } from "../src/useNow";
import { cause } from "../src/engine/hubload";

const SECTION = "home";
const back = () => (router.canGoBack() ? router.back() : router.replace("/"));
const tabular = { fontVariant: ["tabular-nums"] } as const;

/** What he will remind you of, soonest first, each counting down, with Cancel. */
export default function Reminders() {
  const insets = useSafeAreaInsets();
  const s = useEngine((x) => x);
  const m = mood(doing(s, false), needsYou(s), s.link, cause(s.hubWatch, Date.now()));
  const tick = s.panelTick.reminders ?? 0;
  const [rows, setRows] = useState<Reminder[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [error, setError] = useState("");
  const [gone, setGone] = useState<Set<string>>(new Set());

  const load = useCallback(() => {
    void engine.reminders().then((got) => {
      if (got) setRows(got);
      setFailed(!got);
    });
  }, []);
  useEffect(load, [load, tick, s.link]);

  const first = rows ? upcoming(rows, Date.now() / 1000)[0] : undefined;
  const now = useNow(!!first, first && ticksBySecond(first.due, Date.now() / 1000) ? 1000 : 30_000);
  const list = rows ? upcoming(rows, now).filter((r) => !gone.has(r.id)) : [];

  const cancel = async (id: string) => {
    setError("");
    setGone((g) => new Set(g).add(id));
    const out = await engine.act({ module: "reminders", action: "cancel", args: { id: Number.isNaN(Number(id)) ? id : Number(id) } }, SECTION);
    if ("error" in out) {
      setError(out.error);
      setGone((g) => {
        const next = new Set(g);
        next.delete(id);
        return next;
      });
    }
    load();
  };

  return (
    <View style={{ flex: 1, backgroundColor: color.bg }}>
      <StatusBar style={m.fill === color.attention ? "dark" : "light"} />
      <MoodBlock mood={{ ...m, headline: S.reminders.title }} label={S.backToDen} height={118} inset={insets.top} onBack={back} backLabel={S.backToDen} />
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: space(3.5), paddingBottom: space(6) + insets.bottom, gap: space(5) }}>
        {rows ? (
          <View>
            <Text style={{ color: color.text, fontFamily: font.display, ...type.big, letterSpacing: -1 }}>{list.length}</Text>
            <Text style={{ color: color.sub, fontFamily: font.medium, ...type.body }}>{S.reminders.count(list.length)}</Text>
          </View>
        ) : null}
        {failed ? (
          <Pressable onPress={load} accessibilityRole="button">
            <Text style={{ color: color.attention, fontFamily: font.regular, ...type.body }}>{S.reminders.offline}</Text>
          </Pressable>
        ) : null}
        {error ? <Text style={{ color: color.attention, fontFamily: font.regular, ...type.body }}>{error}</Text> : null}
        {rows && !list.length ? <Text style={{ color: color.sub, fontFamily: font.regular, ...type.body }}>{S.reminders.empty}</Text> : null}
        {list.length ? (
          <View style={{ borderBottomWidth: 1, borderBottomColor: color.line }}>
            {list.map((r) => (
              <View key={r.id} style={{ flexDirection: "row", alignItems: "center", gap: space(3), paddingVertical: space(3), borderTopWidth: 1, borderTopColor: color.line }}>
                <View style={{ flex: 1, minWidth: 0, gap: space(1) }}>
                  <Text style={{ color: color.text, fontFamily: font.medium, ...type.body }}>{r.text}</Text>
                  <Text style={{ color: color.sub, fontFamily: font.medium, ...type.sub, ...tabular }}>
                    {[S.glance.in(countdown(r.due, now)), r.repeats].filter(Boolean).join(S.live.sep)}
                  </Text>
                </View>
                <Chip label={S.reminders.cancel} onPress={() => void cancel(r.id)} />
              </View>
            ))}
          </View>
        ) : null}
      </ScrollView>
    </View>
  );
}
