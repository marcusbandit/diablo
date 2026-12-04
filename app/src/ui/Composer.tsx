import { usePathname } from "expo-router";
import { type ComponentRef, useEffect, useLayoutEffect, useRef, useState } from "react";
import { BackHandler, Platform, Pressable, Text, TextInput, type TextInputKeyPressEvent, View } from "react-native";

import { PER_MESSAGE, sendable } from "../drafts";
import { MAIN } from "../engine/engine";
import { pickFiles, pickPhotos } from "../pick";
import { S } from "../strings";
import { color, font, space, type } from "../tokens";
import { drafts, useDraft } from "../useDraft";
import { engine } from "../useEngine";
import { Chip } from "./Ask";
import { Attaching } from "./Files";
import { ArrowUp, Plus } from "./Icon";

const TALL = 44;
const TALLEST = 148;

/** In a browser on a computer, Enter sends and Shift+Enter makes a new line. On a phone's keyboard Enter is a new line. */
const ENTER_SENDS = Platform.OS === "web" && typeof window !== "undefined" && !window.matchMedia?.("(pointer: coarse)").matches;

/**
 * Where he writes: a field that grows with his lines, the plus that attaches photos and files on
 * its left, and Send on its right. What he has not sent yet belongs to the conversation, not to
 * this field.
 */
export function Composer({ section = MAIN, placeholder, onSent }: { section?: string; placeholder: string; onSent?: () => void }) {
  const input = useRef<ComponentRef<typeof TextInput>>(null);
  const draft = useDraft(section);
  const [focused, setFocused] = useState(false);
  const [width, setWidth] = useState(0);
  const [picking, setPicking] = useState(false);
  const ready = sendable(draft);

  // The den stays mounted under the page opened over it, and must not take that page's back.
  const path = usePathname();
  useEffect(() => setPicking(false), [path]);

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
    void engine.send(out.text, section, undefined, out.files);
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

  const round = (on: boolean) => ({ width: TALL, height: TALL, borderRadius: TALL / 2, alignItems: "center", justifyContent: "center", backgroundColor: on ? color.mine : color.his }) as const;

  return (
    <View onLayout={(e) => setWidth(e.nativeEvent.layout.width)} style={{ gap: space(2) }}>
      {draft.tiles.length ? (
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(1) }}>
          {draft.tiles.map((t) => (
            <Attaching key={t.key} t={t} onRemove={() => drafts.remove(section, t.key)} onAgain={() => drafts.again(section, t.key)} />
          ))}
        </View>
      ) : null}
      {draft.over ? <Text style={{ color: color.attention, fontFamily: font.medium, ...type.sub }}>{S.attach.tooMany}</Text> : null}
      {picking ? (
        <View style={{ flexDirection: "row", gap: space(2) }}>
          <Chip label={S.attach.photos} onPress={() => void pick("photos")} />
          <Chip label={S.attach.files} onPress={() => void pick("files")} />
        </View>
      ) : null}
      <View style={{ flexDirection: "row", alignItems: "flex-end", gap: space(2) }}>
        <Pressable
          onPress={() => (Platform.OS === "web" ? void pick("files") : setPicking((p) => !p))}
          accessibilityRole="button"
          accessibilityLabel={S.attach.attach}
          accessibilityState={{ expanded: picking }}
          hitSlop={space(1)}
          style={({ pressed }) => ({ ...round(false), opacity: pressed ? 0.75 : 1, transform: [{ rotate: picking ? "45deg" : "0deg" }] })}
        >
          <Plus ink={color.text} />
        </Pressable>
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
            flex: 1,
            minWidth: 0,
            minHeight: TALL,
            maxHeight: TALLEST,
            backgroundColor: color.raised,
            borderRadius: TALL / 2,
            borderWidth: 1,
            borderColor: focused ? color.dim : color.his,
            ...(Platform.OS === "web" ? ({ outlineStyle: "none" } as object) : null),
            paddingHorizontal: space(4),
            paddingTop: space(2.5),
            paddingBottom: space(2.5),
            textAlignVertical: "center",
            color: color.text,
            fontFamily: font.regular,
            ...type.chat,
          }}
        />
        <Pressable
          onPress={send}
          disabled={!ready}
          accessibilityRole="button"
          accessibilityLabel={S.ask.send}
          accessibilityState={{ disabled: !ready }}
          hitSlop={space(1)}
          style={({ pressed }) => ({ ...round(ready), opacity: pressed ? 0.75 : 1 })}
        >
          <ArrowUp ink={ready ? color.mineInk : color.sub} />
        </Pressable>
      </View>
    </View>
  );
}
