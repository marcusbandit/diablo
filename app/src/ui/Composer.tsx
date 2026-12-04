import { type ComponentRef, useLayoutEffect, useRef, useState } from "react";
import { Platform, Pressable, TextInput, type TextInputKeyPressEvent, View } from "react-native";

import { S } from "../strings";
import { color, font, space, type } from "../tokens";
import { ArrowUp } from "./Icon";

const TALL = 44;
const TALLEST = 148;

/** In a browser on a computer, Enter sends and Shift+Enter makes a new line. On a phone's keyboard Enter is a new line. */
const ENTER_SENDS = Platform.OS === "web" && typeof window !== "undefined" && !window.matchMedia?.("(pointer: coarse)").matches;

/** Where he writes: a field that grows with his lines, and Send to the right of it. */
export function Composer({ value, onChange, onSend, placeholder }: { value: string; onChange: (text: string) => void; onSend: () => void; placeholder: string }) {
  const input = useRef<ComponentRef<typeof TextInput>>(null);
  const [focused, setFocused] = useState(false);
  const [width, setWidth] = useState(0);
  const ready = value.trim().length > 0;

  // A browser's text area keeps its height; let it follow the text the way the phone's does.
  useLayoutEffect(() => {
    if (Platform.OS !== "web") return;
    const el = input.current as unknown as HTMLTextAreaElement | null;
    if (!el?.style) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(TALLEST, el.scrollHeight + el.offsetHeight - el.clientHeight)}px`;
  }, [value, width]);

  const send = () => {
    if (!ready) return;
    onSend();
    if (ENTER_SENDS) input.current?.focus();
  };

  const onKeyPress = (e: TextInputKeyPressEvent) => {
    const key = e.nativeEvent as unknown as KeyboardEvent;
    if (key.key !== "Enter" || key.shiftKey || key.isComposing || key.keyCode === 229) return;
    e.preventDefault();
    send();
  };

  return (
    <View onLayout={(e) => setWidth(e.nativeEvent.layout.width)} style={{ flexDirection: "row", alignItems: "flex-end", gap: space(2) }}>
      <TextInput
        ref={input}
        value={value}
        onChangeText={onChange}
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
        style={({ pressed }) => ({
          width: TALL,
          height: TALL,
          borderRadius: TALL / 2,
          alignItems: "center",
          justifyContent: "center",
          backgroundColor: ready ? color.mine : color.his,
          opacity: pressed ? 0.75 : 1,
        })}
      >
        <ArrowUp ink={ready ? color.mineInk : color.sub} />
      </Pressable>
    </View>
  );
}
