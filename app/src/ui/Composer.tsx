import { router, usePathname } from "expo-router";
import { type ComponentRef, useEffect, useLayoutEffect, useRef, useState } from "react";
import { BackHandler, Platform, Pressable, Text, TextInput, type TextInputKeyPressEvent, View } from "react-native";
import Animated, { FadeIn, FadeOut, ZoomIn, ZoomOut } from "react-native-reanimated";

import { assist } from "../../modules/diablo-assist";
import { PER_MESSAGE, sendable } from "../drafts";
import { MAIN } from "../engine/engine";
import { pickFiles, pickPhotos } from "../pick";
import { S } from "../strings";
import { color, font, radius, space, type } from "../tokens";
import { drafts, useDraft } from "../useDraft";
import { engine } from "../useEngine";
import { where } from "../where";
import { Chip } from "./Ask";
import { Attaching } from "./Files";
import { ArrowUp, Plus, Wave } from "./Icon";
import { Quote } from "./Quote";

const ROUND = 38;
const TALLEST = 160;

/** In a browser on a computer, Enter sends and Shift+Enter makes a new line. On a phone's keyboard Enter is a new line. */
const ENTER_SENDS = Platform.OS === "web" && typeof window !== "undefined" && !window.matchMedia?.("(pointer: coarse)").matches;

/**
 * Where he writes: one rounded field that grows with his lines, the plus that attaches photos
 * and files at its lower left, and at its lower right voice while it is empty and Send once it
 * holds something. What he has not sent yet belongs to the conversation, not to this field.
 */
export function Composer({ section = MAIN, placeholder, onSent }: { section?: string; placeholder: string; onSent?: () => void }) {
  const input = useRef<ComponentRef<typeof TextInput>>(null);
  const draft = useDraft(section);
  const [focused, setFocused] = useState(false);
  const [width, setWidth] = useState(0);
  const [picking, setPicking] = useState(false);
  const ready = sendable(draft);
  // Voice only while there is nothing to send; a file still uploading keeps Send, just not yet.
  const voice = assist.available && !draft.text.trim() && !draft.tiles.length;

  // The home stays mounted under the page opened over it, and must not take that page's back.
  const path = usePathname();
  useEffect(() => setPicking(false), [path]);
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

  // A browser's text area keeps its height; let it follow the text the way the phone's does.
  useLayoutEffect(() => {
    if (Platform.OS !== "web") return;
    const el = input.current as unknown as HTMLTextAreaElement | null;
    if (!el?.style) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(TALLEST, el.scrollHeight + el.offsetHeight - el.clientHeight)}px`;
  }, [draft.text, width]);

  useEffect(() => {
    if (!picking || Platform.OS === "web") return;
    const sub = BackHandler.addEventListener("hardwareBackPress", () => {
      setPicking(false);
      return true;
    });
    return () => sub.remove();
  }, [picking]);

  const send = () => {
    const out = drafts.take(section);
    if (!out) return;
    setPicking(false);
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
    setPicking(false);
    const room = Math.max(1, PER_MESSAGE - drafts.get(section).tiles.length);
    const picked = await (from === "photos" ? pickPhotos(room) : pickFiles()).catch(() => []);
    if (picked.length) drafts.attach(section, picked);
  };

  const round = { width: ROUND, height: ROUND, borderRadius: ROUND / 2, alignItems: "center", justifyContent: "center" } as const;

  return (
    <View onLayout={(e) => setWidth(e.nativeEvent.layout.width)} style={{ gap: space(2) }}>
      {draft.over ? <Text style={{ color: color.attention, fontFamily: font.body, ...type.sub, paddingHorizontal: space(2) }}>{S.attach.tooMany}</Text> : null}
      {picking ? (
        <Animated.View entering={FadeIn.duration(160)} exiting={FadeOut.duration(120)} style={{ flexDirection: "row", gap: space(2), paddingHorizontal: space(1) }}>
          <Chip label={S.attach.photos} onPress={() => void pick("photos")} />
          <Chip label={S.attach.files} onPress={() => void pick("files")} />
        </Animated.View>
      ) : null}
      <View
        style={{
          backgroundColor: color.raised,
          borderRadius: radius.composer,
          borderWidth: 1,
          borderColor: focused ? color.hisLine : color.line,
          paddingTop: space(1.5),
          paddingBottom: space(1.5),
          paddingHorizontal: space(1.5),
          gap: space(1),
        }}
      >
        {draft.reply ? <Quote link={draft.reply} ink={color.text} onClose={() => drafts.replyTo(section, null)} /> : null}
        {draft.tiles.length ? (
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(1), paddingHorizontal: space(1.5), paddingTop: space(1) }}>
            {draft.tiles.map((t) => (
              <Attaching key={t.key} t={t} onRemove={() => drafts.remove(section, t.key)} onAgain={() => drafts.again(section, t.key)} />
            ))}
          </View>
        ) : null}
        <TextInput
          ref={input}
          value={draft.text}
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
            minHeight: 40,
            maxHeight: TALLEST,
            ...(Platform.OS === "web" ? ({ outlineStyle: "none" } as object) : null),
            paddingHorizontal: space(2.5),
            paddingTop: space(2),
            paddingBottom: space(1),
            textAlignVertical: "top",
            color: color.text,
            fontFamily: font.body,
            ...type.chat,
          }}
        />
        <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
          <Pressable
            onPress={() => (Platform.OS === "web" ? void pick("files") : setPicking((p) => !p))}
            accessibilityRole="button"
            accessibilityLabel={S.attach.attach}
            accessibilityState={{ expanded: picking }}
            hitSlop={space(1.5)}
            style={({ pressed }) => ({ ...round, borderWidth: 1, borderColor: color.line, backgroundColor: pressed ? color.press : "transparent", transform: [{ rotate: picking ? "45deg" : "0deg" }] })}
          >
            <Plus ink={color.sub} size={16} />
          </Pressable>
          {voice ? (
            <Animated.View key="voice" entering={ZoomIn.duration(160)} exiting={ZoomOut.duration(120)}>
              <Pressable
                onPress={() => router.push("/voice")}
                accessibilityRole="button"
                accessibilityLabel={S.voice.open}
                hitSlop={space(1.5)}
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
                hitSlop={space(1.5)}
                style={({ pressed }) => ({ ...round, backgroundColor: ready ? color.text : color.press, opacity: pressed ? 0.8 : 1 })}
              >
                <ArrowUp ink={ready ? color.bg : color.dim} />
              </Pressable>
            </Animated.View>
          )}
        </View>
      </View>
    </View>
  );
}
