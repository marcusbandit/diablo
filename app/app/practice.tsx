import { router, useFocusEffect } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { memo, type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { BackHandler, FlatList, Platform, Pressable, Text, TextInput, View } from "react-native";
import { useSyncExternalStore } from "react";
import Animated from "react-native-reanimated";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { doing, needsYou } from "../src/engine/derive";
import { cause } from "../src/engine/hubload";
import { openTalk, useSplit } from "../src/layout";
import { PRACTICE_SECTION } from "../src/pages";
import { mood } from "../src/mood";
import { MoodBlock } from "../src/MoodBlock";
import { useChosenPersona } from "../src/persona";
import { effective, toSay } from "../src/practiceIO";
import { ears } from "../src/practiceVoice";
import type { Spoken } from "../src/practiceVoice.types";
import { bigSize, type Colour, COLOURS, type Exchange, exchanges, firstColour, type Practice, readPractice, readWords, type Standing, type Was, withLive, type Word, type Words } from "../src/practice";
import { S } from "../src/strings";
import { color, font, learned, radius, space, state, type } from "../src/tokens";
import { RubyText } from "../src/ui/Markdown";
import type { Tone } from "../src/tone";
import { PitchSteps } from "../src/ui/PitchSteps";
import { ToneGraph } from "../src/ui/ToneGraph";
import { useAnswerMic } from "../src/useAnswerMic";
import { useAgent } from "../src/useAgent";
import { engine, useEngine } from "../src/useEngine";
import { flipPracticeIo, usePracticeIo } from "../src/usePracticeIo";
import { Composer } from "../src/ui/Composer";
import { MenuLayer, useDock } from "../src/ui/Dock";
import { IoSwitches, MicButton, ModeSwitch, ReplayButton } from "../src/ui/PracticeBar";
import { useReplay } from "../src/useReplay";

const T = S.practice;
const MARK: Record<string, string> = { right: state.speaking, wrong: state.trouble, give_up: state.trouble, close: color.attention };
const DOT: Record<Colour, string> = { ...learned, new: color.dim };
const INK: Record<Colour, string> = { ...learned, new: color.sub };
const OFF_SHOWN = 6;
/** The two words a button sends are read by the hub like any answer he types. */
const HINT = "Give me a hint";
const UNKNOWN = "I don't know";

function Button({ label, onPress, strong, disabled }: { label: string; onPress: () => void; strong?: boolean; disabled?: boolean }) {
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="button"
      style={({ pressed }) => ({
        minHeight: 44,
        justifyContent: "center",
        paddingHorizontal: space(4),
        borderRadius: radius.control,
        backgroundColor: strong ? color.text : pressed ? color.press : color.raised,
        opacity: disabled ? 0.4 : strong && pressed ? 0.8 : 1,
      })}
    >
      <Text style={{ color: strong ? color.bg : color.text, fontFamily: strong ? font.heavy : font.medium, ...type.body }}>{label}</Text>
    </Pressable>
  );
}

function Score({ n, label }: { n: number; label: string }) {
  return (
    <View style={{ flexDirection: "row", alignItems: "baseline", gap: space(1.5) }}>
      <Text style={{ color: color.text, fontFamily: font.display, ...type.title }}>{n}</Text>
      <Text style={{ color: color.sub, fontFamily: font.medium, ...type.sub }}>{label}</Text>
    </View>
  );
}

/** The colour of a practice word by dot and name, with the word when the line holds more than it. */
function ColourMark({ of: { colour, word } }: { of: Standing }) {
  if (!colour) return null;
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: space(1.5) }}>
      <View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: INK[colour] }} />
      <Text style={{ color: INK[colour], fontFamily: font.heavy, ...type.sub }}>{T.colour[colour]}</Text>
      {word ? <Text style={{ color: color.sub, fontFamily: font.medium, ...type.sub }}>{word}</Text> : null}
    </View>
  );
}

const ink = ({ colour }: Standing) => (colour ? INK[colour] : color.sub);

/** How he said a line, as a card of its own once it is no longer the question. */
function Told({ tone }: { tone: Tone }) {
  return (
    <View style={{ gap: space(3), padding: space(5), borderRadius: radius.card, backgroundColor: color.raised }}>
      <RubyText text={`${tone.line}  ${tone.meaning}`} style={{ color: color.sub, fontFamily: font.medium, ...type.body }} />
      <ToneGraph tone={tone} ink={tone.colour ? INK[tone.colour] : color.sub} />
    </View>
  );
}

/** The line he answered last, in its new colour. */
function Before({ was }: { was: Was }) {
  const [room, setRoom] = useState(0);
  return (
    <View onLayout={(e) => setRoom(e.nativeEvent.layout.width)} style={{ gap: space(2) }}>
      <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", columnGap: space(3), rowGap: space(1) }}>
        <View style={{ flexShrink: 1, flexDirection: "row", alignItems: "center", gap: space(2) }}>
          <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: was.right ? MARK.right : MARK.wrong }} />
          <View style={{ flexShrink: 1, minWidth: 0 }}>
            <RubyText text={`${was.line}  ${was.meaning}`} style={{ color: color.sub, fontFamily: font.medium, ...type.body }} />
          </View>
        </View>
        <ColourMark of={was} />
      </View>
      {was.pitch ? <PitchSteps phrases={was.pitch} ink={ink(was)} label={T.pitch} room={room} size={14} /> : null}
    </View>
  );
}

function Row({ x, replay }: { x: Exchange; replay: ReactNode }) {
  return (
    <View style={{ gap: space(1), paddingVertical: space(3), borderBottomWidth: 1, borderBottomColor: color.line }}>
      {x.mine ? (
        <View style={{ flexDirection: "row", alignItems: "center", gap: space(2) }}>
          <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: MARK[x.verdict] ?? color.dim }} />
          <View style={{ flex: 1, minWidth: 0 }}>
            <RubyText text={x.mine} style={{ color: color.sub, fontFamily: font.medium, ...type.body }} />
          </View>
        </View>
      ) : null}
      {x.his ? (
        <View style={{ flexDirection: "row", alignItems: "flex-start", gap: space(2) }}>
          <View style={{ flex: 1, minWidth: 0 }}>
            <RubyText text={x.his} style={{ color: color.text, fontFamily: font.regular, ...type.chat }} />
          </View>
          {replay}
        </View>
      ) : null}
    </View>
  );
}

function Chip({ colour, n, on, onPress }: { colour: Colour; n: number; on: boolean; onPress: () => void }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityState={{ selected: on }}
      style={({ pressed }) => ({
        minHeight: 44,
        flexDirection: "row",
        alignItems: "center",
        gap: space(1.5),
        paddingHorizontal: space(2.25),
        borderRadius: radius.control,
        borderWidth: 1,
        borderColor: on ? DOT[colour] : color.raised,
        backgroundColor: pressed ? color.press : color.raised,
      })}
    >
      <View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: DOT[colour] }} />
      <Text style={{ color: on ? color.text : color.sub, fontFamily: font.medium, ...type.body }}>{T.colour[colour]}</Text>
      <Text style={{ color: color.sub, fontFamily: font.medium, ...type.body }}>{n}</Text>
    </Pressable>
  );
}

/** One word, and how many of the separate days to green it has been right on. */
const WordRow = memo(function WordRow({ w, colour, need }: { w: Word; colour: Colour; need: number }) {
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: space(3), paddingVertical: space(2.5), borderBottomWidth: 1, borderBottomColor: color.line }}>
      <View style={{ flex: 1, minWidth: 0 }}>
        <RubyText text={w.word} known={w.ruby} style={{ color: color.text, fontFamily: font.medium, ...type.title }} />
      </View>
      <Text style={{ flex: 1, minWidth: 0, color: color.sub, fontFamily: font.regular, ...type.body }}>{w.meaning}</Text>
      {colour === "yellow" || colour === "red" ? (
        <View style={{ flexDirection: "row", gap: space(1) }} accessibilityLabel={`${w.days}/${need}`}>
          {Array.from({ length: need }, (_, i) => (
            <View key={i} style={{ width: 6, height: 14, borderRadius: 3, backgroundColor: i < w.days ? DOT[colour] : color.line }} />
          ))}
        </View>
      ) : null}
    </View>
  );
});

export default function PracticeRoom() {
  const insets = useSafeAreaInsets();
  const s = useEngine((x) => x);
  const who = useChosenPersona();
  const agent = useAgent();
  const now = doing(s, false);
  const m = mood(now, needsYou(s), s.link, cause(s.hubWatch, Date.now()));

  const [p, setP] = useState<Practice | null>(null);
  const [words, setWords] = useState<Words | null>(null);
  const [picked, setPicked] = useState<Colour | null>(null);
  const [failed, setFailed] = useState(false);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [room, setRoom] = useState(0);
  const [ask, setAsk] = useState(false);
  const newest = useRef(0);
  const split = useSplit();
  const io = usePracticeIo();
  const can = ears.can;
  const heard = effective(io, can);
  const coachSaying = useSyncExternalStore(ears.saying.subscribe, ears.saying.get, () => false);

  const load = useCallback(async () => {
    const at = ++newest.current;
    const read = readPractice(await engine.practice());
    if (at !== newest.current) return;
    if (read) {
      setP(read);
      engine.heardLive(read.session?.lines.map((l) => l.clientId ?? null) ?? null);
    }
    setFailed(!read);
    if (!read || read.session?.open) return;
    void engine.practiceWords().then((listed) => {
      const list = readWords(listed);
      if (list && at === newest.current) setWords(list);
    });
  }, []);
  useEffect(() => void load(), [load, s.practiceTick, s.link]);

  const run = async <T,>(call: () => Promise<T>) => {
    setBusy(true);
    const ok = await call();
    setBusy(false);
    await load();
    if (!ok) setFailed(true);
    return ok;
  };
  const speak = (words: string, persona: string | null) => {
    if (!replay.take(words, persona ?? who ?? null)) ears.say(words, persona ?? who ?? null);
  };
  const say = (reply: string, persona: string | null) => {
    const words = toSay(io, can, reply);
    if (words) speak(words, persona);
  };
  const start = () => void run(() => engine.startPractice(who).then((out) => (out ? (say(out.reply, out.persona), true) : false)));
  const stop = () => {
    ears.hush();
    void run(() => engine.stopPractice());
  };
  const answer = async (raw: string, spoken?: Spoken | null) => {
    const text = raw.trim();
    if (!text || busy) return;
    const took = await run(() => engine.answerPractice(text, open?.id ?? "", spoken));
    if (!took) return setDraft((cur) => cur || text);
    if (took.other) {
      void engine.send(text, undefined, undefined, undefined, undefined, undefined, agent);
      if (!split) openTalk();
    } else say(took.reply, took.persona);
  };
  const voice = useAnswerMic(heard.speaking, p?.session?.open ?? null, (text, spoken) => void answer(text, spoken));
  const replay = useReplay(voice);
  const replayButton = (key: string, text: string, persona: string | null | undefined) =>
    can.say ? <ReplayButton playing={replay.key === key && !replay.failed} failed={replay.key === key && replay.failed} onPress={() => replay.tap(key, text, persona ?? p?.session?.persona ?? who ?? null)} /> : null;
  const micPress = () => {
    replay.drop();
    voice.press();
  };
  const micStop = () => {
    replay.drop();
    voice.cancel();
  };
  const submit = () => {
    const text = draft;
    setDraft("");
    void answer(text);
  };

  const wasListening = useRef(heard.listening);
  const question = useRef("");
  useEffect(() => {
    if (heard.listening === wasListening.current) return;
    wasListening.current = heard.listening;
    if (!heard.listening) return ears.hush();
    const words = question.current;
    if (words) speak(words, null);
  }, [heard.listening, who]);

  useFocusEffect(
    useCallback(() => {
      if (Platform.OS === "web") return;
      const sub = BackHandler.addEventListener("hardwareBackPress", () => {
        if (router.canGoBack()) return false;
        router.replace("/");
        return true;
      });
      return () => sub.remove();
    }, []),
  );

  const dock = useDock(space(3.5));

  const on = p?.session ?? null;
  const open = on?.open ?? null;
  const micCancel = voice.cancel;
  const micShown = open != null && !ask;
  useEffect(() => {
    if (!micShown) micCancel();
  }, [micShown, micCancel]);
  const shutReplay = replay.shut;
  useEffect(() => shutReplay(), [open?.id, micShown, shutReplay]);
  useFocusEffect(useCallback(() => shutReplay, [shutReplay]));
  question.current = on?.asking ? (open?.question ?? "") : "";
  const asked = on?.tone && !on.tone.result ? on.tone : null;
  const size = open ? bigSize(open.big) : 0;
  const said = on ? exchanges(withLive(on.lines, s.practiceLive)) : [];
  const score = on ?? p?.last ?? null;
  // An open question hides the words, whose meanings would answer it.
  const shown = open ? null : words;
  const colour = picked ?? (shown ? firstColour(shown) : "green");

  return (
    <Animated.View style={[{ flex: 1, backgroundColor: color.bg }, dock.lift]}>
      <MenuLayer dock={dock} side={space(3.5)}>
      <StatusBar style={m.fill === color.attention ? "dark" : "light"} />
      <MoodBlock
        mood={{ ...m, headline: S.rooms.practice }}
        label={S.state[now]}
        height={118}
        inset={insets.top}
        onBack={() => (router.canGoBack() ? router.back() : router.replace("/"))}
        backLabel={S.back}
      />
      <IoSwitches io={io} can={can} flip={flipPracticeIo} />
      <FlatList
        style={{ flex: 1 }}
        contentContainerStyle={{ padding: space(3.5), paddingBottom: space(6) }}
        keyboardShouldPersistTaps="handled"
        data={shown ? shown.by[colour] : []}
        keyExtractor={(w, i) => `${i} ${w.word}`}
        renderItem={({ item }) => <WordRow w={item} colour={colour} need={words?.need ?? 0} />}
        ListHeaderComponent={
          <View style={{ gap: space(5) }}>
              {failed ? (
                <Pressable onPress={() => void load()} accessibilityRole="button">
                  <Text style={{ color: color.attention, fontFamily: font.regular, ...type.body }}>{T.offline}</Text>
                </Pressable>
              ) : null}
              {open ? (
                <View style={{ gap: space(1), padding: space(5), borderRadius: radius.card, backgroundColor: color.raised }}>
                  <View style={{ flexDirection: "row", alignItems: "center", gap: space(3) }}>
                    <View style={{ flex: 1, minWidth: 0, flexDirection: "row", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", columnGap: space(3), rowGap: space(1) }}>
                      <Text style={{ color: color.sub, fontFamily: font.medium, ...type.sub }}>{T.ask[open.ask]}</Text>
                      <ColourMark of={open} />
                    </View>
                    {open.question ? replayButton(`open:${open.id}`, open.question, null) : null}
                  </View>
                  <View onLayout={(e) => setRoom(e.nativeEvent.layout.width)} style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "flex-end", columnGap: space(5), rowGap: space(3) }}>
                    <View style={{ flexShrink: 1, minWidth: 0 }}>
                      <RubyText text={open.big} style={{ color: color.text, fontFamily: font.medium, fontSize: size, lineHeight: Math.round(size * 1.3) }} />
                    </View>
                    {open.pitch && !asked ? (
                      <View style={{ flexShrink: 1, paddingBottom: space(2) }}>
                        <PitchSteps phrases={open.pitch} ink={ink(open)} label={T.pitch} room={room} />
                      </View>
                    ) : null}
                  </View>
                  {open.small ? <Text style={{ color: color.sub, fontFamily: font.regular, ...type.body }}>{open.small}</Text> : null}
                  {asked ? (
                    <View style={{ paddingTop: space(3) }}>
                      <ToneGraph tone={asked} ink={ink(open)} />
                    </View>
                  ) : null}
                </View>
              ) : null}
              {on?.tone?.result ? <Told tone={on.tone} /> : null}
              {on?.was ? <Before was={on.was} /> : null}
              {p ? (
                <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: space(3) }}>
                  <View style={{ gap: space(1) }}>
                    {!on && p.last ? <Text style={{ color: color.dim, fontFamily: font.medium, ...type.small }}>{T.last}</Text> : null}
                    {score ? (
                      <View style={{ flexDirection: "row", gap: space(4) }}>
                        <Score n={score.right} label={T.right} />
                        <Score n={score.missed} label={T.missed} />
                      </View>
                    ) : (
                      <Text style={{ color: color.sub, fontFamily: font.regular, ...type.body }}>{T.empty}</Text>
                    )}
                  </View>
                  <View style={{ flexDirection: "row", gap: space(2) }}>
                    {on && !on.asking ? <Button label={T.resume} strong onPress={start} disabled={busy} /> : null}
                    {on ? <Button label={T.stop} onPress={stop} disabled={busy} /> : <Button label={T.start} strong onPress={start} disabled={busy} />}
                  </View>
                </View>
              ) : null}
              {said.length ? (
                <View>
                  <Text style={{ color: color.dim, fontFamily: font.medium, ...type.small }}>{T.said}</Text>
                  {said.map((x) => (
                    <Row key={x.key} x={x} replay={x.his ? replayButton(x.key, x.his, x.persona) : null} />
                  ))}
                </View>
              ) : null}
            {shown?.off.length ? (
              <View>
                <Text style={{ color: color.dim, fontFamily: font.medium, ...type.small }}>{T.tone.words}</Text>
                {shown.off.slice(0, OFF_SHOWN).map((w) => (
                  <View key={w.word} style={{ flexDirection: "row", alignItems: "center", gap: space(3), paddingVertical: space(2.5), borderBottomWidth: 1, borderBottomColor: color.line }}>
                    <View style={{ flex: 1, minWidth: 0 }}>
                      <RubyText text={w.word} style={{ color: color.text, fontFamily: font.medium, ...type.title }} />
                    </View>
                    <Text style={{ flex: 1, minWidth: 0, color: state.trouble, fontFamily: font.medium, ...type.body }}>{T.tone.kind[w.kind] ?? ""}</Text>
                  </View>
                ))}
              </View>
            ) : null}
            {shown ? (
              <View style={{ gap: space(2), paddingBottom: space(1) }}>
                <Text style={{ color: color.dim, fontFamily: font.medium, ...type.small }}>{T.words}</Text>
                <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(1.5) }}>
                  {COLOURS.map((one) => (
                    <Chip key={one} colour={one} n={shown.by[one].length} on={one === colour} onPress={() => setPicked(one)} />
                  ))}
                </View>
              </View>
            ) : null}
          </View>
        }
        ListEmptyComponent={shown ? <Text style={{ paddingTop: space(3), color: color.sub, fontFamily: font.regular, ...type.body }}>{T.none[colour]}</Text> : undefined}
      />
      <Animated.View style={[{ gap: space(2), paddingHorizontal: space(3.5), paddingTop: space(2) }, dock.bar]}>
        {open ? (
          <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: space(2) }}>
            {!ask ? (
              <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(2) }}>
                <Button label={T.hint} onPress={() => void answer(HINT)} disabled={busy} />
                <Button label={T.unknown} onPress={() => void answer(UNKNOWN)} disabled={busy} />
              </View>
            ) : (
              <View />
            )}
            <ModeSwitch ask={ask} onChange={setAsk} />
          </View>
        ) : null}
        {open && !ask ? (
          <View style={{ gap: space(2) }}>
            {heard.speaking ? <MicButton mic={voice.mic} said={voice.said} onPress={micPress} onCancel={micStop} coachSaying={coachSaying} /> : null}
            {!voice.open && !replay.reopen ? (
              <View style={{ flexDirection: "row", gap: space(2) }}>
                <TextInput
                  value={draft}
                  onChangeText={setDraft}
                  onSubmitEditing={submit}
                  submitBehavior="submit"
                  returnKeyType="send"
                  autoCapitalize="none"
                  autoCorrect={false}
                  placeholder={T.placeholder}
                  placeholderTextColor={color.dim}
                  accessibilityLabel={T.placeholder}
                  style={{ flex: 1, minWidth: 0, backgroundColor: color.raised, borderRadius: radius.field, paddingHorizontal: space(3), paddingVertical: space(2.5), color: color.text, fontFamily: font.regular, ...type.body }}
                />
                <Button label={T.send} strong onPress={submit} disabled={!draft.trim() || busy} />
              </View>
            ) : null}
          </View>
        ) : (
          <Composer section={PRACTICE_SECTION} placeholder={T.io.askPlaceholder} onSent={() => (split ? undefined : openTalk())} />
        )}
      </Animated.View>
      </MenuLayer>
    </Animated.View>
  );
}
