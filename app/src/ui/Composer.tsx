import { router, usePathname } from "expo-router";
import { type ComponentRef, useEffect, useLayoutEffect, useRef, useState } from "react";
import { ActivityIndicator, BackHandler, PermissionsAndroid, Platform, Pressable, Switch, Text, TextInput, type TextInputKeyPressEvent, useWindowDimensions, View } from "react-native";
import { ScrollView } from "react-native-gesture-handler";
import Animated, { cancelAnimation, Easing, FadeIn, useAnimatedStyle, useReducedMotion, useSharedValue, withRepeat, withTiming, ZoomIn, ZoomOut } from "react-native-reanimated";

import { assist } from "../../modules/diablo-assist";
import { above, compactRoom, MEASURED, tallest } from "../composer";
import { PER_MESSAGE, sendable, type Tile } from "../drafts";
import { MAIN } from "../engine/engine";
import { type Persona, PERSONAS, reveal } from "../persona";
import { pickFiles, pickPhotos, takePhoto } from "../pick";
import { S } from "../strings";
import { color, font, radius, space, speaker, state, type } from "../tokens";
import { pickAgent, useAgent } from "../useAgent";
import { setReadAloud, useReadAloud, useReading } from "../useAloud";
import { drafts, useDraft } from "../useDraft";
import { engine } from "../useEngine";
import { where } from "../where";
import { Menu } from "./Dock";
import { Attaching } from "./Files";
import { ArrowUp, Camera, Chevron, Folder, MicLine, Picture, Plus, Speaker, Stop, Wave } from "./Icon";
import { Quote } from "./Quote";

const ROUND = 40;
const INSET = 6;
const DOT = 14;
const DOT_W = 34;
const LINE = type.chat.lineHeight;
const GAP = space(1);
/** The plus is drawn this far inside its button, so text at full width starts under it. */
const EDGE = space(3);
const PAD = space(1.5);
const SWITCH_MS = 170;
/** How far the text moves when it goes above the controls: up by their row, and back to the pill's edge. */
const RISE = ROUND + GAP;
const ASIDE = ROUND + GAP + PAD - EDGE;
/** The compact field runs this far past what shows of it, so the phone cannot wrap a line in the moment before it moves up. */
const SPILL = 240;
const MENU_W = assist.available ? 296 : 232;
const AGENT_W = 184;
const MENU_ROW = 52;
const SAID_MS = 4000;
/** A tap meant to stop a reply that ended just before it does not turn reading off. */
const ENDED_MS = 800;

const WEB = Platform.OS === "web";
/** In a browser on a computer, Enter sends and Shift+Enter makes a new line. On a phone's keyboard Enter is a new line. */
const ENTER_SENDS = WEB && typeof window !== "undefined" && !window.matchMedia?.("(pointer: coarse)").matches;

const AGENTS: (Persona | null)[] = [...PERSONAS, null];
const agentName = (who: Persona | null) => (who ? S.persona.name[who] : S.agent.auto);

function AgentDot({ who }: { who: Persona | null }) {
  return <View style={{ width: DOT, height: DOT, borderRadius: DOT / 2, borderWidth: 1.8, borderColor: who ? speaker[who] : color.sub, backgroundColor: who ? speaker[who] : "transparent" }} />;
}

type Dictation = "listening" | "thinking" | null;

const joined = (before: string, added: string) => (!before ? added : /\s$/.test(before) ? before + added : `${before} ${added}`);

async function micReady(): Promise<boolean> {
  if (Platform.OS !== "android") return false;
  if (assist.status().mic) return true;
  return (await PermissionsAndroid.request(PermissionsAndroid.PERMISSIONS.RECORD_AUDIO)) === "granted";
}

/** A ring that breathes out of the mic while he is heard. */
function Breath() {
  const reduce = useReducedMotion();
  const t = useSharedValue(0);
  useEffect(() => {
    if (reduce) return;
    t.value = withRepeat(withTiming(1, { duration: 1200, easing: Easing.out(Easing.quad) }), -1, false);
    return () => cancelAnimation(t);
  }, [reduce, t]);
  const ring = useAnimatedStyle(() => ({ opacity: 0.45 * (1 - t.value), transform: [{ scale: 1 + 0.45 * t.value }] }));
  return <Animated.View pointerEvents="none" style={[{ position: "absolute", width: ROUND, height: ROUND, borderRadius: ROUND / 2, backgroundColor: state.listening }, ring]} />;
}

/** What he attached, in one row that shows the newest, or the first one that keeps the message from going. */
function Tiles({ section, tiles }: { section: string; tiles: Tile[] }) {
  const row = useRef<ComponentRef<typeof ScrollView>>(null);
  const at = useRef<Record<string, number>>({});
  const held = useRef(0);
  const stuck = tiles.find((t) => t.state === "failed" || t.state === "big" || t.state === "empty")?.key ?? null;
  const show = () => {
    if (stuck) row.current?.scrollTo({ x: at.current[stuck] ?? 0 });
    else if (tiles.length > held.current) row.current?.scrollToEnd({ animated: false });
    held.current = tiles.length;
  };
  useEffect(() => {
    if (stuck) show();
  }, [stuck]);
  return (
    <ScrollView
      ref={row}
      horizontal={!WEB}
      onContentSizeChange={WEB ? undefined : show}
      keyboardShouldPersistTaps="always"
      showsHorizontalScrollIndicator={false}
      style={{ flexGrow: 0, marginHorizontal: space(1.5) }}
      contentContainerStyle={{ flexDirection: "row", flexWrap: WEB ? "wrap" : "nowrap", gap: GAP, paddingTop: space(1) }}
    >
      {tiles.map((t) => (
        <View key={t.key} onLayout={(e) => void (at.current[t.key] = e.nativeEvent.layout.x)}>
          <Attaching t={t} onRemove={() => drafts.remove(section, t.key)} onAgain={() => drafts.again(section, t.key)} />
        </View>
      ))}
    </ScrollView>
  );
}

/**
 * Where he writes, in one pill: the plus that takes a picture or attaches photos and files, the field, the dot that says who answers, the mic that writes what he says into it, and one round button that opens voice
 * while there is nothing to send and sends once there is. While replies are read aloud a speaker
 * stands beside the mic: it turns that off, and stops the one being read. One line shares the row with the
 * buttons; the moment it would wrap it moves above them at full width and the dot gains its name
 * (src/composer.ts). Only margins change then, never the tree, so the field keeps its focus, its cursor and
 * the word the keyboard is still composing. What he has not sent yet belongs to the
 * conversation, not to this field.
 */
export function Composer({ section = MAIN, placeholder, onSent }: { section?: string; placeholder: string; onSent?: () => void }) {
  const input = useRef<ComponentRef<typeof TextInput>>(null);
  const draft = useDraft(section);
  const [focused, setFocused] = useState(false);
  const [width, setWidth] = useState(0);
  const [menu, setMenu] = useState<"attach" | "agent" | null>(null);
  const [tall, setTall] = useState(ROUND + 2 * INSET);
  const [oneLine, setOneLine] = useState(0);
  const window = useWindowDimensions();
  const agent = useAgent();
  const [dictation, setDictation] = useState<Dictation>(null);
  const [heard, setHeard] = useState("");
  const [said, setSaid] = useState<string | null>(null);
  // This field asked for the words, and the native side has said it is listening for them.
  const mine = useRef(false);
  const begun = useRef(false);
  const ready = sendable(draft);
  const empty = !draft.text.trim() && !draft.tiles.length;
  // Voice only while there is nothing to send; a file still being copied keeps Send, just not yet.
  const voice = assist.available && empty && !dictation;
  const mic = assist.talk.canDictate;
  const aloud = useReadAloud() && assist.available;
  const reading = useReading();
  const ended = useRef(0);
  useEffect(() => {
    if (!reading) return;
    return () => {
      ended.current = Date.now();
    };
  }, [reading]);

  // The home stays mounted under the page opened over it, and must not take that page's back.
  const path = usePathname();
  useEffect(() => setMenu(null), [path]);
  const home = useRef(path);
  const here = path === home.current;

  // A reply just started: the field takes the keyboard so he can write it at once.
  const replying = draft.reply?.id ?? null;
  // Only when it starts, not each time the page opens on one already waiting. A beat later, so the
  // menu the reply came from has let go of the touch first.
  const wasReplying = useRef(replying);
  useEffect(() => {
    const started = replying != null && replying !== wasReplying.current;
    wasReplying.current = replying;
    if (!started || !here) return;
    const timer = setTimeout(() => input.current?.focus(), 300);
    return () => clearTimeout(timer);
  }, [replying]);

  // Back takes the reply away before it leaves the page.
  useEffect(() => {
    if (replying == null || !here || Platform.OS === "web") return;
    const sub = BackHandler.addEventListener("hardwareBackPress", () => {
      drafts.replyTo(section, null);
      return true;
    });
    return () => sub.remove();
  }, [replying, here, section]);

  // His words show in the field while he says them, and land in the draft once heard in full.
  useEffect(() => {
    if (!mic) return;
    const talk = assist.talk.watch((now) => {
      if (!mine.current) return;
      if (!now.dictating) {
        if (!begun.current) return;
        mine.current = false;
        begun.current = false;
        setDictation(null);
        setHeard("");
        return;
      }
      begun.current = true;
      setDictation(now.phase === "listening" ? "listening" : "thinking");
      setHeard(now.heard);
    });
    const done = assist.talk.dictated((text, why) => {
      if (!mine.current) return;
      mine.current = false;
      begun.current = false;
      setDictation(null);
      setHeard("");
      if (text) drafts.write(section, joined(drafts.get(section).text, text));
      else if (why) setSaid(why);
    });
    return () => {
      talk.remove();
      done.remove();
    };
  }, [mic, section]);

  // Leaving the page while he dictates stops the mic: nothing is left listening for a field that is gone.
  useEffect(
    () => () => {
      if (mine.current) assist.talk.stopDictating();
    },
    [],
  );

  useEffect(() => {
    if (!said) return;
    const timer = setTimeout(() => setSaid(null), SAID_MS);
    return () => clearTimeout(timer);
  }, [said]);

  const shown = dictation && heard ? joined(draft.text, heard) : draft.text;
  const line = LINE * window.fontScale;
  const padV = Math.max(space(1), (ROUND - line) / 2);
  // A browser draws scrolled text through the padding, which would show a cut line there: it gets a margin.
  const inner = WEB ? 0 : padV;
  const most = tallest(window.height, line, inner);
  const controls = [...(aloud ? [ROUND] : []), DOT_W, ...(mic ? [ROUND] : []), ROUND];
  const room = compactRoom(width - 2 * INSET, ROUND, controls, GAP, PAD);
  const was = useRef(false);
  was.current = above(was.current, shown, oneLine, room);
  const up = was.current;

  // The pill stands on its bottom edge, so the buttons never move. The switch lands with the text and the
  // pill's top still drawn where they were, in the same commit, and `lift` then eases them to where they belong.
  const reduce = useReducedMotion();
  const lift = useSharedValue(up ? 1 : 0);
  useLayoutEffect(() => {
    lift.value = reduce ? (up ? 1 : 0) : withTiming(up ? 1 : 0, { duration: SWITCH_MS, easing: Easing.out(Easing.cubic) });
  }, [up, reduce, lift]);
  const slide = useAnimatedStyle(() => ({ transform: [{ translateX: -lift.value * ASIDE }, { translateY: -lift.value * RISE }] }));
  const ride = useAnimatedStyle(() => ({ transform: [{ translateY: -lift.value * RISE }] }));
  const grow = useAnimatedStyle(() => ({ top: -lift.value * RISE }));

  // A browser's text area keeps its height; let it follow the text the way the phone's does.
  useLayoutEffect(() => {
    if (!WEB) return;
    const el = input.current as unknown as HTMLTextAreaElement | null;
    if (!el?.style) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(most, el.scrollHeight + el.offsetHeight - el.clientHeight)}px`;
  }, [shown, width, up, most]);

  const send = () => {
    const out = drafts.take(section);
    if (!out) return;
    setMenu(null);
    reveal(agent);
    void engine.send(out.text, section, undefined, out.files, where.get(section), out.reply ?? undefined, agent);
    onSent?.();
    if (ENTER_SENDS) input.current?.focus();
  };

  const onKeyPress = (e: TextInputKeyPressEvent) => {
    const key = e.nativeEvent as unknown as KeyboardEvent;
    if (key.key !== "Enter" || key.shiftKey || key.isComposing || key.keyCode === 229) return;
    e.preventDefault();
    send();
  };

  const shoot = async () => {
    setMenu(null);
    if (drafts.get(section).tiles.length >= PER_MESSAGE) return setSaid(S.attach.tooMany);
    await drafts.picking(section);
    const out = await takePhoto();
    void drafts.picking(null);
    if (out === "refused") setSaid(S.attach.cameraRefused);
    else if (out === "failed") setSaid(S.attach.cameraFailed);
    else if (out) drafts.attach(section, [out]);
  };

  const pick = async (from: "photos" | "files") => {
    setMenu(null);
    const room = Math.max(1, PER_MESSAGE - drafts.get(section).tiles.length);
    await drafts.picking(section);
    const picked = await (from === "photos" ? pickPhotos(room) : pickFiles()).catch(() => []);
    void drafts.picking(null);
    if (picked.length) drafts.attach(section, picked);
  };

  const close = () => setMenu(null);

  // The browser has one picker for both; on the phone the plus opens its menu over the pill.
  const plus = () => {
    if (Platform.OS === "web") {
      close();
      return void pick("files");
    }
    setMenu(menu === "attach" ? null : "attach");
  };

  const choose = (who: Persona | null) => {
    close();
    pickAgent(who);
  };

  const dictate = async () => {
    if (dictation === "listening") return assist.talk.finish();
    if (dictation) return;
    if (!(await micReady())) return setSaid(S.voice.mic);
    mine.current = true;
    begun.current = false;
    setDictation("listening");
    assist.talk.dictate();
  };

  const hush = () => {
    if (reading) assist.aloud.stop();
    else if (Date.now() - ended.current > ENDED_MS) setReadAloud(false);
  };

  const toggleAloud = () => {
    setMenu(null);
    setReadAloud(!aloud);
  };

  const round = { width: ROUND, height: ROUND, borderRadius: ROUND / 2, alignItems: "center", justifyContent: "center" } as const;
  const row = { height: MENU_ROW, flexDirection: "row", alignItems: "center", gap: space(4), paddingHorizontal: space(5) } as const;
  const options = [
    { key: "camera", label: S.attach.camera, icon: <Camera ink={color.sub} line={1.8} />, run: () => void shoot() },
    { key: "photos", label: S.attach.photos, icon: <Picture ink={color.sub} />, run: () => void pick("photos") },
    { key: "files", label: S.attach.files, icon: <Folder ink={color.sub} />, run: () => void pick("files") },
  ];

  return (
    <View onLayout={(e) => setWidth(e.nativeEvent.layout.width)} style={{ gap: space(2) }}>
      {draft.over || said ? (
        <Text style={{ color: color.attention, fontFamily: font.body, ...type.sub, paddingHorizontal: space(4) }}>{said ?? S.attach.tooMany}</Text>
      ) : null}
      <View
        onLayout={(e) => setTall(e.nativeEvent.layout.height)}
        style={{ padding: INSET, gap: GAP }}
      >
        <View collapsable={false} pointerEvents="none" style={{ position: "absolute", left: 0, right: 0, top: up ? RISE : 0, bottom: 0 }}>
          <Animated.View
            style={[
              { position: "absolute", left: 0, right: 0, top: 0, bottom: 0, backgroundColor: color.raised, borderRadius: radius.composer, borderWidth: 1, borderColor: focused || dictation ? color.hisLine : color.line },
              grow,
            ]}
          />
        </View>
        {draft.reply || draft.tiles.length ? (
          <View collapsable={false} style={{ transform: [{ translateY: up ? RISE : 0 }] }}>
            <Animated.View style={[{ gap: GAP }, ride]}>
              {draft.reply ? (
                <View style={{ paddingHorizontal: space(1.5) }}>
                  <Quote link={draft.reply} ink={color.text} onClose={() => drafts.replyTo(section, null)} />
                </View>
              ) : null}
              {draft.tiles.length ? <Tiles section={section} tiles={draft.tiles} /> : null}
            </Animated.View>
          </View>
        ) : null}
        <View>
          <View
            // Kept as a real view in both forms: made and dropped with the switch, it would take the field's focus along.
            collapsable={false}
            style={
              up
                ? { marginBottom: RISE, transform: [{ translateX: ASIDE }, { translateY: RISE }] }
                : { marginLeft: ROUND + GAP, marginRight: controls.reduce((sum, w) => sum + w + GAP, 0) }
            }
          >
            <Animated.View style={[{ overflow: "hidden" }, slide]}>
              <TextInput
                ref={input}
                value={shown}
                editable={!dictation}
                onChangeText={(text) => drafts.write(section, text)}
                onKeyPress={ENTER_SENDS ? onKeyPress : undefined}
                onFocus={() => setFocused(true)}
                onBlur={() => setFocused(false)}
                placeholder={placeholder}
                placeholderTextColor={color.dim}
                accessibilityLabel={placeholder}
                multiline
                rows={WEB ? 1 : undefined}
                style={{
                  marginRight: up || !shown ? 0 : -SPILL,
                  minHeight: ROUND - 2 * (padV - inner),
                  maxHeight: most,
                  ...(WEB ? ({ outlineStyle: "none", colorScheme: "dark", scrollbarWidth: "thin" } as object) : null),
                  paddingHorizontal: up ? EDGE : PAD,
                  paddingVertical: inner,
                  marginVertical: padV - inner,
                  textAlignVertical: "center",
                  color: dictation && heard ? color.sub : color.text,
                  fontFamily: font.body,
                  ...type.chat,
                }}
              />
            </Animated.View>
          </View>
          <Pressable
            onPress={plus}
            accessibilityRole="button"
            accessibilityLabel={S.attach.attach}
            accessibilityState={{ expanded: menu === "attach" }}
            hitSlop={space(1)}
            style={({ pressed }) => ({ ...round, position: "absolute", left: 0, bottom: 0, opacity: pressed ? 0.5 : 1, transform: [{ rotate: menu === "attach" ? "45deg" : "0deg" }] })}
          >
            <Plus ink={color.text} size={16} />
          </Pressable>
          <View style={{ position: "absolute", right: 0, bottom: 0, flexDirection: "row", alignItems: "center", gap: GAP }}>
            {aloud ? (
              <Animated.View key="aloud" entering={ZoomIn.duration(160)} exiting={ZoomOut.duration(120)}>
                <Pressable
                  onPress={hush}
                  accessibilityRole="button"
                  accessibilityLabel={reading ? S.aloud.stop : S.aloud.off}
                  hitSlop={space(1)}
                  style={({ pressed }) => ({ ...round, backgroundColor: reading ? state.speaking : pressed ? color.hisLine : color.press })}
                >
                  {reading ? <Stop ink={color.bg} /> : <Speaker ink={state.speaking} />}
                </Pressable>
              </Animated.View>
            ) : null}
            <Pressable
              onPress={() => setMenu(menu === "agent" ? null : "agent")}
              accessibilityRole="button"
              accessibilityLabel={S.agent.who(agentName(agent))}
              accessibilityState={{ expanded: menu === "agent" }}
              hitSlop={space(1)}
              style={({ pressed }) => ({ minWidth: DOT_W, height: ROUND, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: space(2), paddingHorizontal: up ? space(2) : 0, opacity: pressed ? 0.5 : 1 })}
            >
              <AgentDot who={agent} />
              {up ? (
                <Animated.View entering={reduce ? undefined : FadeIn.delay(SWITCH_MS / 2).duration(SWITCH_MS)} style={{ flexDirection: "row", alignItems: "center", gap: space(2) }}>
                  <Text numberOfLines={1} style={{ color: color.text, fontFamily: font.medium, ...type.body }}>
                    {agentName(agent)}
                  </Text>
                  <View style={{ transform: [{ rotate: "90deg" }] }}>
                    <Chevron ink={color.dim} />
                  </View>
                </Animated.View>
              ) : null}
            </Pressable>
            {mic ? (
              <Pressable
                onPress={() => void dictate()}
                accessibilityRole="button"
                accessibilityLabel={dictation ? S.voice.dictateStop : S.voice.dictate}
                accessibilityState={{ busy: dictation === "thinking" }}
                hitSlop={space(1)}
                style={({ pressed }) => ({ ...round, backgroundColor: dictation === "listening" ? state.listening : "transparent", opacity: pressed ? 0.5 : 1 })}
              >
                {dictation === "listening" ? <Breath /> : null}
                {dictation === "thinking" ? <ActivityIndicator size="small" color={state.listening} /> : dictation === "listening" ? <Stop ink={color.bg} /> : <MicLine ink={color.sub} />}
              </Pressable>
            ) : null}
            {voice ? (
              <Animated.View key="voice" entering={ZoomIn.duration(160)} exiting={ZoomOut.duration(120)}>
                <Pressable
                  onPress={() => router.push("/voice")}
                  accessibilityRole="button"
                  accessibilityLabel={S.voice.open}
                  hitSlop={space(1)}
                  style={({ pressed }) => ({ ...round, backgroundColor: color.text, opacity: pressed ? 0.8 : 1 })}
                >
                  <Wave ink={color.bg} />
                </Pressable>
              </Animated.View>
            ) : (
              <Animated.View key="send" entering={ZoomIn.duration(160)} exiting={ZoomOut.duration(120)}>
                <Pressable
                  onPress={send}
                  disabled={!ready}
                  accessibilityRole="button"
                  accessibilityLabel={S.ask.send}
                  accessibilityState={{ disabled: !ready }}
                  hitSlop={space(1)}
                  style={({ pressed }) => ({ ...round, backgroundColor: ready ? color.text : color.press, opacity: pressed ? 0.8 : 1 })}
                >
                  <ArrowUp ink={ready ? color.bg : color.dim} />
                </Pressable>
              </Animated.View>
            )}
          </View>
        </View>
      </View>
      <View pointerEvents="none" aria-hidden importantForAccessibility="no-hide-descendants" style={{ position: "absolute", left: 0, top: 0, width: 1, height: 1, overflow: "hidden", opacity: 0 }}>
        <View style={{ width: 8 * MEASURED * 4, alignItems: "flex-start" }}>
          <Text numberOfLines={1} onLayout={(e) => setOneLine(e.nativeEvent.layout.width)} style={{ ...(WEB ? ({ whiteSpace: "pre" } as object) : null), fontFamily: font.body, ...type.chat }}>
            {shown.slice(0, MEASURED).replace(/\n/g, " ")}
          </Text>
        </View>
      </View>
      {menu === "attach" ? (
        <Menu side="left" width={MENU_W} pill={tall} onClose={close}>
          {options.map((o) => (
            <Pressable key={o.key} onPress={o.run} accessibilityRole="menuitem" style={({ pressed }) => ({ ...row, backgroundColor: pressed ? color.press : "transparent" })}>
              {o.icon}
              <Text style={{ color: color.text, fontFamily: font.body, ...type.row }}>{o.label}</Text>
            </Pressable>
          ))}
          {assist.available ? (
            <Pressable
              onPress={toggleAloud}
              accessibilityRole="switch"
              accessibilityState={{ checked: aloud }}
              accessibilityLabel={S.aloud.title}
              style={({ pressed }) => ({ ...row, backgroundColor: pressed ? color.press : "transparent" })}
            >
              <Speaker ink={color.sub} />
              <Text style={{ flex: 1, color: color.text, fontFamily: font.body, ...type.row }}>{S.aloud.title}</Text>
              <View pointerEvents="none" importantForAccessibility="no-hide-descendants">
                <Switch value={aloud} trackColor={{ false: color.press, true: state.listening }} thumbColor={aloud ? color.text : color.sub} />
              </View>
            </Pressable>
          ) : null}
        </Menu>
      ) : menu === "agent" ? (
        <Menu side="right" width={AGENT_W} pill={tall} onClose={close}>
          {AGENTS.map((who) => (
            <Pressable
              key={who ?? "auto"}
              onPress={() => choose(who)}
              accessibilityRole="radio"
              aria-checked={agent === who}
              style={({ pressed }) => ({ ...row, backgroundColor: pressed || agent === who ? color.press : "transparent" })}
            >
              <AgentDot who={who} />
              <Text style={{ color: color.text, fontFamily: font.body, ...type.row }}>{agentName(who)}</Text>
            </Pressable>
          ))}
        </Menu>
      ) : null}
    </View>
  );
}
