import { router, useFocusEffect, useLocalSearchParams } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { Fragment, useCallback, useEffect, useState } from "react";
import { BackHandler, Pressable, ScrollView, Text, TextInput, View } from "react-native";
import { useReanimatedKeyboardAnimation } from "react-native-keyboard-controller";
import Animated, { useAnimatedStyle } from "react-native-reanimated";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useAsks } from "../../src/answers";
import { doing } from "../../src/engine/derive";
import { MAIN } from "../../src/engine/engine";
import type { FactDetail, FactSource, MemoryFact, Reason } from "../../src/engine/wire";
import { focusLine } from "../../src/focus";
import { useSplit } from "../../src/layout";
import { bandLine, day, opensInTalk } from "../../src/memory";
import { mood } from "../../src/mood";
import { MoodBlock } from "../../src/MoodBlock";
import { S } from "../../src/strings";
import { color, font, radius, space, type } from "../../src/tokens";
import { Chip } from "../../src/ui/Ask";
import { engine, useEngine } from "../../src/useEngine";
import { cause } from "../../src/engine/hubload";

const back = () => (router.canGoBack() ? router.back() : router.replace("/memory"));

type Mode = "view" | "edit" | "forget";

function Hairline() {
  return <View style={{ height: 1, backgroundColor: color.line }} />;
}

const small = { color: color.dim, fontFamily: font.medium, ...type.small } as const;

/** One line the memory was heard in: who said it, where and when, and the words. */
function Source({ src, now, onOpen }: { src: FactSource; now: number; onOpen: (() => void) | null }) {
  const where = [src.who, src.channel_label, day(src.ts, now)].filter(Boolean).join(" · ");
  return (
    <Pressable
      onPress={onOpen ?? undefined}
      disabled={!onOpen}
      accessibilityRole={onOpen ? "link" : undefined}
      accessibilityLabel={onOpen ? `${S.memory.showInTalk}. ${src.text}` : undefined}
      style={({ pressed }) => ({ gap: space(1), opacity: pressed ? 0.6 : 1 })}
    >
      <Text style={small}>{where}</Text>
      <Text numberOfLines={5} style={{ color: color.sub, fontFamily: font.regular, ...type.body }}>
        {src.text}
      </Text>
    </Pressable>
  );
}

/** Another memory this one points to: the one that replaced it, or one it replaced. */
function Linked({ label, text, id }: { label: string; text: string; id: number }) {
  return (
    <Pressable onPress={() => router.push(`/memory/${id}`)} accessibilityRole="link" style={({ pressed }) => ({ gap: space(1), opacity: pressed ? 0.6 : 1 })}>
      <Text style={small}>{label}</Text>
      <Text style={{ color: color.text, fontFamily: font.medium, ...type.body }}>{text}</Text>
    </Pressable>
  );
}

/**
 * One memory, opened: his words for it, how he came to hold it, and the lines it came from, each
 * one tap from that line in Talk. Change rewrites it in place, Forget asks why and lets it go,
 * and one let go can be brought back. Back closes an open edit or question first.
 */
export default function OneMemory() {
  const insets = useSafeAreaInsets();
  const split = useSplit();
  const params = useLocalSearchParams<{ id?: string }>();
  const id = Number(params.id);
  const s = useEngine((x) => x);
  const asks = useAsks();
  const state = doing(s, false);
  const m = mood(state, asks.length, s.link, cause(s.hubWatch, Date.now()));
  const listed = engine.memoryShown?.groups.flatMap((g) => g.facts).find((f) => f.id === id) ?? null;
  const [fact, setFact] = useState<FactDetail | MemoryFact | null>(listed);
  const [sources, setSources] = useState<FactSource[]>([]);
  const [links, setLinks] = useState<Pick<FactDetail, "replacement" | "replaces">>({ replacement: null, replaces: [] });
  const [reasons, setReasons] = useState<Reason[]>(engine.memoryShown?.reasons ?? []);
  const [gone, setGone] = useState(false);
  const [mode, setMode] = useState<Mode>("view");
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const now = Date.now() / 1000;

  useEffect(() => {
    let live = true;
    void engine.fact(id).then((out) => {
      if (!live || !out) return;
      if (out === "gone") return setGone(true);
      setGone(false);
      setFact(out.fact);
      setSources(out.fact.sources);
      setLinks({ replacement: out.fact.replacement, replaces: out.fact.replaces });
      if (out.reasons.length) setReasons(out.reasons);
    });
    return () => {
      live = false;
    };
  }, [id, s.memoryTick, s.link]);

  useFocusEffect(
    useCallback(() => {
      const sub = BackHandler.addEventListener("hardwareBackPress", () => {
        if (mode === "view") return false;
        setMode("view");
        return true;
      });
      return () => sub.remove();
    }, [mode]),
  );

  const keyboard = useReanimatedKeyboardAnimation();
  const lift = useAnimatedStyle(() => ({ paddingBottom: -keyboard.height.value }));

  const change = async (what: Parameters<typeof engine.changeFact>[1]) => {
    setBusy(true);
    setError(null);
    const out = await engine.changeFact(id, what);
    setBusy(false);
    if ("error" in out) return setError(out.error);
    setFact(out);
    setMode("view");
  };

  const openSource = (src: FactSource) => {
    focusLine(src.section ?? MAIN, src.id);
    // On a phone the line opens in Talk on top, so back returns here.
    if (!split) router.push("/talk");
  };

  const letGo = fact?.stage === "let_go";
  const label = fact ? bandLine(fact) : S.memory.title;

  return (
    <Animated.View style={[{ flex: 1, backgroundColor: color.bg }, lift]}>
      <StatusBar style={m.fill === color.attention ? "dark" : "light"} />
      <MoodBlock band mood={m} label={label} inset={insets.top} onBack={back} backLabel={S.memory.backToMemory} onFace={null} />
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: space(3.5), paddingTop: space(5), paddingBottom: space(6) + insets.bottom, gap: space(4) }} keyboardShouldPersistTaps="handled">
        {gone ? (
          <Text style={{ color: color.sub, fontFamily: font.regular, ...type.body }}>{S.memory.gone}</Text>
        ) : !fact ? null : (
          <>
            {mode === "edit" ? (
              <TextInput
                value={draft}
                onChangeText={setDraft}
                multiline
                autoFocus
                accessibilityLabel={S.memory.change}
                style={{ backgroundColor: color.raised, borderRadius: radius.field, paddingHorizontal: space(3), paddingVertical: space(2.5), color: color.text, fontFamily: font.medium, ...type.title, minHeight: 96, textAlignVertical: "top" }}
              />
            ) : (
              <Text selectable style={{ color: letGo ? color.sub : color.text, fontFamily: font.display, ...type.title, letterSpacing: -0.3 }}>
                {fact.text}
              </Text>
            )}

            {mode === "view" ? (
              <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(2) }}>
                {letGo ? (
                  <Chip label={S.memory.restore} disabled={busy} onPress={() => void change({ restore: true })} />
                ) : (
                  <>
                    {fact.stage !== "confirmed" ? <Chip label={S.memory.right} disabled={busy} onPress={() => void change({ confirm: true })} /> : null}
                    <Chip
                      label={S.memory.change}
                      disabled={busy}
                      onPress={() => {
                        setDraft(fact.text);
                        setMode("edit");
                      }}
                    />
                    <Chip label={S.memory.forget} disabled={busy} onPress={() => setMode("forget")} />
                  </>
                )}
              </View>
            ) : mode === "edit" ? (
              <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(2) }}>
                <Chip label={S.memory.save} disabled={busy || !draft.trim() || draft.trim() === fact.text} onPress={() => void change({ edit: draft.trim() })} />
                <Chip label={S.memory.cancel} disabled={busy} onPress={() => setMode("view")} />
              </View>
            ) : (
              <View style={{ gap: space(2.5) }}>
                <Text style={{ color: color.text, fontFamily: font.medium, ...type.body }}>{S.memory.why}</Text>
                <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(2) }}>
                  {reasons.map((r) => (
                    <Chip key={r.id} label={r.label} disabled={busy} onPress={() => void change({ forget: r.id })} />
                  ))}
                  <Chip label={S.memory.keep} disabled={busy} onPress={() => setMode("view")} />
                </View>
              </View>
            )}
            {error ? <Text style={{ color: color.attention, fontFamily: font.regular, ...type.sub }}>{error}</Text> : null}

            {links.replacement ? <Linked label={S.memory.replacedBy} text={links.replacement.text} id={links.replacement.id} /> : null}
            {links.replaces.map((r) => (
              <Linked key={r.id} label={S.memory.replaces} text={r.text} id={r.id} />
            ))}

            {sources.length ? (
              <View style={{ gap: space(3.5), paddingTop: space(2) }}>
                <Hairline />
                <Text style={{ color: color.text, fontFamily: font.heavy, ...type.body }}>{S.memory.came}</Text>
                {sources.map((src, i) => (
                  <Fragment key={src.id}>
                    {i ? <Hairline /> : null}
                    <Source src={src} now={now} onOpen={opensInTalk(src) ? () => openSource(src) : null} />
                  </Fragment>
                ))}
              </View>
            ) : null}
          </>
        )}
      </ScrollView>
    </Animated.View>
  );
}
