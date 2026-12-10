import { router, useFocusEffect } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useCallback, useEffect, useState } from "react";
import { AppState, BackHandler, Linking, PermissionsAndroid, Pressable, ScrollView, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { phone, type CallStatus } from "../modules/diablo-phone";
import { MoodBlock } from "../src/MoodBlock";
import { callsIntro } from "../src/platform";
import { S } from "../src/strings";
import { color, font, radius, space, state, type } from "../src/tokens";
import { bubble } from "../src/ui/Bubble";

const GREEN = { fill: state.speaking, ink: "#0c1f15" };
const ASKED = [PermissionsAndroid.PERMISSIONS.READ_CONTACTS, PermissionsAndroid.PERMISSIONS.CALL_PHONE];

/** A handset, drawn the way the other icons are: a curved grip with the two ends turned in. */
function Handset({ ink }: { ink: string }) {
  return (
    <View style={{ width: 20, height: 20 }}>
      <View style={{ position: "absolute", left: 2, top: 2, width: 16, height: 16, borderLeftWidth: 4, borderBottomWidth: 4, borderColor: ink, borderBottomLeftRadius: 16 }} />
      <View style={{ position: "absolute", left: 2, top: 1, width: 7, height: 5, borderRadius: 2, backgroundColor: ink }} />
      <View style={{ position: "absolute", left: 14, top: 11, width: 5, height: 7, borderRadius: 2, backgroundColor: ink }} />
    </View>
  );
}

/** The call as it will go: his words, Diablo's answer, and the call that starts. */
function Preview() {
  const sample = S.calls.sample;
  return (
    <View style={{ backgroundColor: color.raised, borderRadius: radius.field, padding: space(3.5), gap: space(3), width: "100%", maxWidth: 420, alignSelf: "center" }}>
      <View style={[bubble(true, true), { alignSelf: "flex-end", maxWidth: "88%", backgroundColor: color.mine }]}>
        <Text style={{ color: color.mineInk, fontFamily: font.regular, ...type.chat }}>{S.calls.question}</Text>
      </View>
      <View style={[bubble(false, true), { alignSelf: "flex-start", maxWidth: "88%", backgroundColor: color.his }]}>
        <Text style={{ color: color.text, fontFamily: font.regular, ...type.chat }}>{S.calls.answer}</Text>
      </View>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space(3), paddingTop: space(1) }}>
        <View style={{ width: 44, height: 44, borderRadius: 22, backgroundColor: color.surface, alignItems: "center", justifyContent: "center" }}>
          <Text style={{ color: color.text, fontFamily: font.display, ...type.title }}>{sample.name.slice(0, 1)}</Text>
        </View>
        <View style={{ flex: 1, minWidth: 0 }}>
          <Text style={{ color: color.text, fontFamily: font.medium, ...type.row }}>{sample.name}</Text>
          <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub }}>{sample.kind}</Text>
        </View>
        <View style={{ width: 44, height: 44, borderRadius: 22, backgroundColor: GREEN.fill, alignItems: "center", justifyContent: "center" }}>
          <Handset ink={GREEN.ink} />
        </View>
      </View>
    </View>
  );
}

/**
 * Calls by name, introduced: what "call Alex" does once Diablo may read the contacts and place
 * calls, then Android's own two questions, checked on the way back. When Android no longer asks,
 * the app's settings page opens with the clicks shown. Later leaves it; Settings keeps the way back.
 */
export default function CallsIntro() {
  const insets = useSafeAreaInsets();
  const [status, setStatus] = useState<CallStatus>(() => phone.callStatus());
  const [blocked, setBlocked] = useState<string[]>([]);
  const done = status.contacts;
  const stuck = blocked.filter((p) => (p === PermissionsAndroid.PERMISSIONS.READ_CONTACTS ? !status.contacts : !status.calls));
  const chips = stuck.includes(PermissionsAndroid.PERMISSIONS.READ_CONTACTS) ? S.calls.blocked : S.calls.blockedCalls;

  const read = useCallback(() => setStatus(phone.callStatus()), []);
  useEffect(() => {
    const sub = AppState.addEventListener("change", (s) => s === "active" && read());
    return () => sub.remove();
  }, [read]);

  const leave = useCallback(() => {
    void callsIntro.mark();
    if (router.canGoBack()) router.back();
    else router.replace("/");
  }, []);

  useFocusEffect(
    useCallback(() => {
      const sub = BackHandler.addEventListener("hardwareBackPress", () => {
        leave();
        return true;
      });
      return () => sub.remove();
    }, [leave]),
  );

  const act = async () => {
    if (done && status.calls) return leave();
    if (stuck.length) return void Linking.openSettings();
    const out = await PermissionsAndroid.requestMultiple(ASKED);
    read();
    setBlocked(ASKED.filter((p) => out[p] === PermissionsAndroid.RESULTS.NEVER_ASK_AGAIN));
    if (out[PermissionsAndroid.PERMISSIONS.READ_CONTACTS] === PermissionsAndroid.RESULTS.GRANTED) void callsIntro.mark();
  };

  const headline = !done ? S.calls.ask : status.calls ? S.calls.done : S.calls.dialer;
  const button = done && status.calls ? S.calls.next_ : stuck.length ? S.calls.settingsOpen : S.calls.allow;
  const finished = done && (status.calls || !stuck.length);

  return (
    <View style={{ flex: 1, backgroundColor: color.bg }}>
      <StatusBar style="dark" />
      <MoodBlock mood={{ ...GREEN, face: done ? "delighted" : "expectant", line: null, headline }} label={S.calls.label} height={190} inset={insets.top} onBack={leave} backLabel={S.back} />
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ flexGrow: 1, padding: space(3.5), paddingBottom: space(3.5) + insets.bottom, gap: space(4) }}>
        <View style={{ flex: 1, justifyContent: "center" }}>
          <Preview />
        </View>
        {stuck.length ? (
          <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", justifyContent: "center", gap: space(1.5) }}>
            {chips.map((c, i) => (
              <View key={`${c}-${i}`} style={{ flexDirection: "row", alignItems: "center", gap: space(1.5) }}>
                {i > 0 ? <Text style={{ color: color.dim, fontFamily: font.medium, ...type.sub }}>{S.calls.then}</Text> : null}
                <Text style={{ color: color.text, fontFamily: font.medium, ...type.sub, backgroundColor: color.raised, borderRadius: radius.control, paddingHorizontal: space(2), paddingVertical: space(1) }}>{c}</Text>
              </View>
            ))}
          </View>
        ) : null}
        <View style={{ gap: space(1), width: "100%", maxWidth: 420, alignSelf: "center" }}>
          <Pressable onPress={() => void act()} accessibilityRole="button" style={({ pressed }) => ({ backgroundColor: GREEN.fill, borderRadius: radius.field, paddingVertical: space(3), alignItems: "center", opacity: pressed ? 0.85 : 1 })}>
            <Text style={{ color: GREEN.ink, fontFamily: font.heavy, ...type.body }}>{button}</Text>
          </Pressable>
          {done && status.calls ? null : (
            <Pressable onPress={leave} accessibilityRole="button" style={{ alignItems: "center", paddingVertical: space(2) }}>
              <Text style={{ color: color.sub, fontFamily: font.medium, ...type.body }}>{finished ? S.calls.next_ : S.calls.later}</Text>
            </Pressable>
          )}
        </View>
      </ScrollView>
    </View>
  );
}
