import { router, useFocusEffect, useIsFocused } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { type ComponentRef, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { BackHandler, Platform, Pressable, ScrollView, Text, TextInput, View } from "react-native";
import Animated, { FadeIn, LinearTransition, useReducedMotion } from "react-native-reanimated";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import type { Block, Resolved, ResolvedItem } from "../src/engine/wire";
import { useSplit } from "../src/layout";
import { MoodBlock } from "../src/MoodBlock";
import { color, font, motion, radius, space, state, type, type State } from "../src/tokens";
import { poseOf } from "../src/poses";
import { S } from "../src/strings";
import { Working } from "../src/ui/Bubble";
import { Composer } from "../src/ui/Composer";
import { MenuLayer, useDock } from "../src/ui/Dock";
import { SpanSwitch, Stepper, Strip } from "../src/ui/Charts";
import { ExerciseIcon } from "../src/ui/ExerciseIcon";
import { RoomTalk } from "../src/ui/RoomTalk";
import { groupInk, TrainingHistory, windowOf } from "../src/ui/WorkoutCharts";
import { useAgent } from "../src/useAgent";
import { engine, useEngine } from "../src/useEngine";
import { useDoing, useMood } from "../src/useMood";
import { recall, remember, useRoom } from "../src/useRoom";
import { localDay, useHeld, useLogDay, usePeriod, type View as PeriodView } from "../src/usePeriod";
import { useWhere } from "../src/where";
import {
  amount,
  clamp,
  type Effort,
  type Exercise,
  formatWeight,
  logAct,
  loggerOn,
  readLogger,
  searchExercises,
  type Session,
  vague,
  type Slot,
  suggestNext,
} from "../src/workout";
import { readWorkoutHistory } from "../src/workoutdays";

const SECTION = "workout";
const tint = groupInk;
/** The training day rolls over at this hour, as on the hub. */
const DAY_ROLL = 7;
/** Two columns from here: the logger beside the history. */
const WIDE = 760;
const MAX = 1080;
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

async function readHistory(view: PeriodView) {
  const { since, until } = windowOf(view, localDay(DAY_ROLL));
  return readWorkoutHistory(remember("workout", view, await engine.workoutDays(since, until)));
}

const lastHistory = recall("workout", readWorkoutHistory);

function Heading({ children }: { children: string }) {
  return <Text style={{ color: color.dim, fontFamily: font.medium, ...type.small }}>{children}</Text>;
}

function Chip({ label, onPress, ghost }: { label: string; onPress: () => void; ghost?: boolean }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      style={({ pressed }) => ({
        flexDirection: "row",
        alignItems: "center",
        gap: space(2),
        backgroundColor: pressed ? color.press : ghost ? "transparent" : color.raised,
        borderWidth: ghost ? 1 : 0,
        borderColor: color.line,
        borderRadius: radius.control,
        paddingHorizontal: space(3.5),
        paddingVertical: space(2.25),
      })}
    >
      <Text style={{ color: color.text, fontFamily: font.medium, ...type.sub }}>{label}</Text>
    </Pressable>
  );
}

const TILE = 92;

/** One exercise to pick: its figure on a badge in its group's colour, the name under it and what is planned. */
function Tile({ e, under, onPress }: { e: Exercise; under?: string; onPress: () => void }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={e.name}
      style={({ pressed }) => ({ width: TILE, alignItems: "center", gap: space(2), opacity: pressed ? 0.6 : 1 })}
    >
      <ExerciseIcon pose={poseOf(e)} fill={tint(e.group)} />
      <Text numberOfLines={under ? 3 : 2} style={{ color: color.text, fontFamily: font.medium, ...type.small, textAlign: "center" }}>
        {e.name}
        {under ? <Text style={{ color: color.sub, fontFamily: font.regular }}>{`\n${under}`}</Text> : null}
      </Text>
    </Pressable>
  );
}

/** A labelled row of tiles that scrolls sideways, edge to edge. */
function TileRow({ label, list, onPick }: { label: string; list: Exercise[]; onPick: (e: Exercise) => void }) {
  return (
    <View style={{ gap: space(3) }}>
      <Heading>{label}</Heading>
      <Strip>
        {list.map((e) => (
          <Tile key={e.id} e={e} onPress={() => onPick(e)} />
        ))}
      </Strip>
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
  const s = useEngine(({ link }) => ({ link }));
  const now = useDoing();
  const m = useMood();
  const tick = useEngine((x) => x.panelTick[SECTION] ?? 0);

  const [blocks, keepBlocks] = useRoom<Block[]>(`panel:${SECTION}`, (raw: Block[]) => raw);
  /** The training day the panel was last answered on, so yesterday's sets never stand under Today. */
  const [answeredOn, setAnsweredOn] = useState("");
  const setBlocks = useCallback((got: Block[]) => (keepBlocks(got), setAnsweredOn(localDay(DAY_ROLL))), []);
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

  const known = useLogDay(DAY_ROLL);
  const read = useMemo(() => readLogger(blocks), [blocks]);
  const logger = read && loggerOn(read, known.today, answeredOn === localDay(DAY_ROLL));
  const period = usePeriod("week", known.today, known.first);
  const held = useHeld({ span: period.span, day: period.day }, readHistory, `${tick}/${s.link}`, (view) => lastHistory(view, known.today));
  const past = held.data;
  useEffect(() => {
    if (held.fresh) known.hear(held.fresh);
  }, [held.fresh]);
  const [width, setWidth] = useState(0);
  const wide = width >= WIDE;
  /** Where the history starts on the page, so opening a day from a chart further down shows it. */
  const historyAt = useRef(0);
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

  const toHistory = () => scroller.current?.scrollTo({ y: historyAt.current, animated: !reduce });
  const openDay = (day: string) => (period.open(day), toHistory());
  const openWeek = (day: string) => (period.openWeek(day), toHistory());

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

  const { undo } = period;
  const leave = () => {
    if (undo()) return;
    if (router.canGoBack()) router.back();
    else router.replace("/");
  };

  // Back steps out of what is open first: his answers, the search, a pick, a day opened from a chart, then the page.
  useFocusEffect(
    useCallback(() => {
      if (Platform.OS === "web") return;
      const sub = BackHandler.addEventListener("hardwareBackPress", () => {
        if (talkOpen) return setTalkOpen(false), true;
        if (query) return setQuery(""), true;
        if (picked || changing) return setPicked(null), setFromWords(null), setChanging(false), true;
        if (undo()) return true;
        if (router.canGoBack()) return false;
        router.replace("/");
        return true;
      });
      return () => sub.remove();
    }, [talkOpen, query, picked, changing, undo]),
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
    void held.reload();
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

  const dock = useDock(space(3.5));
  const agent = useAgent();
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
          <Strip>
            {fromWords.also.slice(0, 3).map((a) => (
              <Tile key={a.id} e={a} onPress={() => swapTo(a)} />
            ))}
            <View style={{ justifyContent: "center", paddingLeft: space(1) }}>
              <Chip ghost label={T.somethingElse} onPress={reopenSearch} />
            </View>
          </Strip>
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
          <>
            {logger.next.length > 1 ? (
              <Strip>
                {logger.next.slice(1).map((slot) => (
                  <Tile key={`${slot.at}-${slot.exercise}`} e={{ id: slot.exercise, name: slot.name, group: slot.group, timed: slot.timed }} under={`${slot.sets} × ${amount(slot.reps, slot.timed)}`} onPress={() => startSlot(slot)} />
                ))}
              </Strip>
            ) : null}
            {logger.plan && !logger.plan.rest ? (
              <View style={{ flexDirection: "row" }}>
                <Chip ghost label={T.takeRest} onPress={() => void act("rest")} />
              </View>
            ) : null}
          </>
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
                      <Strip>
                        {asked.out.also.map((a) => (
                          <Tile key={a.id} e={a} onPress={() => pickResolved(a, asked.out)} />
                        ))}
                      </Strip>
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
    <Animated.View style={[{ flex: 1, backgroundColor: color.bg }, dock.lift]}>
      <MenuLayer dock={dock} side={space(3.5)}>
      <StatusBar style={m.fill === color.attention ? "dark" : "light"} />
      <MoodBlock
        mood={{ ...m, headline: T.title }}
        label={T.state[now]}
        height={118}
        inset={insets.top}
        onBack={leave}
        backLabel={T.back}
      />
      <ScrollView ref={scroller} style={{ flex: 1 }} onLayout={(e) => setWidth(e.nativeEvent.layout.width)} contentContainerStyle={{ padding: space(4), paddingBottom: space(8), width: "100%", maxWidth: MAX, alignSelf: "center" }} keyboardShouldPersistTaps="handled">
        <View style={{ flexDirection: wide ? "row" : "column", gap: space(8) }}>
          <Animated.View layout={layout} style={{ ...(wide ? { flex: 1 } : null), minWidth: 0, gap: space(8) }}>
            {failed && !logger && s.link !== "starting" ? <Text style={{ color: color.attention, fontFamily: font.body, ...type.body }}>{T.offline}</Text> : null}
            {logger_ ?? (
              <>
                {nextUp}
                {finder}
              </>
            )}
            {error ? <Text style={{ color: color.attention, fontFamily: font.body, ...type.body }}>{error}</Text> : null}
            {today}
          </Animated.View>
          <View onLayout={(e) => (historyAt.current = e.nativeEvent.layout.y)} style={{ ...(wide ? { flex: 1 } : null), minWidth: 0 }}>
            <SpanSwitch span={period.span} onChange={period.choose} />
            <Stepper title={period.title} span={period.span} onBack={period.back} onNext={period.next} />
            {held.failed && logger ? (
              <Pressable onPress={() => void held.reload()} accessibilityRole="button" style={{ minHeight: 48, justifyContent: "center" }}>
                <Text style={{ color: color.attention, fontFamily: font.body, ...type.body }}>{T.offline}</Text>
              </Pressable>
            ) : null}
            <View style={{ opacity: held.stale ? 0.5 : 1 }}>{past ? <TrainingHistory history={past} view={held.view} onDay={openDay} onWeek={openWeek} /> : null}</View>
          </View>
        </View>
      </ScrollView>
      {split ? (
        <View style={{ height: insets.bottom }} />
      ) : (
        <Animated.View style={[{ paddingHorizontal: space(3.5), paddingTop: space(2), gap: space(2) }, dock.bar]}>
          <RoomTalk section={SECTION} open={talkOpen} seeing={focused} onOpen={() => setTalkOpen(true)} onClose={() => setTalkOpen(false)} />
          <Composer section={SECTION} placeholder={agent ? S.talkTo(S.persona.name[agent]) : T.talk} />
        </Animated.View>
      )}
      </MenuLayer>
    </Animated.View>
  );
}
