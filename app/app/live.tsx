import { router, useLocalSearchParams } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { type ComponentRef, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { FlatList, type ListRenderItem, type NativeScrollEvent, type NativeSyntheticEvent, Pressable, Text, TextInput, View } from "react-native";
import Animated from "react-native-reanimated";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { newClientId } from "../src/engine/store";
import type { Talk } from "../src/engine/wire";
import { useSplit } from "../src/layout";
import { BarButton } from "../src/MoodBlock";
import { S } from "../src/strings";
import { called, ended, endWord, LINE_CHARS, newestFirst, type Said, stageOf } from "../src/talking";
import { color, font, radius, space, tone, type } from "../src/tokens";
import { useDock } from "../src/ui/Dock";
import { ArrowDown, Back } from "../src/ui/Icon";
import { Lasted, SaidLine } from "../src/ui/Talking";
import { engine, useEngine } from "../src/useEngine";
import { useTalk } from "../src/useTalks";

const COLUMN = 760;
const NEAR = 40;
const HELD = { minIndexForVisible: 0 };

const back = () => (router.canGoBack() ? router.back() : router.replace("/"));
const keyOf = (line: Said) => line.key;
const draw: ListRenderItem<Said> = ({ item }) => <SaidLine who={item.who} name={item.name} text={item.text} now={item.now} />;

function Wide({ label, ink, fill, disabled, onPress }: { label: string; ink: string; fill: string; disabled?: boolean; onPress: () => void }) {
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="button"
      style={({ pressed }) => ({ minHeight: 48, alignItems: "center", justifyContent: "center", borderRadius: radius.field, paddingHorizontal: space(4), backgroundColor: fill, opacity: disabled ? 0.5 : pressed ? 0.8 : 1 })}
    >
      <Text style={{ color: ink, fontFamily: font.heavy, ...type.body }}>{label}</Text>
    </Pressable>
  );
}

function Lines({ talk }: { talk: Talk }) {
  const list = useRef<ComponentRef<typeof FlatList<Said>>>(null);
  const [up, setUp] = useState(false);
  const { kind, title, lines, now } = talk;
  const rows = useMemo(() => newestFirst({ kind, title, lines, now }), [kind, title, lines, now]);
  const onScroll = useCallback((e: NativeSyntheticEvent<NativeScrollEvent>) => setUp(e.nativeEvent.contentOffset.y > NEAR), []);
  return (
    <View style={{ flex: 1 }}>
      <FlatList
        ref={list}
        inverted
        data={rows}
        keyExtractor={keyOf}
        renderItem={draw}
        style={{ flex: 1 }}
        contentContainerStyle={{ width: "100%", maxWidth: COLUMN, alignSelf: "center", paddingHorizontal: space(4), paddingVertical: space(3) }}
        keyboardShouldPersistTaps="handled"
        scrollEventThrottle={32}
        onScroll={onScroll}
        maintainVisibleContentPosition={up ? HELD : undefined}
      />
      {up ? (
        <View pointerEvents="box-none" style={{ position: "absolute", left: 0, right: 0, bottom: space(2), alignItems: "center" }}>
          <Pressable
            onPress={() => list.current?.scrollToOffset({ offset: 0, animated: true })}
            accessibilityRole="button"
            accessibilityLabel={S.talking.newest}
            hitSlop={space(1)}
            style={({ pressed }) => ({ width: 44, height: 44, borderRadius: 22, alignItems: "center", justifyContent: "center", backgroundColor: pressed ? color.press : color.raised, borderWidth: 1, borderColor: color.line })}
          >
            <ArrowDown ink={color.text} />
          </Pressable>
        </View>
      ) : null}
    </View>
  );
}

function SayLine({ id, onTrouble }: { id: string; onTrouble: (words: string) => void }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const sent = useRef({ line: "", clientId: "" });
  const line = text.trim();
  const say = async () => {
    if (!line || busy) return;
    setBusy(true);
    onTrouble("");
    if (sent.current.line !== line) sent.current = { line, clientId: newClientId("say") };
    const failed = await engine.sayInTalk(id, line, sent.current.clientId);
    setBusy(false);
    if (failed) return onTrouble(failed.status === 409 ? S.talking.unsaid : failed.error);
    sent.current = { line: "", clientId: "" };
    setText((held) => (held === text ? "" : held));
  };
  return (
    <View style={{ flexDirection: "row", alignItems: "flex-end", gap: space(2) }}>
      <TextInput
        value={text}
        onChangeText={setText}
        onSubmitEditing={() => void say()}
        submitBehavior="submit"
        returnKeyType="send"
        multiline
        maxLength={LINE_CHARS}
        placeholder={S.talking.field}
        placeholderTextColor={color.dim}
        accessibilityLabel={S.talking.field}
        style={{ flex: 1, minWidth: 0, minHeight: 48, maxHeight: 120, borderRadius: radius.field, paddingHorizontal: space(4), paddingVertical: space(3), textAlignVertical: "center", backgroundColor: color.raised, color: color.text, fontFamily: font.body, ...type.body }}
      />
      <Wide label={S.talking.say} ink={color.bg} fill={color.text} disabled={!line || busy} onPress={() => void say()} />
    </View>
  );
}

export default function Live() {
  const { id = "" } = useLocalSearchParams<{ id?: string }>();
  const insets = useSafeAreaInsets();
  const split = useSplit();
  const talk = useTalk(id);
  const away = useEngine((s) => s.link !== "online" && s.link !== "starting");
  const dock = useDock(space(2.5));
  const [trouble, setTrouble] = useState("");
  const [ending, setEnding] = useState(false);

  useEffect(() => {
    if (!away) setTrouble((held) => (held === S.talking.away ? "" : held));
  }, [away]);

  const end = async () => {
    setEnding(true);
    setTrouble("");
    const failed = await engine.endTalk(id);
    if (failed && failed.status !== 409) setTrouble(failed.error);
    setEnding(false);
  };

  const stage = talk ? stageOf(talk) : "over";
  const live = stage !== "over";
  const title = talk ? (live ? called(talk) : ended(talk)) : S.talking.gone;
  const words = live ? (away ? S.talking.away : trouble) : trouble === S.talking.unsaid ? trouble : "";

  return (
    <Animated.View style={[{ flex: 1, backgroundColor: color.bg, paddingTop: insets.top, paddingLeft: insets.left, paddingRight: split ? 0 : insets.right }, dock.lift]}>
      <StatusBar style="light" />
      <View style={{ minHeight: 64, flexDirection: "row", alignItems: "center", gap: space(2), paddingHorizontal: space(2), paddingVertical: space(2), borderBottomWidth: 1, borderBottomColor: color.line }}>
        <BarButton onPress={back} label={S.back}>
          <Back ink={color.text} />
        </BarButton>
        <View style={{ flex: 1, minWidth: 0 }}>
          <Text numberOfLines={2} accessibilityRole="header" accessibilityLiveRegion="polite" style={{ color: color.text, fontFamily: font.display, ...type.title, fontSize: 18, lineHeight: 22 }}>
            {title}
          </Text>
          {talk?.began && (live || talk.ended) ? <Lasted since={talk.began} until={live ? null : talk.ended} /> : null}
        </View>
        {live && talk ? <Wide label={endWord(talk.kind)} ink={tone.ink} fill={tone.fail} disabled={ending} onPress={() => void end()} /> : null}
      </View>
      {talk?.kept && stage !== "waiting" ? (
        <Lines talk={talk} />
      ) : (
        <View style={{ flex: 1, alignItems: "center", justifyContent: "center", padding: space(5) }}>{talk && !talk.kept && !live ? <Text style={{ color: color.sub, fontFamily: font.regular, ...type.body, textAlign: "center" }}>{S.talking.forgotten}</Text> : null}</View>
      )}
      <Animated.View style={[{ width: "100%", maxWidth: COLUMN, alignSelf: "center", paddingHorizontal: space(3), paddingTop: space(2), gap: space(2) }, dock.bar]}>
        {words ? (
          <Text accessibilityLiveRegion="polite" style={{ color: color.attention, fontFamily: font.regular, ...type.body, paddingHorizontal: space(1) }}>
            {words}
          </Text>
        ) : null}
        {stage === "on" ? <SayLine id={id} onTrouble={setTrouble} /> : null}
        {stage === "over" ? <Wide label={S.back} ink={color.text} fill={color.raised} onPress={back} /> : null}
      </Animated.View>
    </Animated.View>
  );
}
