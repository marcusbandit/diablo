import { router, useLocalSearchParams } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { type ComponentRef, type ReactNode, useEffect, useRef, useState } from "react";
import { ActivityIndicator, BackHandler, Image, Pressable, Text, TextInput, View } from "react-native";
import { KeyboardAvoidingView } from "react-native-keyboard-controller";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { answer, useAsks } from "../src/answers";
import { S } from "../src/strings";
import { color, font, radius, space, type } from "../src/tokens";
import { Back, Cross, Reload } from "../src/ui/Icon";
import { useWebPage } from "../src/webPage";

const MOVED = 8;

function Round({ label, onPress, disabled, children }: { label: string; onPress: () => void; disabled?: boolean; children: ReactNode }) {
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="button"
      accessibilityLabel={label}
      hitSlop={space(1)}
      style={({ pressed }) => ({ width: 44, height: 44, borderRadius: 22, alignItems: "center", justifyContent: "center", backgroundColor: pressed ? color.press : color.raised, opacity: disabled ? 0.5 : 1 })}
    >
      {children}
    </Pressable>
  );
}

function Wide({ label, strong, onPress, disabled }: { label: string; strong?: boolean; onPress: () => void; disabled?: boolean }) {
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="button"
      style={({ pressed }) => ({ minHeight: 44, justifyContent: "center", borderRadius: radius.field, paddingHorizontal: space(5), backgroundColor: strong ? color.attention : color.raised, opacity: disabled ? 0.5 : pressed ? 0.8 : 1 })}
    >
      <Text style={{ color: strong ? color.attentionInk : color.text, fontFamily: font.heavy, ...type.body }}>{label}</Text>
    </Pressable>
  );
}

/**
 * A page of Diablo's browser in his hands, to sign in or to show a site that he is a person. The back gesture gives the page
 * back and leaves the ask waiting; Done gives it back and answers it. While he types, the page keeps its size and the field he
 * tapped stays above the keyboard.
 */
export default function PageInHand() {
  const insets = useSafeAreaInsets();
  const { conv = "main", key } = useLocalSearchParams<{ conv?: string; key?: string }>();
  const ask = useAsks().find((a) => a.key === key);
  const [area, setArea] = useState({ width: 0, height: 0 });
  const [whole, setWhole] = useState({ width: 0, height: 0 });
  const [typed, setTyped] = useState("");
  const [near, setNear] = useState(0);
  const [leaving, setLeaving] = useState(false);
  const page = useWebPage(conv, whole.width, whole.height);
  const writes = page.view?.writes ?? "";
  const finger = useRef<{ x: number; y: number; moved: boolean } | null>(null);
  const input = useRef<ComponentRef<typeof TextInput>>(null);

  const scale = page.view ? Math.min(area.width / page.view.width, writes ? Infinity : area.height / page.view.height) : 1;
  const box = page.view ? { width: page.view.width * scale, height: page.view.height * scale } : area;
  const up = Math.max(0, Math.min(box.height - area.height, near * box.height - area.height / 2));

  useEffect(() => {
    setTyped("");
    if (writes) input.current?.focus();
    else setNear(0);
  }, [writes, page.view?.field, page.view?.address]);

  const leave = async (done: boolean) => {
    if (leaving) return;
    setLeaving(true);
    await page.leave().catch(() => undefined);
    if (done && ask) void answer(ask, [0], "");
    if (router.canGoBack()) router.back();
    else router.replace("/");
  };
  const last = useRef(leave);
  last.current = leave;
  useEffect(() => {
    const sub = BackHandler.addEventListener("hardwareBackPress", () => (void last.current(false), true));
    return () => sub.remove();
  }, []);

  const put = () => {
    const text = typed;
    setTyped("");
    page.touch(text ? { do: "type", text } : { do: "key", text: "Enter" });
  };

  return (
    <View style={{ flex: 1, backgroundColor: color.bg, paddingTop: insets.top }}>
      <StatusBar style="light" />
      <View style={{ flexDirection: "row", alignItems: "center", gap: space(2), padding: space(2) }}>
        <Round label={S.webPage.leave} onPress={() => void leave(false)} disabled={leaving}>
          <Cross ink={color.text} size={14} />
        </Round>
        <Round label={S.webPage.back} onPress={() => page.touch({ do: "back" })} disabled={!page.view}>
          <Back ink={color.text} />
        </Round>
        <Round label={S.webPage.reload} onPress={() => page.touch({ do: "reload" })} disabled={!page.view}>
          <Reload ink={color.text} />
        </Round>
        <Text numberOfLines={1} style={{ flex: 1, minWidth: 0, color: color.sub, fontFamily: font.regular, ...type.sub }}>
          {page.view?.address.replace(/^https?:\/\/(www\.)?/, "") ?? ""}
        </Text>
        <Wide label={S.webPage.done} strong onPress={() => void leave(true)} disabled={leaving || !page.view} />
      </View>
      <KeyboardAvoidingView behavior="padding" style={{ flex: 1 }}>
        <View
          style={{ flex: 1, alignItems: "center", overflow: "hidden" }}
          onLayout={(e) => {
            const { width, height } = e.nativeEvent.layout;
            setArea({ width, height });
            setWhole((was) => (Math.abs(was.width - width) > 1 || height > was.height ? { width, height } : was));
          }}
        >
          <View
            accessible
            accessibilityRole="image"
            accessibilityLabel={page.view?.title || S.webPage.page}
            style={{ width: box.width, height: box.height, marginTop: -up, backgroundColor: color.raised }}
            onStartShouldSetResponder={() => true}
            onMoveShouldSetResponder={() => true}
            onResponderTerminationRequest={() => false}
            onResponderGrant={(e) => void (finger.current = { x: e.nativeEvent.locationX, y: e.nativeEvent.locationY, moved: false })}
            onResponderMove={(e) => {
              const from = finger.current;
              if (!from || !page.view) return;
              const { locationX: x, locationY: y } = e.nativeEvent;
              if (!from.moved && Math.hypot(from.x - x, from.y - y) < MOVED) return;
              finger.current = { x, y, moved: true };
              page.scroll(x / box.width, y / box.height, (from.x - x) / scale, (from.y - y) / scale);
            }}
            onResponderRelease={() => {
              const at = finger.current;
              finger.current = null;
              if (!at || at.moved || !page.view) return;
              setNear(at.y / box.height);
              setTyped("");
              page.touch({ do: "tap", x: at.x / box.width, y: at.y / box.height });
            }}
            onResponderTerminate={() => void (finger.current = null)}
          >
            {page.slots.map((slot, i) =>
              slot ? (
                <Image
                  key={i}
                  source={slot.source}
                  resizeMode="stretch"
                  fadeDuration={0}
                  onLoad={() => page.onDrawn(i as 0 | 1)}
                  accessibilityIgnoresInvertColors
                  style={{ position: "absolute", left: 0, top: 0, width: box.width, height: box.height, opacity: page.shown === i ? 1 : 0, zIndex: page.shown === i ? 1 : 0, pointerEvents: "none" }}
                />
              ) : null,
            )}
          </View>
          {page.trouble || !page.drawn ? (
            <View pointerEvents="none" style={{ position: "absolute", left: 0, right: 0, top: 0, bottom: 0, alignItems: "center", justifyContent: "center", gap: space(3), padding: space(5) }}>
              {page.trouble ? null : <ActivityIndicator color={color.sub} />}
              <Text accessibilityLiveRegion="polite" style={{ color: page.trouble ? color.attention : color.sub, backgroundColor: color.bg, padding: space(2), fontFamily: font.body, ...type.body, textAlign: "center" }}>
                {page.trouble || S.webPage.opening}
              </Text>
            </View>
          ) : null}
          {page.view?.dialog ? (
            <View style={{ position: "absolute", left: space(3), right: space(3), bottom: space(3), gap: space(3), padding: space(4), borderRadius: radius.card, backgroundColor: color.bg }}>
              <Text style={{ color: color.text, fontFamily: font.regular, ...type.body }}>{page.view.dialog.text}</Text>
              <View style={{ flexDirection: "row", gap: space(2) }}>
                <Wide label={S.webPage.yes} strong onPress={() => page.touch({ do: "answer", yes: true })} />
                {page.view.dialog.kind === "alert" ? null : <Wide label={S.webPage.no} onPress={() => page.touch({ do: "answer", yes: false })} />}
              </View>
            </View>
          ) : null}
        </View>
        {writes ? (
          <View style={{ flexDirection: "row", alignItems: "center", gap: space(2), padding: space(2), paddingBottom: space(2) }}>
            <TextInput
              ref={input}
              value={typed}
              onChangeText={setTyped}
              onSubmitEditing={put}
              submitBehavior="submit"
              secureTextEntry={writes === "secret"}
              autoCapitalize="none"
              autoCorrect={false}
              autoComplete="off"
              importantForAutofill="no"
              placeholder={S.webPage.write}
              placeholderTextColor={color.dim}
              accessibilityLabel={S.webPage.write}
              style={{ flex: 1, minWidth: 0, minHeight: 44, borderRadius: radius.field, paddingHorizontal: space(4), backgroundColor: color.raised, color: color.text, fontFamily: font.regular, ...type.body }}
            />
            <Wide label={typed ? S.webPage.put : S.webPage.enter} onPress={put} />
          </View>
        ) : null}
        <View style={{ height: insets.bottom }} />
      </KeyboardAvoidingView>
    </View>
  );
}
