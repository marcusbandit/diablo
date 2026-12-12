import { router, useFocusEffect } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useCallback, useEffect, useState } from "react";
import { AppState, BackHandler, Pressable, ScrollView, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { phone } from "../modules/diablo-phone";
import { MoodBlock } from "../src/MoodBlock";
import { bedtimeIntro } from "../src/platform";
import { S } from "../src/strings";
import { color, font, radius, space, speaker, type } from "../src/tokens";

const PINK = { fill: speaker.milim, ink: "#2a0d19" };

/** The nudge as it lands at night: a notification from Milim over the chapter he is reading. */
function Preview() {
  const sample = S.bedtime.sample;
  return (
    <View style={{ backgroundColor: color.raised, borderRadius: radius.field, padding: space(3.5), gap: space(3), width: "100%", maxWidth: 420, alignSelf: "center" }}>
      <View style={{ backgroundColor: color.surface, borderRadius: radius.field, padding: space(3), gap: space(1.5) }}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: space(2) }}>
          <View style={{ width: 24, height: 24, borderRadius: 12, backgroundColor: PINK.fill, alignItems: "center", justifyContent: "center" }}>
            <Text style={{ color: PINK.ink, fontFamily: font.heavy, ...type.sub }}>{sample.name.slice(0, 1)}</Text>
          </View>
          <Text style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.medium, ...type.row }}>{sample.name}</Text>
          <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub }}>{sample.time}</Text>
        </View>
        <Text style={{ color: color.text, fontFamily: font.regular, ...type.body }}>{sample.line}</Text>
      </View>
    </View>
  );
}

/** Usage access says which app is in front; notification access keeps the phone's line to the hub open at night. */
function read() {
  return { usage: phone.usageAccess(), line: phone.tripStatus().access };
}

/**
 * Bedtime, introduced: the nudge Milim sends when he reads in bed past lights out, then Android's
 * own page for Usage access and, when it is missing, for notification access, each checked on the
 * way back. Later leaves it; Settings keeps the way back.
 */
export default function BedtimeIntro() {
  const insets = useSafeAreaInsets();
  const [status, setStatus] = useState(read);
  const done = status.usage && status.line;

  const reread = useCallback(() => setStatus(read()), []);
  useEffect(() => {
    const sub = AppState.addEventListener("change", (s) => s === "active" && reread());
    return () => sub.remove();
  }, [reread]);

  const leave = useCallback(() => {
    void bedtimeIntro.mark();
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

  const act = () => (done ? leave() : !status.usage ? void phone.openUsageAccess() : void phone.openTripAccess());
  const clicks = !status.usage ? S.bedtime.clicks : S.trip.clicks;
  const button = done ? S.bedtime.next_ : !status.usage ? S.bedtime.allow : S.trip.allow;

  return (
    <View style={{ flex: 1, backgroundColor: color.bg }}>
      <StatusBar style="dark" />
      <MoodBlock mood={{ ...PINK, face: done ? "delighted" : "expectant", line: null, headline: done ? S.bedtime.done : S.bedtime.ask }} label={S.bedtime.label} height={190} inset={insets.top} onBack={leave} backLabel={S.back} />
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ flexGrow: 1, padding: space(3.5), paddingBottom: space(3.5) + insets.bottom, gap: space(4) }}>
        <View style={{ flex: 1, justifyContent: "center" }}>
          <Preview />
        </View>
        {done ? null : (
          <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", justifyContent: "center", gap: space(1.5) }}>
            {clicks.map((c, i) => (
              <View key={`${c}-${i}`} style={{ flexDirection: "row", alignItems: "center", gap: space(1.5) }}>
                {i > 0 ? <Text style={{ color: color.dim, fontFamily: font.medium, ...type.sub }}>{S.bedtime.then}</Text> : null}
                <Text style={{ color: color.text, fontFamily: font.medium, ...type.sub, backgroundColor: color.raised, borderRadius: radius.control, paddingHorizontal: space(2), paddingVertical: space(1) }}>{c}</Text>
              </View>
            ))}
          </View>
        )}
        <View style={{ gap: space(1), width: "100%", maxWidth: 420, alignSelf: "center" }}>
          <Pressable onPress={act} accessibilityRole="button" style={({ pressed }) => ({ backgroundColor: PINK.fill, borderRadius: radius.field, paddingVertical: space(3), alignItems: "center", opacity: pressed ? 0.85 : 1 })}>
            <Text style={{ color: PINK.ink, fontFamily: font.heavy, ...type.body }}>{button}</Text>
          </Pressable>
          {done ? null : (
            <Pressable onPress={leave} accessibilityRole="button" style={{ alignItems: "center", paddingVertical: space(2) }}>
              <Text style={{ color: color.sub, fontFamily: font.medium, ...type.body }}>{S.bedtime.later}</Text>
            </Pressable>
          )}
        </View>
      </ScrollView>
    </View>
  );
}
