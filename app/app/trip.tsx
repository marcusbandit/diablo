import { router, useFocusEffect } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useCallback, useEffect, useState } from "react";
import { AppState, BackHandler, Pressable, ScrollView, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { phone, type Trip, type TripStatus } from "../modules/diablo-phone";
import { MoodBlock } from "../src/MoodBlock";
import { tripIntro } from "../src/platform";
import { S } from "../src/strings";
import { color, font, radius, space, state, type } from "../src/tokens";
import { bubble } from "../src/ui/Bubble";

const GREEN = { fill: state.speaking, ink: "#0c1f15" };

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <View style={{ width: "50%", paddingVertical: space(2), paddingRight: space(2), minWidth: 0 }}>
      <Text style={{ color: color.dim, fontFamily: font.medium, ...type.sub }}>{label}</Text>
      <Text style={{ color: color.text, fontFamily: font.display, ...type.title }}>{value}</Text>
    </View>
  );
}

/** The trip as he will hear about it: his question, the answer, and what Maps shows, live once it runs. */
function Preview({ trip }: { trip: Trip | null }) {
  const sample = S.trip.sample;
  const eta = trip ? trip.eta : sample.eta;
  const left = trip ? trip.remaining_time : sample.left;
  const distance = trip ? trip.remaining_distance : sample.distance;
  const next = trip ? trip.next : sample.next;
  const nextDistance = trip ? trip.next_distance : sample.nextDistance;
  return (
    <View style={{ backgroundColor: color.raised, borderRadius: radius.field, padding: space(3.5), gap: space(3), width: "100%", maxWidth: 420, alignSelf: "center" }}>
      <View style={[bubble(true, true), { alignSelf: "flex-end", maxWidth: "88%", backgroundColor: color.mine }]}>
        <Text style={{ color: color.mineInk, fontFamily: font.regular, ...type.chat }}>{S.trip.question}</Text>
      </View>
      {eta && left ? (
        <View style={[bubble(false, true), { alignSelf: "flex-start", maxWidth: "88%", backgroundColor: color.his }]}>
          <Text style={{ color: color.text, fontFamily: font.regular, ...type.chat }}>{S.trip.answer(eta, left)}</Text>
        </View>
      ) : null}
      <View style={{ flexDirection: "row", flexWrap: "wrap" }}>
        {eta ? <Stat label={S.trip.arrive} value={eta} /> : null}
        {left ? <Stat label={S.trip.left} value={left} /> : null}
        {distance ? <Stat label={S.trip.distance} value={distance} /> : null}
      </View>
      {next ? (
        <View style={{ gap: space(0.5) }}>
          <Text style={{ color: color.dim, fontFamily: font.medium, ...type.sub }}>{S.trip.next}</Text>
          <Text style={{ color: color.text, fontFamily: font.regular, ...type.body }}>{nextDistance ? `${nextDistance} · ${next}` : next}</Text>
        </View>
      ) : null}
    </View>
  );
}

/**
 * Google Maps trips, introduced: what he can ask once Diablo may read Maps' navigation
 * notification, then Android's own page for notification access, checked on the way back.
 * Later leaves it; Settings keeps the way back here.
 */
export default function TripIntro() {
  const insets = useSafeAreaInsets();
  const [status, setStatus] = useState<TripStatus>(() => phone.tripStatus());
  const done = status.access;

  const read = useCallback(() => setStatus(phone.tripStatus()), []);
  useEffect(() => {
    const sub = AppState.addEventListener("change", (s) => s === "active" && read());
    const tick = setInterval(read, 3000);
    return () => {
      sub.remove();
      clearInterval(tick);
    };
  }, [read]);

  const leave = useCallback(() => {
    void tripIntro.mark();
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

  const act = () => (done ? leave() : void phone.openTripAccess());

  return (
    <View style={{ flex: 1, backgroundColor: color.bg }}>
      <StatusBar style="dark" />
      <MoodBlock mood={{ ...GREEN, face: done ? "delighted" : "expectant", line: null, headline: done ? S.trip.done : S.trip.ask }} label={S.trip.label} height={190} inset={insets.top} onBack={leave} backLabel={S.back} />
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ flexGrow: 1, padding: space(3.5), paddingBottom: space(3.5) + insets.bottom, gap: space(4) }}>
        <View style={{ flex: 1, justifyContent: "center" }}>
          <Preview trip={status.trip} />
        </View>
        {done ? null : (
          <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", justifyContent: "center", gap: space(1.5) }}>
            {S.trip.clicks.map((c, i) => (
              <View key={`${c}-${i}`} style={{ flexDirection: "row", alignItems: "center", gap: space(1.5) }}>
                {i > 0 ? <Text style={{ color: color.dim, fontFamily: font.medium, ...type.sub }}>{S.trip.then}</Text> : null}
                <Text style={{ color: color.text, fontFamily: font.medium, ...type.sub, backgroundColor: color.raised, borderRadius: radius.control, paddingHorizontal: space(2), paddingVertical: space(1) }}>{c}</Text>
              </View>
            ))}
          </View>
        )}
        <View style={{ gap: space(1), width: "100%", maxWidth: 420, alignSelf: "center" }}>
          <Pressable onPress={act} accessibilityRole="button" style={({ pressed }) => ({ backgroundColor: GREEN.fill, borderRadius: radius.field, paddingVertical: space(3), alignItems: "center", opacity: pressed ? 0.85 : 1 })}>
            <Text style={{ color: GREEN.ink, fontFamily: font.heavy, ...type.body }}>{done ? S.trip.next_ : S.trip.allow}</Text>
          </Pressable>
          {done ? null : (
            <Pressable onPress={leave} accessibilityRole="button" style={{ alignItems: "center", paddingVertical: space(2) }}>
              <Text style={{ color: color.sub, fontFamily: font.medium, ...type.body }}>{S.trip.later}</Text>
            </Pressable>
          )}
        </View>
      </ScrollView>
    </View>
  );
}
