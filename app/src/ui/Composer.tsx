import { router, usePathname } from "expo-router";
import { type ComponentRef, useEffect, useLayoutEffect, useRef, useState } from "react";
import { ActivityIndicator, BackHandler, Keyboard, Modal, PermissionsAndroid, Platform, Pressable, Switch, Text, TextInput, type TextInputKeyPressEvent, useWindowDimensions, View } from "react-native";
import Animated, { cancelAnimation, Easing, FadeOut, Keyframe, useAnimatedStyle, useReducedMotion, useSharedValue, withRepeat, withTiming, ZoomIn, ZoomOut } from "react-native-reanimated";

import { assist } from "../../modules/diablo-assist";
import { PER_MESSAGE, sendable } from "../drafts";
import { MAIN } from "../engine/engine";
import { pickFiles, pickPhotos } from "../pick";
import { S } from "../strings";
import { color, font, radius, space, state, type } from "../tokens";
import { setReadAloud, useReadAloud, useReading } from "../useAloud";
import { drafts, useDraft } from "../useDraft";
import { engine } from "../useEngine";
import { where } from "../where";
import { Attaching } from "./Files";
import { ArrowUp, Folder, Mic, Picture, Plus, Speaker, Stop, Wave } from "./Icon";
import { Quote } from "./Quote";

const ROUND = 40;
const INSET = 6;
const LINE = type.chat.lineHeight;
const TALLEST = 160;
const MENU_W = assist.available ? 296 : 232;
const MENU_ROW = 52;
const SAID_MS = 4000;
/** A tap meant to stop a reply that ended just before it does not turn reading off. */
const ENDED_MS = 800;

/** In a browser on a computer, Enter sends and Shift+Enter makes a new line. On a phone's keyboard Enter is a new line. */
const ENTER_SENDS = Platform.OS === "web" && typeof window !== "undefined" && !window.matchMedia?.("(pointer: coarse)").matches;

/** The menu grows out of the plus, from its lower left corner. */
const OPENING = new Keyframe({
  0: { opacity: 0, transform: [{ translateY: 10 }, { scale: 0.94 }] },
  100: { opacity: 1, transform: [{ translateY: 0 }, { scale: 1 }], easing: Easing.out(Easing.cubic) },
}).duration(170);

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

/**
 * Where he writes, in one pill: the plus that attaches photos and files, the field that grows with
 * his lines, the mic that writes what he says into it, and one round button that opens voice
 * while there is nothing to send and sends once there is. While replies are read aloud a speaker
 * stands beside the mic: it turns that off, and stops the one being read. What he has not sent yet belongs to the
 * conversation, not to this field.
 */
export function Composer({ section = MAIN, placeholder, onSent }: { section?: string; placeholder: string; onSent?: () => void }) {
  const input = useRef<ComponentRef<typeof TextInput>>(null);
  const pill = useRef<ComponentRef<typeof View>>(null);
  const draft = useDraft(section);
  const [focused, setFocused] = useState(false);
  const [width, setWidth] = useState(0);
  const [menu, setMenu] = useState<{ left: number; bottom: number; width: number } | null>(null);
  const [dictation, setDictation] = useState<Dictation>(null);
  const [heard, setHeard] = useState("");
  const [said, setSaid] = useState<string | null>(null);
  // This field asked for the words, and the native side has said it is listening for them.
  const mine = useRef(false);
  const begun = useRef(false);
  const screen = useWindowDimensions();
  const ready = sendable(draft);
  const empty = !draft.text.trim() && !draft.tiles.length;
  // Voice only while there is nothing to send; a file still uploading keeps Send, just not yet.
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

  // A fold or a turn moves the pill: the menu closes rather than float where it was.
  useEffect(() => setMenu(null), [screen.width, screen.height]);

  useEffect(() => {
    if (!said) return;
    const timer = setTimeout(() => setSaid(null), SAID_MS);
    return () => clearTimeout(timer);
  }, [said]);

  // A browser's text area keeps its height; let it follow the text the way the phone's does.
  useLayoutEffect(() => {
    if (Platform.OS !== "web") return;
    const el = input.current as unknown as HTMLTextAreaElement | null;
    if (!el?.style) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(TALLEST, el.scrollHeight + el.offsetHeight - el.clientHeight)}px`;
  }, [draft.text, width]);

  const send = () => {
    const out = drafts.take(section);
    if (!out) return;
    setMenu(null);
    void engine.send(out.text, section, undefined, out.files, where.get(section), out.reply ?? undefined);
    onSent?.();
    if (ENTER_SENDS) input.current?.focus();
  };

  const onKeyPress = (e: TextInputKeyPressEvent) => {
    const key = e.nativeEvent as unknown as KeyboardEvent;
    if (key.key !== "Enter" || key.shiftKey || key.isComposing || key.keyCode === 229) return;
    e.preventDefault();
    send();
  };

  const pick = async (from: "photos" | "files") => {
    setMenu(null);
    const room = Math.max(1, PER_MESSAGE - drafts.get(section).tiles.length);
    const picked = await (from === "photos" ? pickPhotos(room) : pickFiles()).catch(() => []);
    if (picked.length) drafts.attach(section, picked);
  };

  // The browser has one picker for both; on the phone the plus opens its menu over the pill.
  const plus = () => {
    if (Platform.OS === "web") return void pick("files");
    if (menu) return setMenu(null);
    input.current?.blur();
    const place = () => pill.current?.measureInWindow((x, y, w) => setMenu({ left: x, bottom: screen.height - y + space(2), width: Math.min(MENU_W, w) }));
    if (!Keyboard.isVisible()) return place();
    // The pill rides the keyboard down first; the menu opens over where it lands.
    let placed = false;
    const once = () => {
      if (placed) return;
      placed = true;
      hid.remove();
      clearTimeout(late);
      requestAnimationFrame(() => requestAnimationFrame(place));
    };
    const hid = Keyboard.addListener("keyboardDidHide", once);
    const late = setTimeout(once, 600);
    Keyboard.dismiss();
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
  const shown = dictation && heard ? joined(draft.text, heard) : draft.text;
  const options = [
    { key: "photos", label: S.attach.photos, icon: <Picture ink={color.sub} />, run: () => void pick("photos") },
    { key: "files", label: S.attach.files, icon: <Folder ink={color.sub} />, run: () => void pick("files") },
  ];

  return (
    <View onLayout={(e) => setWidth(e.nativeEvent.layout.width)} style={{ gap: space(2) }}>
      {draft.over || said ? (
        <Text style={{ color: color.attention, fontFamily: font.body, ...type.sub, paddingHorizontal: space(4) }}>{said ?? S.attach.tooMany}</Text>
      ) : null}
      <View
        ref={pill}
        collapsable={false}
        style={{
          backgroundColor: color.raised,
          borderRadius: radius.composer,
          borderWidth: 1,
          borderColor: focused || dictation ? color.hisLine : color.line,
          padding: INSET - 1,
          gap: space(1),
        }}
      >
        {draft.reply ? (
          <View style={{ paddingHorizontal: space(1.5) }}>
            <Quote link={draft.reply} ink={color.text} onClose={() => drafts.replyTo(section, null)} />
          </View>
        ) : null}
        {draft.tiles.length ? (
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(1), paddingHorizontal: space(2), paddingTop: space(1.5) }}>
            {draft.tiles.map((t) => (
              <Attaching key={t.key} t={t} onRemove={() => drafts.remove(section, t.key)} onAgain={() => drafts.again(section, t.key)} />
            ))}
          </View>
        ) : null}
        <View style={{ flexDirection: "row", alignItems: "flex-end", gap: space(1) }}>
          <Pressable
            onPress={plus}
            accessibilityRole="button"
            accessibilityLabel={S.attach.attach}
            accessibilityState={{ expanded: !!menu }}
            hitSlop={space(1)}
            style={({ pressed }) => ({ ...round, backgroundColor: pressed || menu ? color.hisLine : color.press, transform: [{ rotate: menu ? "45deg" : "0deg" }] })}
          >
            <Plus ink={color.text} size={16} />
          </Pressable>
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
            rows={Platform.OS === "web" ? 1 : undefined}
            style={{
              flex: 1,
              minHeight: ROUND,
              maxHeight: TALLEST,
              ...(Platform.OS === "web" ? ({ outlineStyle: "none" } as object) : null),
              paddingHorizontal: space(1.5),
              paddingVertical: (ROUND - LINE) / 2,
              textAlignVertical: "center",
              color: dictation && heard ? color.sub : color.text,
              fontFamily: font.body,
              ...type.chat,
            }}
          />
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
          {mic ? (
            <Pressable
              onPress={() => void dictate()}
              accessibilityRole="button"
              accessibilityLabel={dictation ? S.voice.dictateStop : S.voice.dictate}
              accessibilityState={{ busy: dictation === "thinking" }}
              hitSlop={space(1)}
              style={({ pressed }) => ({ ...round, backgroundColor: dictation === "listening" ? state.listening : pressed ? color.hisLine : color.press })}
            >
              {dictation === "listening" ? <Breath /> : null}
              {dictation === "thinking" ? <ActivityIndicator size="small" color={state.listening} /> : dictation === "listening" ? <Stop ink={color.bg} /> : <Mic ink={color.sub} />}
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
      <Modal visible={!!menu} transparent animationType="none" statusBarTranslucent navigationBarTranslucent onRequestClose={() => setMenu(null)}>
        <Pressable onPress={() => setMenu(null)} accessibilityRole="button" accessibilityLabel={S.menu.close} style={{ position: "absolute", left: 0, top: 0, right: 0, bottom: 0 }} />
        {menu ? (
          <Animated.View
            entering={OPENING}
            exiting={FadeOut.duration(100)}
            accessibilityRole="menu"
            style={{
              position: "absolute",
              left: menu.left,
              bottom: menu.bottom,
              width: menu.width,
              paddingVertical: space(1.5),
              borderRadius: radius.card,
              backgroundColor: color.raised,
              borderWidth: 1,
              borderColor: color.hisLine,
              transformOrigin: "left bottom",
              elevation: 12,
              shadowColor: "#000",
              shadowOpacity: 0.45,
              shadowRadius: 20,
              shadowOffset: { width: 0, height: 8 },
            }}
          >
            {options.map((o) => (
              <Pressable
                key={o.key}
                onPress={o.run}
                accessibilityRole="menuitem"
                style={({ pressed }) => ({ height: MENU_ROW, flexDirection: "row", alignItems: "center", gap: space(4), paddingHorizontal: space(5), backgroundColor: pressed ? color.press : "transparent" })}
              >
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
                style={({ pressed }) => ({ height: MENU_ROW, flexDirection: "row", alignItems: "center", gap: space(4), paddingHorizontal: space(5), backgroundColor: pressed ? color.press : "transparent" })}
              >
                <Speaker ink={color.sub} />
                <Text style={{ flex: 1, color: color.text, fontFamily: font.body, ...type.row }}>{S.aloud.title}</Text>
                <View pointerEvents="none" importantForAccessibility="no-hide-descendants">
                  <Switch value={aloud} trackColor={{ false: color.press, true: state.listening }} thumbColor={aloud ? color.text : color.sub} />
                </View>
              </Pressable>
            ) : null}
          </Animated.View>
        ) : null}
      </Modal>
    </View>
  );
}
