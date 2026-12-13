import { router, useFocusEffect, useIsFocused } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { type ComponentRef, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { BackHandler, Pressable, ScrollView, Text, TextInput, View } from "react-native";
import { useReanimatedKeyboardAnimation } from "react-native-keyboard-controller";
import Animated, { FadeIn, LinearTransition, useAnimatedStyle, useReducedMotion } from "react-native-reanimated";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { doing, needsYou } from "../src/engine/derive";
import type { Block, Resolved, ResolvedItem } from "../src/engine/wire";
import { useSplit } from "../src/layout";
import { mood } from "../src/mood";
import { MoodBlock } from "../src/MoodBlock";
import { color, font, group as groupColor, motion, radius, space, state, type, type State } from "../src/tokens";
import { poseOf } from "../src/poses";
import { Working } from "../src/ui/Bubble";
import { Composer } from "../src/ui/Composer";
import { ExerciseIcon } from "../src/ui/ExerciseIcon";
import { RoomTalk } from "../src/ui/RoomTalk";
import { engine, useEngine } from "../src/useEngine";
import { useWhere } from "../src/where";
import {
  amount,
  type Bars,
  clamp,
  type Effort,
  type Exercise,
  formatWeight,
  logAct,
  readBars,
  readLogger,
  searchExercises,
  type Session,
  vague,
  type Slot,
  suggestNext,
} from "../src/workout";
import { cause } from "../src/engine/hubload";

const SECTION = "workout";
/** A group's colour in dots and the chart; cardio and anything else stays neutral. */
const tint = (g: string | undefined): string => (g ? groupColor[g as keyof typeof groupColor] : undefined) ?? color.dim;
/** Words that read as a description rather than a name go to Diablo after this pause in typing. */
const ASK_AFTER_MS = 450;

const T = {
  state: { resting: "Resting", listening: "Listening", thinking: "Thinking", speaking: "Speaking", trouble: "Trouble" } as Record<State, string>,
  back: "Back to the den",
  title: "Workout",
  find: "Find or describe an exercise",
  recent: "Recent",
  more: "More",
  next: "Up next",
  start: "Start",
  restDay: "Rest day",
  takeRest: "Take a rest day",
  protecting: (spots: string) => `Protecting ${spots}`,
  diabloPick: "Diablo's pick",
  reading: "Finding a match",
  newOne: "New exercise",
  somethingElse: "Something else",
  addAsIs: (name: string) => `Add "${name}"`,
  change: "Change",
  lastTime: "Last time",
  sets: "Sets",
  reps: "Reps",
  seconds: "Seconds",
  weight: "Weight",
  bodyweight: "Bodyweight",
  felt: "How it felt",
  effort: { easy: "Easy", normal: "Good", hard: "Hard" } as Record<Effort, string>,
  log: (sets: number, reps: string, w: string) => {
    const tail = w ? ` at ${w}` : "";
    return sets === 1 ? `Log ${reps}${tail}` : `Log ${sets} × ${reps}${tail}`;
  },
  done: "Finish",
  today: "Today",
  setsToday: (n: number) => (n === 1 ? "1 set" : `${n} sets`),
  nothingToday: "No sets yet",
  now: "Now",
  history: "Two weeks",
  setsOn: (day: string, n: number) => `${day}: ${n === 1 ? "1 set" : `${n} sets`}`,
  groups: { push: "Push", pull: "Pull", legs: "Legs", core: "Core" } as Record<string, string>,
  offline: "I can't reach the hub, sir.",
  talk: "Talk to Diablo",
  where: {
    page: "Workout",
    overview: "Overview",
    next: (name: string) => `Up next is ${name}`,
    finding: (q: string) => `Finding an exercise, typed "${q}"`,
    read: (name: string) => `Diablo read it as ${name}`,
    logging: (name: string) => `Logging ${name}`,
    entry: (sets: number, reps: string, w: string) => `${sets} × ${reps}${w ? ` at ${w}` : ""}`,
    open: (sets: string) => `Open session: ${sets}`,
    felt: (e: string) => `Felt ${e}`,
    field: (f: string) => `In the ${f} field`,
    answers: "Reading Diablo's answers here",
  },
} as const;

type Picked = Pick<Exercise, "id" | "name" | "timed" | "point" | "group"> & { known?: boolean };
type Asked = { text: string; out: Resolved | null; pending: boolean };

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const dayName = (iso: string) => {
  const d = new Date(`${iso}T12:00:00`);
  return Number.isNaN(d.getTime()) ? iso : `${WEEKDAYS[d.getDay()]} ${d.getDate()}`;
};

function Heading({ children }: { children: string }) {
  return <Text style={{ color: color.dim, fontFamily: font.medium, ...type.small }}>{children}</Text>;
}

function Chip({ label, onPress, strong, dot, selected, ghost }: { label: string; onPress: () => void; strong?: boolean; dot?: string; selected?: boolean; ghost?: boolean }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityState={selected != null ? { selected } : undefined}
      style={({ pressed }) => ({
        flexDirection: "row",
        alignItems: "center",
        gap: space(2),
        backgroundColor: strong || selected ? color.text : pressed ? color.press : ghost ? "transparent" : color.raised,
        borderWidth: ghost ? 1 : 0,
        borderColor: color.line,
        borderRadius: radius.control,
        paddingHorizontal: space(3.5),
        paddingVertical: space(2.25),
      })}
    >
      {dot ? <View style={{ width: 7, height: 7, borderRadius: 3.5, backgroundColor: dot }} /> : null}
      <Text style={{ color: strong || selected ? color.bg : color.text, fontFamily: font.medium, ...type.sub }}>{label}</Text>
    </Pressable>
  );
}

const TILE = 92;

/** One exercise in the picker: its figure on a badge in its group's colour, the name under it. */
function Tile({ e, onPress }: { e: Exercise; onPress: () => void }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={e.name}
      style={({ pressed }) => ({ width: TILE, alignItems: "center", gap: space(2), opacity: pressed ? 0.6 : 1 })}
    >
      <ExerciseIcon pose={poseOf(e)} fill={tint(e.group)} />
      <Text numberOfLines={2} style={{ color: color.text, fontFamily: font.medium, ...type.small, textAlign: "center" }}>
        {e.name}
      </Text>
    </Pressable>
  );
}

/** A labelled row of tiles that scrolls sideways, edge to edge. */
function TileRow({ label, list, onPick }: { label: string; list: Exercise[]; onPick: (e: Exercise) => void }) {
  return (
    <View style={{ gap: space(3) }}>
      <Heading>{label}</Heading>
      <ScrollView
        horizontal
        showsHorizontalScrollIndicator={false}
        keyboardShouldPersistTaps="handled"
        style={{ marginHorizontal: -space(4) }}
        contentContainerStyle={{ paddingHorizontal: space(4), gap: space(1) }}
      >
        {list.map((e) => (
          <Tile key={e.id} e={e} onPress={() => onPick(e)} />
        ))}
      </ScrollView>
    </View>
  );
}

function Round({ sign, label, onPress, size = 52 }: { sign: "−" | "+"; label: string; onPress: () => void; size?: number }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={label}
      hitSlop={space(1)}
      style={({ pressed }) => ({ width: size, height: size, borderRadius: size / 2, backgroundColor: pressed ? color.press : color.raised, alignItems: "center", justifyContent: "center" })}
    >
      <Text style={{ color: color.text, fontFamily: font.display, fontSize: size * 0.48, lineHeight: size * 0.6 }}>{sign}</Text>
    </Pressable>
  );
}

/** The number he types or steps: big for reps, small for sets. */
function Count({ label, value, onChange, low, high, step = 1, big, onFocus, onBlur }: {
  label: string; value: number; onChange: (n: number) => void; low: number; high: number; step?: number; big?: boolean; onFocus?: () => void; onBlur?: () => void;
}) {
  const [text, setText] = useState(String(value));
  useEffect(() => setText(String(value)), [value]);
  const size = big ? 60 : 40;
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: big ? space(3) : space(2) }}>
      <Round sign="−" size={size} label={`${label} -${step}`} onPress={() => onChange(clamp(value - step, low, high))} />
      <TextInput
        value={text}
        onChangeText={(t) => {
          const digits = t.replace(/[^0-9]/g, "");
          if (!digits) return setText("");
          const n = clamp(Number(digits), low, high);
          setText(String(n));
          onChange(n);
        }}
        onFocus={onFocus}
        onBlur={() => (setText(String(value)), onBlur?.())}
        keyboardType="number-pad"
        selectTextOnFocus
        accessibilityLabel={label}
        style={{
          flex: 1,
          minWidth: big ? 88 : 44,
          textAlign: "center",
          color: color.text,
          fontFamily: big ? font.displayHeavy : font.display,
          ...(big ? { fontSize: 64, lineHeight: 72 } : type.head),
          paddingVertical: 0,
          fontVariant: ["tabular-nums"],
        }}
      />
      <Round sign="+" size={size} label={`${label} +${step}`} onPress={() => onChange(clamp(value + step, low, high))} />
    </View>
  );
}

/** The sets of one session as small pills, with how it felt after them. */
function SetPills({ s, dim }: { s: Session; dim?: boolean }) {
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: space(1.5) }}>
      {s.sets.map((n, i) => {
        const w = formatWeight(s.weights?.[i] ?? s.weightKg, s.weightKind);
        return (
          <View key={i} style={{ borderRadius: radius.control, borderWidth: 1, borderColor: color.line, paddingHorizontal: space(2.5), paddingVertical: space(1) }}>
            <Text style={{ color: dim ? color.sub : color.text, fontFamily: font.medium, ...type.sub, fontVariant: ["tabular-nums"] }}>
              {amount(n, s.timed)}
              {w ? <Text style={{ color: color.dim }}>{`  ${w}`}</Text> : null}
            </Text>
          </View>
        );
      })}
      {s.effort ? <Text style={{ color: color.dim, fontFamily: font.medium, ...type.small }}>{T.effort[s.effort]}</Text> : null}
    </View>
  );
}

/** Sets a day for two weeks, stacked by group in the fixed group order. A tap on a day reads it out. */
function SetsChart({ bars }: { bars: Bars }) {
  const totals = bars.labels.map((_, i) => bars.series.reduce((n, s) => n + (s.values[i] ?? 0), 0));
  const top = Math.max(1, ...totals);
  const [picked, setPicked] = useState(bars.labels.length - 1);
  const height = 112;
  const used = bars.series.filter((s) => s.values.some((v) => v > 0));
  const at = Math.min(picked, bars.labels.length - 1);
  return (
    <View style={{ gap: space(3) }}>
      <View style={{ flexDirection: "row", alignItems: "baseline", justifyContent: "space-between", gap: space(3) }}>
        <Heading>{T.history}</Heading>
        <Text style={{ color: color.text, fontFamily: font.medium, ...type.sub, fontVariant: ["tabular-nums"] }}>{T.setsOn(dayName(bars.dates[at] ?? ""), totals[at] ?? 0)}</Text>
      </View>
      <View style={{ height, flexDirection: "row", alignItems: "flex-end", gap: 3 }}>
        {bars.labels.map((label, i) => {
          const parts = used.map((s) => ({ name: s.name, v: s.values[i] ?? 0 })).filter((p) => p.v > 0);
          return (
            <Pressable
              key={i}
              onPress={() => setPicked(i)}
              accessibilityRole="button"
              accessibilityLabel={T.setsOn(dayName(bars.dates[i] ?? label), totals[i])}
              style={{ flex: 1, height: "100%", justifyContent: "flex-end", opacity: i === at ? 1 : 0.55 }}
            >
              {totals[i] ? (
                <View style={{ gap: 2, borderTopLeftRadius: 4, borderTopRightRadius: 4, overflow: "hidden" }}>
                  {[...parts].reverse().map((p) => (
                    <View key={p.name} style={{ height: Math.max(3, (p.v / top) * (height - 8) - 2), backgroundColor: tint(p.name) }} />
                  ))}
                </View>
              ) : (
                <View style={{ height: 2, borderRadius: 1, backgroundColor: color.line }} />
              )}
            </Pressable>
          );
        })}
      </View>
      <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
        {[0, Math.floor((bars.labels.length - 1) / 2), bars.labels.length - 1].map((i, k) => (
          <Text key={k} style={{ color: color.dim, fontFamily: font.body, ...type.small }}>{dayName(bars.dates[i] ?? bars.labels[i])}</Text>
        ))}
      </View>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(4) }}>
        {used.map((s) => (
          <View key={s.name} style={{ flexDirection: "row", alignItems: "center", gap: space(1.5) }}>
            <View style={{ width: 9, height: 9, borderRadius: 2, backgroundColor: tint(s.name) }} />
            <Text style={{ color: color.sub, fontFamily: font.body, ...type.small }}>{T.groups[s.name] ?? s.name}</Text>
          </View>
        ))}
      </View>
    </View>
  );
}

function TodayRow({ s }: { s: Session }) {
  return (
    <View style={{ gap: space(1.5), paddingVertical: space(3), borderBottomWidth: 1, borderBottomColor: color.line }}>
      <View style={{ flexDirection: "row", alignItems: "baseline", gap: space(3) }}>
        <Text style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.medium, ...type.body }}>{s.name}</Text>
        <Text style={{ color: s.open ? state.listening : color.dim, fontFamily: font.medium, ...type.sub }}>{s.open ? T.now : s.at}</Text>
      </View>
      <SetPills s={s} dim />
    </View>
  );
}

export default function Workout() {
  const insets = useSafeAreaInsets();
  const reduce = useReducedMotion();
  const split = useSplit();
  const s = useEngine((x) => x);
  const now = doing(s, false);
  const m = mood(now, needsYou(s), s.link, cause(s.hubWatch, Date.now()));
  const tick = s.panelTick[SECTION] ?? 0;

  const [blocks, setBlocks] = useState<Block[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [query, setQuery] = useState("");
  const [asked, setAsked] = useState<Asked | null>(null);
  /** The words Diablo last answered, so the same words are not asked twice in a row. */
  const answered = useRef("");
  const [picked, setPicked] = useState<Picked | null>(null);
  const [fromWords, setFromWords] = useState<{ text: string; also: ResolvedItem[] } | null>(null);
  const [changing, setChanging] = useState(false);
  const [sets, setSets] = useState(3);
  const [reps, setReps] = useState(10);
  const [weightText, setWeightText] = useState("");
  const [effort, setEffort] = useState<Effort | null>(null);
  const [field, setField] = useState<string | null>(null);
  const [talkOpen, setTalkOpen] = useState(false);
  const focused = useIsFocused();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const scroller = useRef<ComponentRef<typeof ScrollView>>(null);

  const logger = useMemo(() => readLogger(blocks), [blocks]);
  const bars = useMemo(() => readBars(blocks), [blocks]);
  const open = logger?.current ?? null;
  const openMeta = open && logger ? logger.library.find((e) => e.id === open.exercise) : undefined;
  const target: Picked | null = picked ?? (open && !changing ? { id: open.exercise, name: open.name, timed: open.timed, point: openMeta?.point, group: openMeta?.group ?? "" } : null);
  const onOpen = !!open && !!target && target.id === open.exercise;
  const history = target && logger ? (logger.history[target.id] ?? []).filter((x) => !x.open) : [];

  const parsedWeight = useMemo((): { kg?: number; kind?: "total" | "added" | "assisted" } => {
    const raw = weightText.trim();
    if (!raw) return {};
    const w = /^([+-])?\s*(\d+(?:[.,]\d+)?)$/.exec(raw);
    if (!w) return {};
    const kg = Number(w[2].replace(",", "."));
    if (!Number.isFinite(kg) || kg <= 0) return {};
    return { kg, kind: w[1] === "+" ? "added" : w[1] === "-" ? "assisted" : "total" };
  }, [weightText]);

  const load = useCallback(() => {
    void engine.panel(SECTION).then((got) => {
      if (got) setBlocks(got);
      setFailed(got === null);
    });
  }, []);
  useEffect(load, [load, tick, s.link]);

  // The open session sets the counts: one more set, about the size of the last ones.
  useEffect(() => {
    if (open && !picked && !changing) {
      setSets(1);
      setReps(open.suggest ?? open.sets[open.sets.length - 1] ?? 10);
    }
  }, [open?.id, open?.sets.length, picked, changing]);

  const hits = useMemo(() => (logger && query ? searchExercises(logger.library, query, 8) : []), [logger, query]);
  const wantsDiablo = vague(query, hits);

  // Words that read as a description go to Diablo once he stops typing; the newest words win,
  // and the question for older words is called off.
  const words = query.trim();
  useEffect(() => {
    if (!words || !wantsDiablo) {
      answered.current = "";
      return setAsked(null);
    }
    if (answered.current === words) return;
    setAsked({ text: words, out: null, pending: true });
    const stop = new AbortController();
    const timer = setTimeout(() => {
      void engine.resolve("exercise", words, stop.signal).then((out) => {
        if (stop.signal.aborted) return;
        answered.current = words;
        setAsked({ text: words, out, pending: false });
      });
    }, ASK_AFTER_MS);
    return () => {
      clearTimeout(timer);
      stop.abort();
    };
  }, [words, wantsDiablo]);

  const pick = (e: Picked, words?: { text: string; also: ResolvedItem[] }) => {
    const sameOpen = !!open && open.exercise === e.id;
    const next = suggestNext(logger?.history[e.id], e.timed, sameOpen ? open.sets.length : 0);
    setPicked(e);
    setFromWords(words ?? null);
    setChanging(false);
    setQuery("");
    setAsked(null);
    setError("");
    setEffort(null);
    setSets(next.sets);
    setReps(sameOpen ? (open.suggest ?? next.reps) : next.reps);
    setWeightText(next.weight);
    scroller.current?.scrollTo({ y: 0, animated: !reduce });
  };

  const pickResolved = (item: ResolvedItem, out: Resolved | null) =>
    pick(
      { id: item.id, name: item.name, timed: item.timed, point: item.point, group: item.group, known: item.known },
      out ? { text: out.text, also: [out.match, ...out.also].filter((x): x is ResolvedItem => !!x && x.id !== item.id) } : undefined,
    );

  // One tap on another reading of his words: it takes the place, and the one it replaced joins the others.
  const swapTo = (a: ResolvedItem) => {
    if (!target || !fromWords) return;
    const was: ResolvedItem = { id: target.id, name: target.name, group: target.group ?? "", timed: target.timed, known: target.known !== false, point: target.point };
    pick({ ...a }, { text: fromWords.text, also: [was, ...fromWords.also.filter((x) => x.id !== a.id)] });
  };

  const startSlot = (slot: Slot) => {
    const known = logger?.library.find((e) => e.id === slot.exercise);
    pick({ id: slot.exercise, name: slot.name, timed: slot.timed, group: slot.group, point: known?.point });
    setSets(slot.sets);
    setReps(slot.reps);
  };

  const submitSearch = () => {
    if (!wantsDiablo && hits[0]) return pick(hits[0]);
    if (asked?.out?.match) return pickResolved(asked.out.match, asked.out);
  };

  const reopenSearch = () => {
    const words = fromWords?.text ?? "";
    setPicked(null);
    setFromWords(null);
    setChanging(true);
    setQuery(words);
  };

  // Back steps out of what is open first: his answers, the search, then a pick, then the page.
  useFocusEffect(
    useCallback(() => {
      const sub = BackHandler.addEventListener("hardwareBackPress", () => {
        if (talkOpen) return setTalkOpen(false), true;
        if (query) return setQuery(""), true;
        if (picked || changing) return setPicked(null), setFromWords(null), setChanging(false), true;
        if (router.canGoBack()) return false;
        router.replace("/");
        return true;
      });
      return () => sub.remove();
    }, [talkOpen, query, picked, changing]),
  );

  const weightShown = formatWeight(parsedWeight.kg, parsedWeight.kind);

  // Where he is, for what he says to Diablo from here.
  const place: string[] = [T.where.page];
  if (target) {
    place.push(T.where.logging(target.name));
    if (fromWords) place.push(T.where.read(target.name));
    place.push(T.where.entry(sets, amount(reps, target.timed), weightShown));
    if (onOpen && open) place.push(T.where.open(open.sets.map((n) => amount(n, open.timed)).join(", ")));
    if (effort) place.push(T.where.felt(T.effort[effort].toLowerCase()));
  } else if (query.trim()) {
    place.push(T.where.finding(query.trim()));
    if (asked?.out?.match) place.push(T.where.read(asked.out.match.name));
  } else {
    place.push(T.where.overview);
    if (logger?.next[0] && !logger.plan?.rest) place.push(T.where.next(logger.next[0].name));
  }
  if (field) place.push(T.where.field(field));
  if (talkOpen) place.push(T.where.answers);
  useWhere(SECTION, place);

  const log = async () => {
    if (!target || busy) return;
    setBusy(true);
    setError("");
    const extra = { effort: effort ?? undefined, ...(target.known === false ? { group: target.group, timed: target.timed } : {}) };
    const out = await engine.act(logAct(target.id, sets, reps, parsedWeight.kg, parsedWeight.kind, extra), SECTION);
    setBusy(false);
    if ("error" in out) return setError(out.error);
    if (out.panel) setBlocks(out.panel);
    else load();
    setPicked(null);
    setFromWords(null);
    setChanging(false);
    setEffort(null);
  };

  const act = async (action: "rest" | "close") => {
    if (busy) return;
    setBusy(true);
    setError("");
    const out = await engine.act({ module: "workout", action, args: {} }, SECTION);
    setBusy(false);
    if ("error" in out) return setError(out.error);
    if (out.panel) setBlocks(out.panel);
    else load();
  };

  const keyboard = useReanimatedKeyboardAnimation();
  const pad = space(3.5);
  const inset = insets.bottom;
  const lift = useAnimatedStyle(() => ({ paddingBottom: -keyboard.height.value }));
  const bar = useAnimatedStyle(() => ({ paddingBottom: pad + inset * (1 - keyboard.progress.value) }));
  const layout = reduce ? undefined : LinearTransition.duration(motion.glide);

  const logger_ = target ? (
    <Animated.View key={`log-${target.id}`} entering={reduce ? undefined : FadeIn.duration(motion.glide)} style={{ gap: space(5) }}>
      <View style={{ gap: space(2) }}>
        <View style={{ flexDirection: "row", alignItems: "flex-start", gap: space(3) }}>
          <View style={{ flex: 1, minWidth: 0, gap: space(1) }}>
            <Text style={{ color: color.text, fontFamily: font.display, ...type.head }}>{target.name}</Text>
            {target.point ? <Text style={{ color: color.sub, fontFamily: font.body, ...type.sub }}>{target.point}</Text> : null}
          </View>
          <Chip label={T.change} onPress={() => (setPicked(null), setFromWords(null), setChanging(true))} />
        </View>
        {fromWords ? (
          <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: space(2) }}>
            {fromWords.also.slice(0, 3).map((a) => (
              <Chip key={a.id} label={a.name} dot={tint(a.group)} onPress={() => swapTo(a)} />
            ))}
            <Chip ghost label={T.somethingElse} onPress={reopenSearch} />
          </View>
        ) : null}
      </View>

      {onOpen && open ? (
        <View style={{ gap: space(2) }}>
          <Heading>{T.today}</Heading>
          <SetPills s={open} />
        </View>
      ) : history[0] ? (
        <View style={{ gap: space(2) }}>
          <Heading>{`${T.lastTime}, ${dayName(history[0].day ?? "")}`}</Heading>
          <SetPills s={history[0]} dim />
        </View>
      ) : null}

      <View style={{ gap: space(2) }}>
        <Heading>{target.timed ? T.seconds : T.reps}</Heading>
        <Count big label={target.timed ? T.seconds : T.reps} value={reps} onChange={setReps} low={1} high={1000} step={target.timed ? 5 : 1}
          onFocus={() => setField(target.timed ? T.seconds : T.reps)} onBlur={() => setField(null)} />
      </View>

      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(5) }}>
        <View style={{ flexGrow: 1, flexBasis: 160, gap: space(2) }}>
          <Heading>{T.sets}</Heading>
          <Count label={T.sets} value={sets} onChange={setSets} low={1} high={20} onFocus={() => setField(T.sets)} onBlur={() => setField(null)} />
        </View>
        <View style={{ flexGrow: 1, flexBasis: 160, gap: space(2) }}>
          <Heading>{T.weight}</Heading>
          <View style={{ flexDirection: "row", alignItems: "center", backgroundColor: color.raised, borderRadius: radius.field, paddingHorizontal: space(3.5), height: 48 }}>
            <TextInput
              value={weightText}
              onChangeText={setWeightText}
              onFocus={() => setField(T.weight)}
              onBlur={() => setField(null)}
              placeholder={T.bodyweight}
              placeholderTextColor={color.dim}
              keyboardType="numbers-and-punctuation"
              accessibilityLabel={T.weight}
              style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.medium, ...type.row, paddingVertical: 0 }}
            />
            {weightText.trim() ? <Text style={{ color: color.dim, fontFamily: font.medium, ...type.body }}>kg</Text> : null}
          </View>
        </View>
      </View>

      <View style={{ gap: space(2) }}>
        <Heading>{T.felt}</Heading>
        <View style={{ flexDirection: "row", gap: space(2) }} accessibilityRole="radiogroup">
          {(["easy", "normal", "hard"] as Effort[]).map((e) => (
            <Pressable
              key={e}
              onPress={() => setEffort(effort === e ? null : e)}
              accessibilityRole="radio"
              accessibilityState={{ checked: effort === e }}
              style={({ pressed }) => ({
                flex: 1,
                alignItems: "center",
                paddingVertical: space(2.75),
                borderRadius: radius.field,
                backgroundColor: effort === e ? color.text : pressed ? color.press : color.raised,
              })}
            >
              <Text style={{ color: effort === e ? color.bg : color.text, fontFamily: font.medium, ...type.body }}>{T.effort[e]}</Text>
            </Pressable>
          ))}
        </View>
      </View>

      <View style={{ flexDirection: "row", gap: space(3) }}>
        <Pressable
          onPress={log}
          disabled={busy}
          accessibilityRole="button"
          style={({ pressed }) => ({ flex: 1, alignItems: "center", backgroundColor: color.text, opacity: busy ? 0.5 : pressed ? 0.85 : 1, borderRadius: radius.field, paddingVertical: space(4) })}
        >
          <Text style={{ color: color.bg, fontFamily: font.heavy, ...type.row, fontVariant: ["tabular-nums"] }}>{T.log(sets, amount(reps, target.timed), weightShown)}</Text>
        </Pressable>
        {onOpen ? (
          <Pressable
            onPress={() => void act("close")}
            disabled={busy}
            accessibilityRole="button"
            style={({ pressed }) => ({ alignItems: "center", justifyContent: "center", backgroundColor: pressed ? color.press : color.raised, borderRadius: radius.field, paddingHorizontal: space(5) })}
          >
            <Text style={{ color: color.text, fontFamily: font.medium, ...type.body }}>{T.done}</Text>
          </Pressable>
        ) : null}
      </View>
    </Animated.View>
  ) : null;

  const nextUp =
    !target && !query && logger ? (
      <View style={{ gap: space(3) }}>
        <Heading>{logger.plan?.rest ? T.restDay : logger.plan?.label ? `${T.next}, ${logger.plan.label}` : T.next}</Heading>
        {logger.next[0] && !logger.plan?.rest ? (
          <Pressable
            onPress={() => startSlot(logger.next[0])}
            accessibilityRole="button"
            accessibilityLabel={`${T.start} ${logger.next[0].name}`}
            style={({ pressed }) => ({ flexDirection: "row", alignItems: "center", gap: space(4), padding: space(4), borderRadius: radius.card, backgroundColor: pressed ? color.press : color.raised })}
          >
            <View style={{ width: 4, alignSelf: "stretch", borderRadius: 2, backgroundColor: tint(logger.next[0].group) }} />
            <View style={{ flex: 1, minWidth: 0, gap: space(0.5) }}>
              <Text style={{ color: color.text, fontFamily: font.display, ...type.title }}>{logger.next[0].name}</Text>
              <Text style={{ color: color.sub, fontFamily: font.medium, ...type.body, fontVariant: ["tabular-nums"] }}>
                {`${logger.next[0].sets} × ${amount(logger.next[0].reps, logger.next[0].timed)}`}
              </Text>
            </View>
            <View style={{ backgroundColor: color.text, borderRadius: radius.control, paddingHorizontal: space(4), paddingVertical: space(2.25) }}>
              <Text style={{ color: color.bg, fontFamily: font.heavy, ...type.sub }}>{T.start}</Text>
            </View>
          </Pressable>
        ) : null}
        {logger.plan?.hurtingTendons.length ? (
          <Text style={{ color: color.attention, fontFamily: font.medium, ...type.sub }}>
            {T.protecting(logger.plan.hurtingTendons.map((h) => `${h.side} ${h.label.toLowerCase()}`).join(", "))}
          </Text>
        ) : null}
        {(logger.next.length > 1 || logger.plan) && !logger.plan?.rest ? (
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(2) }}>
            {logger.next.slice(1).map((slot) => (
              <Chip key={`${slot.at}-${slot.exercise}`} label={`${slot.name}  ${slot.sets} × ${amount(slot.reps, slot.timed)}`} dot={tint(slot.group)} onPress={() => startSlot(slot)} />
            ))}
            {logger.plan && !logger.plan.rest ? <Chip ghost label={T.takeRest} onPress={() => void act("rest")} /> : null}
          </View>
        ) : null}
      </View>
    ) : null;

  const finder =
    !target && logger ? (
      <View style={{ gap: space(3) }}>
        <TextInput
          value={query}
          onChangeText={setQuery}
          onFocus={() => setField(T.find)}
          onBlur={() => setField(null)}
          placeholder={T.find}
          placeholderTextColor={color.dim}
          autoCorrect={false}
          autoCapitalize="none"
          returnKeyType="search"
          onSubmitEditing={submitSearch}
          accessibilityLabel={T.find}
          style={{ backgroundColor: color.raised, borderRadius: radius.field, paddingHorizontal: space(4), height: 50, color: color.text, fontFamily: font.body, ...type.row }}
        />
        {query.trim() ? (
          <Animated.View layout={layout} style={{ gap: space(1) }}>
            {asked && (asked.pending || asked.out?.match) ? (
              <View style={{ gap: space(2), paddingVertical: space(2) }}>
                <Heading>{T.diabloPick}</Heading>
                {asked.pending ? (
                  <Working words={T.reading} />
                ) : asked.out?.match ? (
                  <Animated.View entering={reduce ? undefined : FadeIn.duration(motion.glide)} style={{ gap: space(2.5) }}>
                    <Pressable
                      onPress={() => pickResolved(asked.out!.match!, asked.out)}
                      accessibilityRole="button"
                      accessibilityLabel={asked.out.match.known ? asked.out.match.name : `${asked.out.match.name}, ${T.newOne}`}
                      style={({ pressed }) => ({ flexDirection: "row", alignItems: "center", gap: space(3), padding: space(4), borderRadius: radius.card, backgroundColor: pressed ? color.press : color.raised, borderWidth: 1, borderColor: color.hisLine })}
                    >
                      {/* A new exercise wears a ring: it joins his library when he logs it. */}
                      <View style={{ width: 10, height: 10, borderRadius: 5, ...(asked.out.match.known ? { backgroundColor: tint(asked.out.match.group) } : { borderWidth: 2, borderColor: tint(asked.out.match.group) }) }} />
                      <View style={{ flex: 1, minWidth: 0 }}>
                        <Text style={{ color: color.text, fontFamily: font.display, ...type.title }}>{asked.out.match.name}</Text>
                      </View>
                    </Pressable>
                    {asked.out.also.length ? (
                      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(2) }}>
                        {asked.out.also.map((a) => (
                          <Chip key={a.id} label={a.name} dot={tint(a.group)} onPress={() => pickResolved(a, asked.out)} />
                        ))}
                      </View>
                    ) : null}
                  </Animated.View>
                ) : null}
              </View>
            ) : null}
            {hits.map((e) => (
              <Pressable
                key={e.id}
                onPress={() => pick(e)}
                accessibilityRole="button"
                style={({ pressed }) => ({ flexDirection: "row", alignItems: "center", gap: space(3), paddingVertical: space(3), borderBottomWidth: 1, borderBottomColor: color.line, opacity: pressed ? 0.6 : 1 })}
              >
                <View style={{ width: 7, height: 7, borderRadius: 3.5, backgroundColor: tint(e.group) }} />
                <View style={{ flex: 1, minWidth: 0 }}>
                  <Text style={{ color: color.text, fontFamily: font.medium, ...type.body }}>{e.name}</Text>
                  {e.point ? <Text numberOfLines={1} style={{ color: color.sub, fontFamily: font.body, ...type.small }}>{e.point}</Text> : null}
                </View>
              </Pressable>
            ))}
            {!asked?.pending && !asked?.out?.match && !hits.some((h) => h.name.toLowerCase() === words.toLowerCase()) ? (
              <Pressable
                onPress={() => {
                  const trimmed = query.trim();
                  pick({ id: trimmed.toLowerCase(), name: trimmed.charAt(0).toUpperCase() + trimmed.slice(1), timed: /\b(hold|plank|hang|lean|lever)\b/i.test(trimmed), group: "", known: false });
                }}
                accessibilityRole="button"
                style={({ pressed }) => ({ paddingVertical: space(3), opacity: pressed ? 0.6 : 1 })}
              >
                <Text style={{ color: color.text, fontFamily: font.medium, ...type.body }}>{T.addAsIs(query.trim())}</Text>
              </Pressable>
            ) : null}
          </Animated.View>
        ) : (
          <View style={{ gap: space(5), paddingTop: space(2) }}>
            {logger.recent.length ? <TileRow label={T.recent} list={logger.recent} onPick={pick} /> : null}
            {logger.defaults.length ? <TileRow label={T.more} list={logger.defaults} onPick={pick} /> : null}
          </View>
        )}
      </View>
    ) : null;

  const today = logger ? (
    <View>
      <View style={{ flexDirection: "row", alignItems: "baseline", justifyContent: "space-between", gap: space(3) }}>
        <Heading>{T.today}</Heading>
        <Text style={{ color: color.sub, fontFamily: font.medium, ...type.sub, fontVariant: ["tabular-nums"] }}>{T.setsToday(logger.setsToday)}</Text>
      </View>
      {logger.today.length ? logger.today.map((x) => <TodayRow key={x.id} s={x} />) : (
        <Text style={{ color: color.sub, fontFamily: font.body, ...type.body, paddingVertical: space(3) }}>{T.nothingToday}</Text>
      )}
    </View>
  ) : null;

  return (
    <Animated.View style={[{ flex: 1, backgroundColor: color.bg }, lift]}>
      <StatusBar style={m.fill === color.attention ? "dark" : "light"} />
      <MoodBlock
        mood={{ ...m, headline: T.title }}
        label={T.state[now]}
        height={118}
        inset={insets.top}
        onBack={() => (router.canGoBack() ? router.back() : router.replace("/"))}
        backLabel={T.back}
      />
      <ScrollView ref={scroller} style={{ flex: 1 }} contentContainerStyle={{ padding: space(4), paddingBottom: space(8) }} keyboardShouldPersistTaps="handled">
        <Animated.View layout={layout} style={{ gap: space(8) }}>
          {failed && !logger ? <Text style={{ color: color.attention, fontFamily: font.body, ...type.body }}>{T.offline}</Text> : null}
          {logger_ ?? (
            <>
              {nextUp}
              {finder}
            </>
          )}
          {error ? <Text style={{ color: color.attention, fontFamily: font.body, ...type.body }}>{error}</Text> : null}
          {today}
          {bars ? <SetsChart bars={bars} /> : null}
        </Animated.View>
      </ScrollView>
      {split ? (
        <View style={{ height: insets.bottom }} />
      ) : (
        <Animated.View style={[{ paddingHorizontal: space(3.5), paddingTop: space(2), gap: space(2) }, bar]}>
          <RoomTalk section={SECTION} open={talkOpen} seeing={focused} onOpen={() => setTalkOpen(true)} onClose={() => setTalkOpen(false)} />
          <Composer section={SECTION} placeholder={T.talk} />
        </Animated.View>
      )}
    </Animated.View>
  );
}
