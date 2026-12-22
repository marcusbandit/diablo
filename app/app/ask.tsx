import { router, useLocalSearchParams } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useEffect, useState } from "react";
import { Pressable, Text, TextInput, View } from "react-native";
import { KeyboardAwareScrollView } from "react-native-keyboard-controller";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { answer, useAsks } from "../src/answers";
import { type Ask, type Choice, letter, ready, toggle } from "../src/asks";
import { doing } from "../src/engine/derive";
import { mood } from "../src/mood";
import { MoodBlock } from "../src/MoodBlock";
import { S } from "../src/strings";
import { color, font, radius, space, type } from "../src/tokens";
import { ApprovalFields, openWebPage } from "../src/ui/Ask";
import { useEngine } from "../src/useEngine";
import { cause } from "../src/engine/hubload";

const back = () => (router.canGoBack() ? router.back() : router.replace("/"));

function Option({ o, index, on, multi, disabled, onPress }: { o: Choice; index: number; on: boolean; multi: boolean; disabled: boolean; onPress: () => void }) {
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityRole={multi ? "checkbox" : "radio"}
      accessibilityState={{ checked: on, disabled }}
      style={({ pressed }) => ({
        flexDirection: "row",
        gap: space(3),
        backgroundColor: color.raised,
        borderRadius: radius.field,
        borderWidth: 2,
        borderColor: o.recommended ? color.attention : on ? color.sub : "transparent",
        paddingHorizontal: space(3),
        paddingVertical: space(3),
        opacity: pressed ? 0.75 : 1,
      })}
    >
      <View style={{ width: 26, height: 26, borderRadius: 13, backgroundColor: on ? color.text : color.line, alignItems: "center", justifyContent: "center" }}>
        <Text style={{ color: on ? color.bg : color.text, fontFamily: font.heavy, ...type.sub }}>{letter(index)}</Text>
      </View>
      <View style={{ flex: 1, minWidth: 0, gap: space(0.5), paddingTop: 2 }}>
        <View style={{ flexDirection: "row", alignItems: "baseline", gap: space(2) }}>
          <Text style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.heavy, ...type.body }}>{o.label}</Text>
          {o.recommended ? <Text style={{ color: color.attention, fontFamily: font.heavy, ...type.small }}>{S.ask.pick}</Text> : null}
        </View>
        {o.description ? <Text style={{ color: color.sub, fontFamily: font.regular, ...type.sub }}>{o.description}</Text> : null}
      </View>
    </Pressable>
  );
}

/** Always, under the options: the hub's yes, kept for good, named with what it covers. */
function AlwaysRow({ label, disabled, onPress }: { label: string; disabled: boolean; onPress: () => void }) {
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="button"
      style={({ pressed }) => ({
        flexDirection: "row",
        gap: space(3),
        borderRadius: radius.field,
        borderWidth: 2,
        borderColor: color.line,
        paddingHorizontal: space(3),
        paddingVertical: space(3),
        opacity: disabled ? 0.5 : pressed ? 0.75 : 1,
      })}
    >
      <View style={{ width: 26 }} />
      <Text style={{ flex: 1, minWidth: 0, paddingTop: 2, color: color.text, fontFamily: font.heavy, ...type.body }}>{label}</Text>
    </Pressable>
  );
}

/**
 * One ask on its own page: the question, what an approval does (its fields and the first lines
 * of what will be sent), its options lettered A, B, C with his pick marked, Always where the hub
 * offers it, and his own words where they count. A single pick answers at once; several go with
 * Send. The answer leaves at once and the page steps back; the reply follows in Talk.
 */
export default function OneAsk() {
  const insets = useSafeAreaInsets();
  const params = useLocalSearchParams<{ key?: string; pick?: string }>();
  const s = useEngine((x) => x);
  const asks = useAsks();
  const found = asks.find((a) => a.key === params.key);
  const [ask, setAsk] = useState<Ask | undefined>(found);
  useEffect(() => {
    if (found) setAsk(found);
  }, [found]);
  const first = params.pick != null && Number.isFinite(Number(params.pick)) ? [Number(params.pick)] : [];
  const [picked, setPicked] = useState<number[]>(first);
  const [words, setWords] = useState("");
  const [busy, setBusy] = useState(false);

  const state = doing(s, words.length > 0);
  const m = mood(state, asks.length, s.link, cause(s.hubWatch, Date.now()));

  const go = (picks: number[]) => {
    if (!ask || busy || !ready(ask, picks, words)) return;
    setBusy(true);
    void answer(ask, picks, words);
    back();
  };

  const tap = (i: number) => {
    if (!ask) return;
    if (!ask.multi && !words.trim()) return go([i]);
    setPicked((p) => toggle(p, i, ask.multi));
  };

  const always = () => {
    if (!ask || busy || ask.always == null) return;
    setBusy(true);
    void answer(ask, [], "", true);
    back();
  };

  return (
    <View style={{ flex: 1, backgroundColor: color.bg }}>
      <StatusBar style={m.fill === color.attention ? "dark" : "light"} />
      <MoodBlock band mood={m} label={ask?.kind ?? S.kind.question} inset={insets.top} onBack={back} backLabel={S.back} />
      <KeyboardAwareScrollView
        style={{ flex: 1 }}
        contentContainerStyle={{ padding: space(3.5), paddingTop: space(5), paddingBottom: space(6) + insets.bottom, gap: space(3) }}
        keyboardShouldPersistTaps="handled"
        bottomOffset={space(6)}
      >
        {ask ? (
          <>
            <Text style={{ color: color.text, fontFamily: font.display, ...type.title, letterSpacing: -0.3, marginBottom: space(2) }}>{ask.question}</Text>
            {ask.approval ? (
              <View style={{ marginBottom: space(2) }}>
                <ApprovalFields approval={ask.approval} />
              </View>
            ) : null}
            {ask.q?.page === "browser" ? (
              <Pressable
                onPress={() => openWebPage(ask)}
                disabled={busy}
                accessibilityRole="button"
                style={({ pressed }) => ({ backgroundColor: color.attention, borderRadius: radius.field, paddingHorizontal: space(4), paddingVertical: space(3.5), opacity: busy ? 0.5 : pressed ? 0.8 : 1 })}
              >
                <Text style={{ color: color.attentionInk, fontFamily: font.heavy, ...type.body }}>{S.webPage.open}</Text>
              </Pressable>
            ) : null}
            {ask.options.map((o, i) => (
              <Option key={i} o={o} index={i} on={picked.includes(i)} multi={ask.multi} disabled={busy} onPress={() => tap(i)} />
            ))}
            {ask.always != null ? <AlwaysRow label={ask.approval?.always_label || S.ask.always} disabled={busy} onPress={always} /> : null}
            {ask.words ? (
              <TextInput
                value={words}
                onChangeText={setWords}
                onSubmitEditing={() => go(ask.multi || picked.length ? picked : [])}
                submitBehavior="submit"
                returnKeyType="send"
                placeholder={S.ask.own}
                placeholderTextColor={color.dim}
                accessibilityLabel={S.ask.own}
                style={{ borderBottomWidth: 1.5, borderBottomColor: words ? color.sub : color.line, paddingHorizontal: space(0.5), paddingVertical: space(2.5), marginTop: space(2), color: color.text, fontFamily: font.regular, ...type.body }}
              />
            ) : null}
            {(ask.multi && picked.length) || words.trim() ? (
              <Pressable
                onPress={() => go(picked)}
                disabled={busy || !ready(ask, picked, words)}
                accessibilityRole="button"
                style={({ pressed }) => ({ alignSelf: "flex-start", marginTop: space(2), backgroundColor: color.attention, borderRadius: radius.field, paddingHorizontal: space(6), paddingVertical: space(3), opacity: busy ? 0.5 : pressed ? 0.8 : 1 })}
              >
                <Text style={{ color: color.attentionInk, fontFamily: font.heavy, ...type.body }}>{S.ask.send}</Text>
              </Pressable>
            ) : null}
          </>
        ) : (
          <Text style={{ color: color.sub, fontFamily: font.regular, ...type.body }}>{S.ask.gone}</Text>
        )}
      </KeyboardAwareScrollView>
    </View>
  );
}
