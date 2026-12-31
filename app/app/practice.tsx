import { router, useFocusEffect } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { type ComponentRef, memo, type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { BackHandler, FlatList, Keyboard, Platform, Pressable, ScrollView, Text, type TextInput, View } from "react-native";
import { useKeyboardState } from "react-native-keyboard-controller";
import { useSyncExternalStore } from "react";
import Animated from "react-native-reanimated";
import Svg, { Defs, LinearGradient, Path, Rect, Stop } from "react-native-svg";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useSplit } from "../src/layout";
import { practiceSection } from "../src/pages";
import { MoodBlock } from "../src/MoodBlock";
import { useChosenPersona } from "../src/persona";
import { confirmed } from "../src/confirm";
import { effective, GRACE_MS, toSay } from "../src/practiceIO";
import { ears } from "../src/practiceVoice";
import type { Spoken } from "../src/practiceVoice.types";
import { bigSize, type Card, changed, type Colour, COLOURS, type Exchange, exchanges, firstColour, type Last, pips, type Practice, readPractice, readWords, type Result, type Session, shares, sideKeyOf, type Standing, stepsSpell, verdictOf, type Was, withLive, type Word, type Words } from "../src/practice";
import { askAbout, askLabel, roomTitle, targetLabel } from "../src/practiceLabels";
import { keyDown, spaceUp, targetOf } from "../src/practiceKeys";
import { rubySpells } from "../src/paint";
import { practiceSide } from "../src/practiceSide";
import { clock, dayLabel } from "../src/days";
import { S } from "../src/strings";
import { color, font, learned, learnedInk, radius, space, state, tone, type } from "../src/tokens";
import { RubyText } from "../src/ui/Markdown";
import type { Tone } from "../src/tone";
import { PitchSteps } from "../src/ui/PitchSteps";
import { ToneGraph, toneKey, type TonePlay } from "../src/ui/ToneGraph";
import { Question, Sliders } from "../src/ui/Icon";
import { Tip } from "../src/ui/Tip";
import { ClipButtons, type Clips, CouldNot, Examples, wouldNot } from "../src/ui/Examples";
import { MarkWords } from "../src/ui/Words";
import { useAnswerMic } from "../src/useAnswerMic";
import { useAppActive, useAutoMic } from "../src/useAutoMic";
import { useAgent } from "../src/useAgent";
import { engine, useEngine } from "../src/useEngine";
import { useDoing, useMood } from "../src/useMood";
import { useRoom } from "../src/useRoom";
import { flipPracticeIo, usePracticeIo } from "../src/usePracticeIo";
import { practiceLanguage } from "../src/usePracticeWords";
import { Composer } from "../src/ui/Composer";
import { MenuLayer, useDock } from "../src/ui/Dock";
import { AnswerBar, DotButton, IoSwitches, ReplayButton } from "../src/ui/PracticeBar";
import { RoomTalk } from "../src/ui/RoomTalk";
import { useReplay } from "../src/useReplay";

const T = S.practice;
const DOT: Record<Colour, string> = { ...learned, new: color.dim };
/** How each question went, in the learned colours: right green, with help yellow, missed red. */
const RESULT: Record<Result, string> = { right: learned.green, help: learned.yellow, missed: learned.red };
const OFF_SHOWN = 6;
const WEB = Platform.OS === "web";
/** The two words a button sends are read by the hub like any answer he types. */
const HINT = "Give me a hint";
const UNKNOWN = "I don't know";

function Button({ label, onPress, strong, disabled, tip }: { label: string; onPress: () => void; strong?: boolean; disabled?: boolean; tip?: string }) {
  return (
    <Tip
      onPress={onPress}
      disabled={disabled}
      label={label}
      tip={tip}
      tint={false}
      below
      style={({ pressed, hovered }) => ({
        minHeight: 44,
        justifyContent: "center",
        paddingHorizontal: space(4),
        borderRadius: radius.control,
        backgroundColor: strong ? color.text : pressed || hovered ? color.press : color.raised,
        opacity: disabled ? 0.4 : strong && (pressed || hovered) ? 0.85 : 1,
      })}
    >
      <Text style={{ color: strong ? color.bg : color.text, fontFamily: strong ? font.heavy : font.medium, ...type.body }}>{label}</Text>
    </Tip>
  );
}

/** A round button with an icon, for the room's quieter controls. */
function RoundButton({ label, onPress, on, children }: { label: string; onPress: () => void; on?: boolean; children: (ink: string) => ReactNode }) {
  return (
    <Tip
      onPress={onPress}
      label={label}
      tip={label}
      selected={on}
      tint={false}
      below
      style={({ pressed, hovered }) => ({ width: 44, height: 44, borderRadius: 22, alignItems: "center", justifyContent: "center", backgroundColor: on ? color.text : pressed || hovered ? color.hisLine : color.press })}
    >
      {children(on ? color.bg : color.sub)}
    </Tip>
  );
}

/** One pip per question of the session, in the colour of how it went, the open one ringed. */
function Pips({ session }: { session: Session }) {
  const all = pips(session);
  if (all.length < 2) return null;
  const at = session.results.length + 1;
  return (
    <View accessible accessibilityLabel={T.progress(at, session.size)} style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: space(1) }}>
      {all.map((pip, i) => (
        <Tip key={i} tip={T.pip[pip]?.(i + 1) ?? `${T.progress(i + 1, session.size)}: ${T.result[pip]}`} tint={false} below style={{ paddingVertical: space(1) }}>
          <View
            style={{
              width: 14,
              height: 6,
              borderRadius: 3,
              backgroundColor: pip === "now" ? "transparent" : pip === "later" ? color.line : RESULT[pip],
              borderWidth: pip === "now" ? 1.5 : 0,
              borderColor: color.text,
            }}
          />
        </Tip>
      ))}
    </View>
  );
}

function Score({ n, label, ink }: { n: number; label: string; ink: string }) {
  return (
    <View style={{ flexDirection: "row", alignItems: "baseline", gap: space(1.5) }}>
      <Text style={{ color: ink, fontFamily: font.display, ...type.title }}>{n}</Text>
      <Text style={{ color: color.sub, fontFamily: font.medium, ...type.sub }}>{label}</Text>
    </View>
  );
}

/** The colour of a practice word by dot and name, with the word when the line holds more than it. */
function ColourMark({ of: { colour, word } }: { of: Standing }) {
  if (!colour) return null;
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: space(1.5) }}>
      <View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: learnedInk[colour] }} />
      <Text style={{ color: learnedInk[colour], fontFamily: font.heavy, ...type.sub }}>{T.colour[colour]}</Text>
      {word ? <Text style={{ color: color.sub, fontFamily: font.medium, ...type.sub }}>{word}</Text> : null}
    </View>
  );
}

/** A word moving from one colour to another: the old colour fading into the new, with an arrow between their names. */
function ChangeChip({ from, to, big }: { from: Colour; to: Colour; big?: boolean }) {
  const id = `move-${from}-${to}`;
  const tall = big ? 36 : 28;
  const said = to === "green" ? T.movedGreen : T.moved(T.colour[from], T.colour[to]);
  return (
    <Tip tip={said} tint={false} style={{ alignSelf: "flex-start" }}>
      <View accessible accessibilityLabel={said} style={{ height: tall, flexDirection: "row", alignItems: "center", gap: space(1.5), paddingHorizontal: space(3), borderRadius: tall / 2, overflow: "hidden" }}>
        <View style={{ position: "absolute", left: 0, right: 0, top: 0, bottom: 0 }}>
          <Svg width="100%" height="100%">
            <Defs>
              <LinearGradient id={id} x1="0" y1="0" x2="1" y2="0">
                <Stop offset="0" stopColor={DOT[from]} stopOpacity={0.22} />
                <Stop offset="1" stopColor={DOT[to]} stopOpacity={0.34} />
              </LinearGradient>
            </Defs>
            <Rect x="0" y="0" width="100%" height="100%" fill={`url(#${id})`} />
          </Svg>
        </View>
        <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: DOT[from] }} />
        <Text style={{ color: learnedInk[from], fontFamily: font.medium, ...(big ? type.body : type.sub) }}>{T.colour[from]}</Text>
        <Svg width={16} height={12} viewBox="0 0 16 12">
          <Path d="M1 6h13M9.5 1.5 14 6l-4.5 4.5" stroke={color.text} strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" fill="none" />
        </Svg>
        <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: DOT[to] }} />
        <Text style={{ color: learnedInk[to], fontFamily: font.heavy, ...(big ? type.body : type.sub) }}>{T.colour[to]}</Text>
      </View>
    </Tip>
  );
}

const ink = ({ colour }: Standing) => (colour ? learnedInk[colour] : color.sub);

/** How he said a line, as a card of its own once it is no longer the question. */
function Told({ tone, target, play }: { tone: Tone; target: string; play?: TonePlay }) {
  return (
    <View style={{ gap: space(3), padding: space(5), borderRadius: radius.card, backgroundColor: color.raised }}>
      <RubyText text={`${tone.line}  ${tone.meaning}`} style={{ color: color.sub, fontFamily: font.medium, ...type.body }} />
      <ToneGraph tone={tone} ink={tone.colour ? learnedInk[tone.colour] : color.sub} target={target} play={play} />
    </View>
  );
}

/** A word he just met, taught: how it is written, read, said and used, and what to remember it by. */
function Lesson({ was, card, clips }: { was: Was; card: Card; clips: Clips | null }) {
  const [room, setRoom] = useState(0);
  const move = changed(was);
  const size = bigSize(card.word);
  const reading = card.reading !== card.word && !stepsSpell(card) && !rubySpells(card.word, card.paint, card.reading) ? card.reading : "";
  return (
    <View style={{ borderRadius: radius.card, backgroundColor: color.raised }}>
      {card.colour ? <View style={{ height: 6, borderTopLeftRadius: radius.card, borderTopRightRadius: radius.card, backgroundColor: DOT[card.colour] }} /> : null}
      <View style={{ gap: space(4), padding: space(5), paddingTop: card.colour ? space(3.5) : space(5) }}>
        {move ? <ChangeChip from={move.from} to={move.to} /> : <ColourMark of={was} />}
        {was.line !== card.word ? <RubyText text={`${was.line}  ${was.meaning}`} paint={was.paint} style={{ color: color.sub, fontFamily: font.medium, ...type.body }} /> : null}
        <View onLayout={(e) => setRoom(e.nativeEvent.layout.width)} style={{ gap: space(1) }}>
          <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", columnGap: space(3), rowGap: space(2) }}>
            <View style={{ flexShrink: 1, minWidth: 0 }}>
              <RubyText text={card.word} paint={card.paint} style={{ color: color.text, fontFamily: font.medium, fontSize: size, lineHeight: Math.round(size * 1.3) }} />
            </View>
            {clips ? <ClipButtons text={card.word} of={card} clips={clips} /> : null}
          </View>
          {wouldNot(card, clips) ? <CouldNot /> : null}
          {reading ? <Text style={{ color: color.sub, fontFamily: font.medium, ...type.body }}>{reading}</Text> : null}
          {card.meaning ? <Text style={{ color: color.text, fontFamily: font.medium, ...type.title }}>{card.meaning}</Text> : null}
        </View>
        {card.pitch ? <PitchSteps phrases={card.pitch} ink={card.colour ? learnedInk[card.colour] : color.sub} label={T.pitch} room={room} /> : null}
        {card.tip ? <RubyText text={card.tip} paint={card.tipPaint} style={{ color: color.text, fontFamily: font.regular, ...type.body }} /> : null}
        {card.examples.length ? (
          <View style={{ gap: space(2), paddingTop: space(4), borderTopWidth: 1, borderTopColor: color.line }}>
            <Text style={{ color: color.dim, fontFamily: font.medium, ...type.small }}>{T.examples}</Text>
            <Examples list={card.examples} clips={clips} few={2} />
          </View>
        ) : null}
      </View>
    </View>
  );
}

/** The line he answered last: its colour change when it moved, else its colour, with a rule for how it went. */
function Before({ was, clips }: { was: Was; clips: Clips | null }) {
  const [room, setRoom] = useState(0);
  const move = changed(was);
  return (
    <View onLayout={(e) => setRoom(e.nativeEvent.layout.width)} style={{ gap: space(2), paddingLeft: space(3), borderLeftWidth: 3, borderLeftColor: was.right ? learned.green : learned.red }}>
      <View style={{ flexShrink: 1, minWidth: 0 }}>
        <RubyText text={`${was.line}  ${was.meaning}`} paint={was.paint} style={{ color: color.sub, fontFamily: font.medium, ...type.body }} />
      </View>
      {move ? <ChangeChip from={move.from} to={move.to} big /> : <ColourMark of={was} />}
      {was.pitch ? <PitchSteps phrases={was.pitch} ink={ink(was)} label={T.pitch} room={room} size={14} /> : null}
      {was.card ? <Examples list={was.card.examples} clips={clips} few={1} /> : null}
    </View>
  );
}

/** One exchange: his answer over what came back, with a rule beside it in the colour of how it went. */
function Row({ x, replay }: { x: Exchange; replay: ReactNode }) {
  const how = x.mine ? verdictOf(x.verdict) : null;
  return (
    <Tip tip={how ? T.result[how] : null} tint={false} style={({ hovered }) => ({ flexDirection: "row", gap: space(3), paddingVertical: space(3), borderBottomWidth: 1, borderBottomColor: color.line, backgroundColor: hovered ? color.surface : "transparent" })}>
      <View style={{ width: 3, borderRadius: 1.5, backgroundColor: how ? RESULT[how] : "transparent" }} />
      <View style={{ flex: 1, minWidth: 0, gap: space(1) }}>
        {x.mine ? <RubyText text={x.mine} paint={x.minePaint} style={{ color: color.sub, fontFamily: font.medium, ...type.body }} /> : null}
        {x.his ? (
          <View style={{ flexDirection: "row", alignItems: "flex-start", gap: space(2) }}>
            <View style={{ flex: 1, minWidth: 0 }}>
              <RubyText text={x.his} paint={x.hisPaint} style={{ color: color.text, fontFamily: font.regular, ...type.chat }} />
            </View>
            <View style={{ marginTop: -space(2.5), marginBottom: -space(2), marginRight: -space(2) }}>{replay}</View>
          </View>
        ) : null}
      </View>
    </Tip>
  );
}

/** What was said in the session, newest first, under its heading and the score so far. */
function Transcript({ said, right, missed, replay }: { said: Exchange[]; right: number; missed: number; replay: (x: Exchange) => ReactNode }) {
  return (
    <View>
      <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "baseline", justifyContent: "space-between", columnGap: space(4) }}>
        <Text style={{ color: color.dim, fontFamily: font.medium, ...type.small }}>{T.said}</Text>
        <View style={{ flexDirection: "row", gap: space(4) }}>
          <Score n={right} label={T.right} ink={learned.green} />
          <Score n={missed} label={T.missed} ink={learned.red} />
        </View>
      </View>
      {said.map((x) => (
        <Row key={x.key} x={x} replay={x.his ? replay(x) : null} />
      ))}
    </View>
  );
}

/** The session before: when and how long, right and missed in their colours, and every word that changed colour. */
function Recap({ last }: { last: Last }) {
  const when = last.at ? T.recap.when(dayLabel(last.at), clock(last.at)) : "";
  const long = last.seconds ? T.recap.minutes(Math.round(last.seconds / 60)) : "";
  return (
    <View style={{ gap: space(4), padding: space(5), borderRadius: radius.card, backgroundColor: color.raised }}>
      <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "baseline", justifyContent: "space-between", columnGap: space(4), rowGap: space(2) }}>
        <View style={{ gap: space(0.5) }}>
          <Text style={{ color: color.text, fontFamily: font.medium, ...type.body }}>{T.last}</Text>
          {when || long ? <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub }}>{T.recap.line(when, long)}</Text> : null}
        </View>
        <View style={{ flexDirection: "row", gap: space(4) }}>
          <Score n={last.right} label={T.right} ink={learned.green} />
          <Score n={last.missed} label={T.missed} ink={learned.red} />
        </View>
      </View>
      {last.moved.length ? (
        <View style={{ gap: space(2) }}>
          {last.moved.map((m) => (
            <View key={`${m.word} ${m.from}`} style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", columnGap: space(3), rowGap: space(1.5) }}>
              <View style={{ flexShrink: 1, minWidth: 0, flexDirection: "row", alignItems: "baseline", gap: space(2) }}>
                <RubyText text={m.word} known={m.reading && m.reading !== m.word ? [[m.word, m.reading]] : []} style={{ color: color.text, fontFamily: font.medium, ...type.title }} />
                <Text numberOfLines={1} style={{ flexShrink: 1, color: color.sub, fontFamily: font.regular, ...type.sub }}>{m.meaning}</Text>
              </View>
              <ChangeChip from={m.from} to={m.to} />
            </View>
          ))}
        </View>
      ) : null}
    </View>
  );
}

/** All his words as one bar, each colour a segment sized by its count, the segment a tap that shows that colour's list. */
function WordBar({ words, picked, onPick }: { words: Words; picked: Colour; onPick: (colour: Colour) => void }) {
  const [room, setRoom] = useState(0);
  const widths = shares(COLOURS.map((c) => words.by[c].length), room - space(1) * (COLOURS.length - 1), 52);
  return (
    <View onLayout={(e) => setRoom(e.nativeEvent.layout.width)} style={{ flexDirection: "row", gap: space(1) }}>
      {room
        ? COLOURS.map((one, i) => {
            const n = words.by[one].length;
            const on = one === picked;
            const name = `${T.colour[one]} ${n}`;
            return (
              <Tip
                key={one}
                onPress={() => onPick(one)}
                selected={on}
                label={name}
                tip={name}
                tint={false}
                style={({ pressed, hovered }) => ({ width: widths[i], height: 44, justifyContent: "center", opacity: pressed || hovered ? 0.85 : 1 })}
              >
                <View style={{ height: on ? 32 : 24, justifyContent: "center", paddingHorizontal: space(2), borderRadius: 8, backgroundColor: DOT[one], borderWidth: on ? 2 : 0, borderColor: color.text }}>
                  <Text numberOfLines={1} style={{ color: tone.ink, fontFamily: font.heavy, ...type.sub }}>
                    {on && widths[i] > 96 ? name : String(n)}
                  </Text>
                </View>
              </Tip>
            );
          })
        : null}
    </View>
  );
}

/** One word, and how many of the separate days to green it has been right on. */
const WordRow = memo(function WordRow({ w, colour, need }: { w: Word; colour: Colour; need: number }) {
  const bars = colour === "yellow" || colour === "red";
  return (
    <Tip
      tip={bars ? S.practice.io.wordDays(w.days, need) : T.colour[colour]}
      tint={false}
      style={({ hovered }) => ({ flexDirection: "row", alignItems: "center", gap: space(3), paddingVertical: space(2.5), paddingLeft: space(3), borderBottomWidth: 1, borderBottomColor: color.line, backgroundColor: hovered ? color.surface : "transparent" })}
    >
      <View style={{ position: "absolute", left: 0, top: space(2.5), bottom: space(2.5), width: 3, borderRadius: 1.5, backgroundColor: DOT[colour] }} />
      <View style={{ flex: 1, minWidth: 0 }}>
        <RubyText text={w.word} known={w.ruby} style={{ color: color.text, fontFamily: font.medium, ...type.title }} />
      </View>
      <Text style={{ flex: 1, minWidth: 0, color: color.sub, fontFamily: font.regular, ...type.body }}>{w.meaning}</Text>
      {bars ? (
        <View style={{ flexDirection: "row", gap: space(1) }} accessibilityLabel={`${w.days}/${need}`}>
          {Array.from({ length: need }, (_, i) => (
            <View key={i} style={{ width: 6, height: 14, borderRadius: 3, backgroundColor: i < w.days ? DOT[colour] : color.line }} />
          ))}
        </View>
      ) : null}
    </Tip>
  );
});

const lastPractice = (raw: unknown) => {
  const last = readPractice(raw);
  return last?.session ? null : last;
};

export default function PracticeRoom() {
  const insets = useSafeAreaInsets();
  const s = useEngine(({ link, practiceLive, practiceTick, sections }) => ({ link, practiceLive, practiceTick, sections }));
  const section = practiceSection(s.sections);
  const who = useChosenPersona();
  const agent = useAgent();
  const now = useDoing();
  const m = useMood();

  const [p, setP] = useRoom<Practice>("practice", lastPractice);
  const [words, setWords] = useRoom<Words>("practice-words", readWords);
  const [picked, setPicked] = useState<Colour | null>(null);
  const [failed, setFailed] = useState(false);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [room, setRoom] = useState(0);
  const [ask, setAsk] = useState(false);
  const [talk, setTalk] = useState(false);
  const [focused, setFocused] = useState(false);
  const [inField, setInField] = useState(false);
  const [held, setHeld] = useState<{ text: string; spoken: Spoken | null } | null>(null);
  const heldTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const spokenDraft = useRef<{ text: string; spoken: Spoken | null } | null>(null);
  const active = useAppActive();
  const typing = useKeyboardState((k) => k.isVisible);
  const newest = useRef(0);
  const loading = useRef<Promise<void>>(Promise.resolve());
  const asking = useRef<string | null>(null);
  const split = useSplit();
  const io = usePracticeIo();
  const can = ears.can;
  const heard = effective(io, can);
  const coachSaying = useSyncExternalStore(ears.saying.subscribe, ears.saying.get, () => false);

  const read = useCallback(async (at: number): Promise<void> => {
    const now = readPractice(await engine.practice());
    if (at !== newest.current) return loading.current;
    asking.current = now?.session?.asking ? (now.session.open?.id ?? null) : null;
    if (now) {
      setP(now);
      practiceLanguage.set(now.language);
      engine.heardLive(now.session?.lines.map((l) => l.clientId ?? null) ?? null);
    }
    setFailed(!now);
    if (!now || now.session?.open) return;
    void engine.practiceWords().then((listed) => {
      const list = readWords(listed);
      if (list && at === newest.current) setWords(list);
    });
  }, []);
  const load = useCallback(() => (loading.current = read(++newest.current)), [read]);
  useEffect(() => void load(), [load, s.practiceTick, s.link]);
  // Back from its settings, or from anywhere else, the room reads the practice again: a change made there names a new language.
  const seen = useRef(false);
  useFocusEffect(
    useCallback(() => {
      if (seen.current) void load();
      seen.current = true;
    }, [load]),
  );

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
    return !!words;
  };
  const start = async () => {
    setAsk(false);
    setTalk(false);
    let spoke = false;
    const ok = await run(() => engine.startPractice(who).then((out) => (out ? ((spoke = say(out.reply, out.persona)), true) : false)));
    if (ok) auto.begin(spoke, asking.current);
  };
  const stop = () => {
    auto.used();
    replay.drop();
    voice.cancel();
    ears.hush();
    void run(() => engine.stopPractice());
  };
  const place = [S.rooms.practice, ...(p?.session?.open ? [p.session.open.big] : [])];
  const asked = () => {
    if (split) return;
    Keyboard.dismiss();
    setTalk(true);
  };
  const answer = async (raw: string, spoken?: Spoken | null) => {
    const text = raw.trim();
    if (!text || busy) return;
    auto.used();
    if (!spoken) voice.cancel();
    const took = await run(() => engine.answerPractice(text, open?.id ?? "", spoken));
    if (!took) return setDraft((cur) => cur || text);
    if (took.other) {
      void engine.send(text, section, undefined, undefined, place, undefined, agent);
      setAsk(true);
      asked();
    } else auto.begin(say(took.reply, took.persona), asking.current);
  };
  const unhold = () => {
    if (heldTimer.current) clearTimeout(heldTimer.current);
    heldTimer.current = null;
    setHeld(null);
  };
  const answerNow = useRef(answer);
  answerNow.current = answer;
  const sendHeld = (it: { text: string; spoken: Spoken | null }) => {
    unhold();
    void answerNow.current(it.text, it.spoken);
  };
  const cancelHeld = () => {
    if (!held) return;
    spokenDraft.current = held;
    setDraft(held.text);
    unhold();
  };
  const heardAnswer = (raw: string, spoken: Spoken | null) => {
    const { words } = confirmed(raw);
    if (!words) {
      if (held) sendHeld(held);
      else auto.begin(false, asking.current);
      return;
    }
    const it = { text: words, spoken };
    if (!heard.handsFree) {
      spokenDraft.current = it;
      setDraft(words);
      return;
    }
    setHeld(it);
    if (heldTimer.current) clearTimeout(heldTimer.current);
    heldTimer.current = setTimeout(() => sendHeld(it), GRACE_MS);
  };
  const voice = useAnswerMic(can.hear, p?.session?.open ?? null, heardAnswer, heard.handsFree);
  useEffect(() => unhold, []);
  useEffect(() => {
    spokenDraft.current = null;
    unhold();
  }, [p?.session?.open?.id, focused]);
  useEffect(() => ears.awake(heard.speaking && heard.handsFree && p?.session?.open != null && focused), [heard.speaking, heard.handsFree, p?.session?.open != null, focused]);
  useEffect(() => () => ears.awake(false), []);
  const replay = useReplay({
    pause: () => voice.pause() && !auto.hold(),
    reopen: () => {
      auto.used();
      voice.reopen();
    },
  });
  const replaying = replay.key != null && !replay.failed;
  const auto = useAutoMic(
    { speaking: heard.speaking, asking: p?.session?.asking === true && p.session.open != null, ask, here: focused && active, coach: coachSaying, busy, replaying, writing: !!draft.trim() || held != null || typing || (Platform.OS === "web" && inField), phase: voice.mic.phase },
    p?.session?.open?.id ?? null,
    { open: voice.auto, cancel: voice.cancel },
  );
  const field = useRef<ComponentRef<typeof TextInput>>(null);
  const replayButton = (key: string, text: string, persona: string | null | undefined, plain = false) =>
    can.say ? <ReplayButton plain={plain} playing={replaying && replay.key === key} failed={replay.failed && replay.key === key} onPress={() => replay.tap(key, text, persona ?? p?.session?.persona ?? who ?? null)} /> : null;
  const submit = () => {
    const text = draft;
    const kept = spokenDraft.current;
    spokenDraft.current = null;
    setDraft("");
    void answer(text, kept && kept.text === text.trim() ? kept.spoken : null);
  };

  const wasListening = useRef(heard.listening);
  const question = useRef("");
  useEffect(() => {
    if (heard.listening === wasListening.current) return;
    wasListening.current = heard.listening;
    if (!heard.listening) return ears.hush();
    const words = question.current;
    if (!words) return;
    voice.cancel();
    speak(words, p?.session?.persona ?? null);
    auto.begin(true, asking.current);
  }, [heard.listening, who]);
  const wasSpeaking = useRef(heard.speaking);
  useEffect(() => {
    if (wasSpeaking.current && !heard.speaking) {
      replay.shut();
      voice.reset();
    }
    wasSpeaking.current = heard.speaking;
  }, [heard.speaking]);

  const talkHere = !split && (ask || !p?.session?.open);
  const talkOpen = talk && talkHere;
  const here = focused && p != null;
  useEffect(() => {
    if (here) auto.begin(false, asking.current);
  }, [here, auto]);
  useFocusEffect(
    useCallback(() => {
      setFocused(true);
      return () => setFocused(false);
    }, []),
  );
  useEffect(() => {
    if (!talkOpen || !focused || Platform.OS === "web") return;
    const sub = BackHandler.addEventListener("hardwareBackPress", () => (setTalk(false), true));
    return () => sub.remove();
  }, [talkOpen, focused]);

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
  const micShown = open != null && !ask && focused;
  useEffect(() => {
    if (!micShown) micCancel();
  }, [micShown, micCancel]);
  const shutReplay = replay.shut;
  useEffect(() => shutReplay(), [open?.id, micShown, shutReplay]);
  useFocusEffect(useCallback(() => shutReplay, [shutReplay]));
  question.current = on?.asking ? (open?.question ?? "") : "";
  const again = on?.tone && !on.tone.result ? on.tone : null;
  const size = open ? bigSize(open.big) : 0;
  const said = on ? exchanges(withLive(on.lines, s.practiceLive)) : [];
  // An open question hides the words, whose meanings would answer it.
  const shown = open ? null : words;
  const colour = picked ?? (shown ? firstColour(shown) : "green");
  const language = p?.language ?? null;
  const target = targetLabel(language);
  const tonePlay = (tone: Tone): TonePlay | undefined =>
    can.say && (tone.take || tone.model)
      ? { playing: replaying ? replay.key : null, play: (which, mora) => replay.sound(toneKey(tone, which, mora), () => ears.clip(which, which === "take" ? tone.take : tone.model, mora)) }
      : undefined;
  const clips: Clips | null = can.say ? { playing: replaying ? replay.key : null, failed: replay.failed ? replay.key : null, play: (path) => replay.sound(path, () => ears.recording(path)) } : null;
  const plainBig = open ? stepsSpell(open) && !again : false;
  const transcript = on && said.length > 0 ? <Transcript said={said} right={on.right} missed={on.missed} replay={(x) => replayButton(x.key, x.his, x.persona, true)} /> : null;
  // Wide, a session takes both halves: the question on the left, what was said on the right in the place of the chat. A question
  // he asks about the language is answered in the chat, so asking hands the right half back to it.
  const wide = split && on != null && focused && !ask;
  const sideShown = wide && on ? (transcript ?? <Transcript said={[]} right={on.right} missed={on.missed} replay={() => null} />) : null;
  const sideKey = wide ? sideKeyOf(said, on, replay) : "";
  useEffect(() => {
    practiceSide.set(sideShown ? <SidePane>{sideShown}</SidePane> : null);
  }, [sideKey]);
  useEffect(() => () => practiceSide.set(null), []);

  // The browser's keys: Enter answers, H asks for a hint, Space held down holds the microphone open.
  const keysOn = WEB && focused && open != null && !ask && on?.asking === true;
  const keyed = useRef({ submit, hint: () => void answer(HINT), mic: () => (auto.used(), replay.drop(), voice.press()), finish: voice.press, cancel: voice.cancel, phase: voice.mic.phase, draft });
  keyed.current = { submit, hint: () => void answer(HINT), mic: () => (auto.used(), replay.drop(), voice.press()), finish: voice.press, cancel: voice.cancel, phase: voice.mic.phase, draft };
  // Set while Space that opened the microphone is still down. Its release is heard even after the keys switch off, so a short
  // tap, or a hold the question closed under, never leaves the microphone open.
  const spaceHeld = useRef(false);
  useEffect(() => {
    if (!keysOn) return;
    const down = (e: KeyboardEvent) => {
      const act = keyDown({ key: e.key, repeat: e.repeat, mod: e.ctrlKey || e.metaKey || e.altKey, target: targetOf(e.target) }, keyed.current);
      if (!act) return;
      e.preventDefault();
      const k = keyed.current;
      if (act === "submit") k.submit();
      else if (act === "field") field.current?.focus();
      else if (act === "hint") k.hint();
      else if (act === "open") {
        spaceHeld.current = true;
        k.mic();
      }
    };
    window.addEventListener("keydown", down);
    return () => window.removeEventListener("keydown", down);
  }, [keysOn]);
  useEffect(() => {
    if (!WEB) return;
    const up = (e: KeyboardEvent) => {
      if (e.key !== " " || !spaceHeld.current) return;
      spaceHeld.current = false;
      e.preventDefault();
      const act = spaceUp(keyed.current.phase);
      if (act === "finish") keyed.current.finish();
      else if (act === "cancel") keyed.current.cancel();
    };
    window.addEventListener("keyup", up);
    return () => window.removeEventListener("keyup", up);
  }, []);

  return (
    <MarkWords.Provider value={false}>
    <Animated.View style={[{ flex: 1, backgroundColor: color.bg }, dock.lift]}>
      <MenuLayer dock={dock} side={space(3.5)}>
      <StatusBar style={m.fill === color.attention ? "dark" : "light"} />
      <MoodBlock
        mood={{ ...m, headline: roomTitle(language) }}
        label={S.state[now]}
        height={118}
        inset={insets.top}
        onBack={() => (router.canGoBack() ? router.back() : router.replace("/"))}
        backLabel={S.back}
      />
      <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: space(2), paddingHorizontal: space(3.5), paddingTop: space(1), paddingBottom: space(2) }}>
        <IoSwitches io={io} can={can} flip={flipPracticeIo} />
        <View style={{ flexDirection: "row", alignItems: "center", gap: space(2) }}>
          <RoundButton label={T.settings} onPress={() => router.push("/practice-settings")}>
            {(tint) => <Sliders ink={tint} />}
          </RoundButton>
          {on ? <Button label={T.stop} onPress={stop} disabled={busy} /> : p ? <Button label={T.start} strong onPress={() => void start()} disabled={busy} /> : null}
        </View>
      </View>
      <FlatList
        style={{ flex: 1 }}
        contentContainerStyle={{ paddingHorizontal: space(3.5), paddingTop: space(1), paddingBottom: space(6) }}
        keyboardShouldPersistTaps="handled"
        data={shown ? shown.by[colour] : []}
        keyExtractor={(w, i) => `${i} ${w.word}`}
        renderItem={({ item }) => <WordRow w={item} colour={colour} need={words?.need ?? 0} />}
        ListHeaderComponent={
          <View style={{ gap: space(5) }}>
              {failed && s.link !== "starting" ? (
                <Pressable onPress={() => void load()} accessibilityRole="button">
                  <Text style={{ color: color.attention, fontFamily: font.regular, ...type.body }}>{T.offline}</Text>
                </Pressable>
              ) : null}
              {open ? (
                <View style={{ borderRadius: radius.card, backgroundColor: color.raised }}>
                  {open.colour ? <View accessible accessibilityLabel={T.colour[open.colour]} style={{ height: 6, borderTopLeftRadius: radius.card, borderTopRightRadius: radius.card, backgroundColor: DOT[open.colour] }} /> : null}
                  <View style={{ gap: space(1), padding: space(5), paddingTop: open.colour ? space(3.5) : space(5) }}>
                  <View style={{ flexDirection: "row", alignItems: "center", gap: space(2) }}>
                    <View style={{ flex: 1, minWidth: 0, gap: space(1.5) }}>
                      {on ? <Pips session={on} /> : null}
                      <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", columnGap: space(3), rowGap: space(1) }}>
                        <Text style={{ color: color.sub, fontFamily: font.medium, ...type.sub }}>{askLabel(open.ask, language)}</Text>
                        <ColourMark of={open} />
                      </View>
                    </View>
                    {on?.asking ? (
                      <RoundButton label={T.askThis} on={ask} onPress={() => setAsk(!ask)}>
                        {(tint) => <Question ink={tint} />}
                      </RoundButton>
                    ) : null}
                    {open.question ? replayButton(`open:${open.id}`, open.question, null) : null}
                  </View>
                  <View onLayout={(e) => setRoom(e.nativeEvent.layout.width)} style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "flex-end", columnGap: space(5), rowGap: space(3) }}>
                    <View style={{ flexShrink: 1, minWidth: 0 }}>
                      <RubyText text={open.big} known={plainBig ? [] : undefined} paint={open.paint} style={{ color: color.text, fontFamily: font.medium, fontSize: size, lineHeight: Math.round(size * 1.3) }} />
                    </View>
                    {open.pitch && !again ? (
                      <View style={{ flexShrink: 1, paddingBottom: space(2) }}>
                        <PitchSteps phrases={open.pitch} ink={ink(open)} label={T.pitch} room={room} />
                      </View>
                    ) : null}
                  </View>
                  {open.small ? <Text style={{ color: color.sub, fontFamily: font.regular, ...type.body }}>{open.small}</Text> : null}
                  {again ? (
                    <View style={{ paddingTop: space(3) }}>
                      <ToneGraph tone={again} ink={ink(open)} target={target} play={tonePlay(again)} />
                    </View>
                  ) : null}
                  {on && !on.asking ? (
                    <View style={{ flexDirection: "row", paddingTop: space(3) }}>
                      <Button label={T.resume} strong onPress={() => void start()} disabled={busy} />
                    </View>
                  ) : null}
                  </View>
                </View>
              ) : null}
              {on?.tone?.result ? <Told tone={on.tone} target={target} play={tonePlay(on.tone)} /> : null}
              {on?.was?.card?.first ? <Lesson key={`${on.id} ${on.results.length}`} was={on.was} card={on.was.card} clips={clips} /> : on?.was ? <Before key={`${on.id} ${on.results.length}`} was={on.was} clips={clips} /> : null}
              {on && !open && !on.asking ? (
                <View style={{ flexDirection: "row" }}>
                  <Button label={T.resume} strong onPress={() => void start()} disabled={busy} />
                </View>
              ) : null}
              {p && !on && !p.last ? <Text style={{ color: color.sub, fontFamily: font.regular, ...type.body }}>{T.empty}</Text> : null}
              {!on && p?.last ? <Recap last={p.last} /> : null}
              {wide ? null : transcript}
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
                <WordBar words={shown} picked={colour} onPick={setPicked} />
              </View>
            ) : null}
          </View>
        }
        ListEmptyComponent={shown ? <Text style={{ paddingTop: space(3), color: color.sub, fontFamily: font.regular, ...type.body }}>{T.none[colour]}</Text> : undefined}
      />
      <Animated.View style={[{ gap: space(2), paddingHorizontal: space(3.5), paddingTop: space(2) }, dock.bar]}>
        {talkHere ? <RoomTalk section={section} open={talkOpen} seeing={focused} share={typing ? 0.16 : 0.45} onOpen={() => setTalk(true)} onClose={() => setTalk(false)} /> : null}
        {open && !ask ? (
          <AnswerBar
            field={field}
            aside={
              <>
                <DotButton label={T.hint} dot={learned.yellow} tip={WEB ? T.keyed(T.hint, T.keys.hint) : undefined} onPress={() => void answer(HINT)} disabled={busy} />
                <DotButton label={T.unknown} dot={learned.red} tip={T.unknown} onPress={() => void answer(UNKNOWN)} disabled={busy} />
              </>
            }
            draft={draft}
            onDraft={setDraft}
            held={held ? { text: held.text, cancel: cancelHeld, send: () => sendHeld(held) } : null}
            onSend={submit}
            busy={busy}
            mic={voice.mic}
            said={voice.said}
            lead={heard.speaking}
            onFocused={setInField}
            onMic={() => {
              auto.used();
              replay.drop();
              voice.press();
            }}
            onCancel={() => {
              auto.used();
              replay.drop();
              voice.cancel();
            }}
          />
        ) : (
          <Composer section={section} placeholder={askAbout(language)} place={place} onSent={asked} />
        )}
      </Animated.View>
      </MenuLayer>
    </Animated.View>
    </MarkWords.Provider>
  );
}

/** The right half of a wide screen while a session runs: what was said, scrolling on its own. */
function SidePane({ children }: { children: ReactNode }) {
  const insets = useSafeAreaInsets();
  return (
    <MarkWords.Provider value={false}>
      <ScrollView style={{ flex: 1, backgroundColor: color.bg }} contentContainerStyle={{ paddingHorizontal: space(6), paddingTop: insets.top + space(6), paddingBottom: space(8), maxWidth: 760, width: "100%", alignSelf: "center" }}>
        {children}
      </ScrollView>
    </MarkWords.Provider>
  );
}
