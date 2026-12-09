import { router } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useState } from "react";
import { Modal, Pressable, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { fit, useCameraFeed } from "../src/camera";
import { doing, needsYou } from "../src/engine/derive";
import { mood } from "../src/mood";
import { MoodBlock } from "../src/MoodBlock";
import { S } from "../src/strings";
import { color, radius, space } from "../src/tokens";
import { Frames, PowerToggle, SightToggle, useSight } from "../src/ui/Camera";
import { Cross } from "../src/ui/Icon";
import { useEngine } from "../src/useEngine";
import { cause } from "../src/engine/hubload";

const back = () => (router.canGoBack() ? router.back() : router.replace("/"));

/** The room camera, live, as large as the page allows; a tap shows it full screen. */
export default function Camera() {
  const insets = useSafeAreaInsets();
  const s = useEngine((x) => x);
  const m = mood(doing(s, false), needsYou(s), s.link, cause(s.hubWatch, Date.now()));
  const feed = useCameraFeed();
  const [full, setFull] = useState(false);
  const [sight, toggleSight] = useSight();
  const [area, setArea] = useState({ width: 0, height: 0 });
  const pad = space(3.5);
  const box = fit(area.width - pad * 2, area.height - pad * 2 - insets.bottom, feed.ratio);

  return (
    <View style={{ flex: 1, backgroundColor: color.bg }}>
      <StatusBar style={m.fill === color.attention ? "dark" : "light"} hidden={full} />
      <MoodBlock mood={{ ...m, headline: feed.off ? S.camera.off : S.camera.title }} label={S.backToDen} height={118} inset={insets.top} onBack={back} backLabel={S.backToDen} />
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center" }} onLayout={(e) => setArea({ width: e.nativeEvent.layout.width, height: e.nativeEvent.layout.height })}>
        {box.width > 0 ? (
          <Pressable
            onPress={() => setFull(true)}
            disabled={feed.off}
            accessibilityRole="imagebutton"
            accessibilityLabel={S.camera.full}
            style={{ width: box.width, height: box.height, marginBottom: insets.bottom, borderRadius: radius.card, overflow: "hidden", backgroundColor: "#000" }}
          >
            {full ? null : <Frames feed={feed} sight={sight} />}
            {full ? null : <PowerToggle feed={feed} style={{ position: "absolute", top: space(2), left: space(2) }} />}
            {full || feed.off ? null : <SightToggle on={sight} onPress={toggleSight} style={{ position: "absolute", top: space(2), right: space(2) }} />}
          </Pressable>
        ) : null}
      </View>
      <Modal visible={full} animationType="fade" statusBarTranslucent navigationBarTranslucent supportedOrientations={["portrait", "landscape"]} onRequestClose={() => setFull(false)}>
        <Pressable onPress={() => setFull(false)} accessibilityLabel={S.camera.close} style={{ flex: 1, backgroundColor: "#000" }}>
          <Frames feed={feed} fill sight={sight} />
          <PowerToggle feed={feed} style={{ position: "absolute", top: insets.top + space(3), left: insets.left + space(3) }} />
          {feed.off ? null : <SightToggle on={sight} onPress={toggleSight} style={{ position: "absolute", top: insets.top + space(3), right: insets.right + space(3) + 44 + space(3) }} />}
          <Pressable
            onPress={() => setFull(false)}
            accessibilityRole="button"
            accessibilityLabel={S.camera.close}
            hitSlop={space(2)}
            style={({ pressed }) => ({ position: "absolute", zIndex: 3, top: insets.top + space(3), right: insets.right + space(3), width: 44, height: 44, borderRadius: 22, alignItems: "center", justifyContent: "center", backgroundColor: pressed ? "rgba(255,255,255,0.25)" : "rgba(0,0,0,0.45)" })}
          >
            <Cross ink="#fff" size={16} />
          </Pressable>
        </Pressable>
      </Modal>
    </View>
  );
}
