import { router, useFocusEffect } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useCallback, useEffect, useMemo, useState } from "react";
import { BackHandler, Pressable, SectionList, Text, TextInput, View } from "react-native";
import { useReanimatedKeyboardAnimation } from "react-native-keyboard-controller";
import Animated, { useAnimatedStyle } from "react-native-reanimated";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useAsks } from "../../src/answers";
import { doing } from "../../src/engine/derive";
import type { MemoryFact, MemoryGroup, MemoryPage, Stage } from "../../src/engine/wire";
import { liveLine } from "../../src/live";
import { ago, OPEN_AT_FIRST, sections, when } from "../../src/memory";
import { mood } from "../../src/mood";
import { MoodBlock } from "../../src/MoodBlock";
import { shareText } from "../../src/platform";
import { S } from "../../src/strings";
import { color, font, radius, space, type } from "../../src/tokens";
import { engine, useEngine } from "../../src/useEngine";
import { useNow } from "../../src/useNow";
import { cause } from "../../src/engine/hubload";

const back = () => (router.canGoBack() ? router.back() : router.replace("/"));
const SEARCH_WAIT_MS = 250;

function Row({ f, now }: { f: MemoryFact; now: number }) {
  return (
    <Pressable
      onPress={() => router.push(`/memory/${f.id}`)}
      accessibilityRole="button"
      style={({ pressed }) => ({ flexDirection: "row", alignItems: "baseline", gap: space(3), paddingVertical: space(2.5), opacity: pressed ? 0.6 : 1 })}
    >
      <Text numberOfLines={3} style={{ flex: 1, minWidth: 0, color: f.stage === "let_go" ? color.sub : color.text, fontFamily: font.regular, ...type.body }}>
        {f.text}
      </Text>
      <Text style={{ color: color.dim, fontFamily: font.medium, ...type.small }}>{ago(when(f), now)}</Text>
    </Pressable>
  );
}

function Header({ g, open, onPress, first }: { g: MemoryGroup; open: boolean; onPress: () => void; first: boolean }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityState={{ expanded: open }}
      style={({ pressed }) => ({ paddingTop: first ? space(1) : space(5), paddingBottom: space(1), backgroundColor: color.bg, opacity: pressed ? 0.7 : 1 })}
    >
      <View style={{ flexDirection: "row", alignItems: "center", gap: space(2) }}>
        <View style={{ width: 7, height: 7, borderRightWidth: 2, borderBottomWidth: 2, borderColor: color.dim, transform: [{ rotate: open ? "45deg" : "-45deg" }], marginTop: open ? -3 : 0 }} />
        <Text style={{ flex: 1, color: color.text, fontFamily: font.heavy, ...type.body }}>{g.label}</Text>
        <Text style={{ color: color.dim, fontFamily: font.medium, ...type.sub }}>{g.count}</Text>
      </View>
    </Pressable>
  );
}

/**
 * What he knows: a search on the hub, then his facts by how sure he is of them, from heard once
 * to confirmed, and what he let go folded at the end. Tapping one opens it. Back clears a search
 * first, then returns to where the page was opened from.
 */
export default function Memory() {
  const insets = useSafeAreaInsets();
  const s = useEngine((x) => x);
  const asks = useAsks();
  const working = s.busy.length > 0 || Object.keys(s.turns).length > 0;
  const now = useNow(working);
  const state = doing(s, false);
  const m = mood(state, asks.length, s.link, cause(s.hubWatch, Date.now()));
  const [q, setQ] = useState("");
  const [page, setPage] = useState<MemoryPage | null>(engine.memoryShown);
  const [missing, setMissing] = useState(false);
  const [open, setOpen] = useState(OPEN_AT_FIRST);
  const [sharing, setSharing] = useState(false);
  const term = q.trim();

  useEffect(() => {
    let live = true;
    const timer = setTimeout(() => {
      void engine.memory(term).then((p) => {
        if (!live) return;
        if (p) setPage(p);
        setMissing(!p);
      });
    }, term ? SEARCH_WAIT_MS : 0);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [term, s.memoryTick, s.link]);

  useFocusEffect(
    useCallback(() => {
      const sub = BackHandler.addEventListener("hardwareBackPress", () => {
        if (!q) return false;
        setQ("");
        return true;
      });
      return () => sub.remove();
    }, [q]),
  );

  const keyboard = useReanimatedKeyboardAnimation();
  const lift = useAnimatedStyle(() => ({ paddingBottom: -keyboard.height.value }));

  const list = useMemo(() => sections(page?.groups ?? [], open, !!term), [page, open, term]);
  const toggle = (stage: Stage) => setOpen((o) => ({ ...o, [stage]: !o[stage] }));

  const share = async () => {
    setSharing(true);
    try {
      const out = await engine.exportMemory();
      if (out) await shareText(out.filename, out.markdown);
    } catch {
      // the share sheet was closed
    } finally {
      setSharing(false);
    }
  };

  const nothing = !page ? (missing ? S.memory.offline : null) : !list.length ? (term ? S.memory.noMatch : S.memory.empty) : null;

  return (
    <Animated.View style={[{ flex: 1, backgroundColor: color.bg }, lift]}>
      <StatusBar style={m.fill === color.attention ? "dark" : "light"} />
      <MoodBlock
        mood={{ ...m, headline: S.memory.title }}
        label={liveLine(s.busy, s.turns, now) ?? S.state[state]}
        height={118}
        inset={insets.top}
        onBack={back}
        backLabel={S.backToDen}
        onFace={null}
      />
      <View style={{ flexDirection: "row", alignItems: "center", gap: space(4), paddingHorizontal: space(3.5), paddingTop: space(4), paddingBottom: space(2) }}>
        <TextInput
          value={q}
          onChangeText={setQ}
          placeholder={S.memory.search(page?.total ?? 0)}
          placeholderTextColor={color.dim}
          accessibilityLabel={S.memory.search(page?.total ?? 0)}
          returnKeyType="search"
          autoCorrect={false}
          style={{ flex: 1, minWidth: 0, backgroundColor: color.raised, borderRadius: radius.field, paddingHorizontal: space(3), paddingVertical: space(2.5), color: color.text, fontFamily: font.regular, ...type.body }}
        />
        <Pressable onPress={() => void share()} disabled={sharing || !page?.total} accessibilityRole="button" hitSlop={space(2)} style={({ pressed }) => ({ opacity: sharing || !page?.total ? 0.4 : pressed ? 0.6 : 1 })}>
          <Text style={{ color: color.text, fontFamily: font.heavy, ...type.body }}>{S.memory.share}</Text>
        </Pressable>
      </View>
      {nothing ? (
        <Text style={{ color: color.sub, fontFamily: font.regular, ...type.body, paddingHorizontal: space(3.5), paddingTop: space(4) }}>{nothing}</Text>
      ) : (
        <SectionList
          sections={list}
          keyExtractor={(f) => String(f.id)}
          keyboardShouldPersistTaps="handled"
          keyboardDismissMode="on-drag"
          stickySectionHeadersEnabled={false}
          contentContainerStyle={{ paddingHorizontal: space(3.5), paddingTop: space(2), paddingBottom: space(6) + insets.bottom }}
          renderSectionHeader={({ section }) => (
            <Header g={section.group} open={open[section.group.stage] || !!term} first={section.group === list[0]?.group} onPress={() => toggle(section.group.stage)} />
          )}
          renderItem={({ item }) => <Row f={item} now={now} />}
          ItemSeparatorComponent={() => <View style={{ height: 1, backgroundColor: color.line }} />}
        />
      )}
    </Animated.View>
  );
}
