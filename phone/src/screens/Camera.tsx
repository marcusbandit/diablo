import { router } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useRef, useState } from "react";
import { ActivityIndicator, Image, LayoutAnimation, Modal, Pressable, Text, View, useWindowDimensions } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { fit, useCameraFeed, type Feed, type Why } from "../camera";
import { useLayout } from "../posture";
import { fonts, size, sp, useTheme } from "../theme";
import { Icon } from "../ui/Icon";
import { Big, IconButton } from "../ui/parts";

const T = {
  title: "Camera",
  open: "Open camera",
  back: "Back",
  full: "Show full screen",
  close: "Close full screen",
  waking: "Waiting for the camera.",
  away: (host: string) => `${host} isn't answering, so there's no picture.`,
  itsBox: "The camera's computer",
  unplugged: "The camera is unplugged.",
  failed: "The camera stopped, so the app is trying again.",
  hub: "Can't reach the hub.",
};

function line(why: Why, host: string): string {
  if (why === "away") return T.away(host || T.itsBox);
  if (why === "unplugged") return T.unplugged;
  if (why === "failed") return T.failed;
  if (why === "hub") return T.hub;
  return T.waking;
}

const WARN = "#e9b44c";

const glide = () => LayoutAnimation.configureNext(LayoutAnimation.create(240, LayoutAnimation.Types.easeInEaseOut, LayoutAnimation.Properties.scaleXY));

type Rect = { x: number; y: number; width: number; height: number };

/** The two frame layers, the one on show on top; the state over them while frames do not come. */
function Frames({ feed, big = false }: { feed: Feed; big?: boolean }) {
  const shade = feed.trouble && feed.drawn;
  return (
    <View style={{ flex: 1, backgroundColor: "#000" }}>
      {feed.slots.map((slot, i) =>
        slot ? (
          <Image
            key={i}
            source={slot.source}
            resizeMode="contain"
            fadeDuration={0}
            onLoad={() => feed.onLoad(i as 0 | 1)}
            onError={() => feed.onError(i as 0 | 1)}
            accessibilityIgnoresInvertColors
            style={{ position: "absolute", left: 0, top: 0, right: 0, bottom: 0, opacity: feed.shown === i ? 1 : 0, zIndex: feed.shown === i ? 1 : 0 }}
          />
        ) : null,
      )}
      {feed.trouble ? (
        <View
          pointerEvents="none"
          style={{ position: "absolute", left: 0, top: 0, right: 0, bottom: 0, zIndex: 2, alignItems: "center", justifyContent: "center", gap: sp(3), padding: sp(5), backgroundColor: shade ? "rgba(0,0,0,0.55)" : "transparent" }}
        >
          {feed.trouble === "waking" ? <ActivityIndicator color="#bbb" /> : null}
          {feed.trouble === "waking" ? null : <Icon name="offline" size={28} color={WARN} />}
          <Text accessibilityLiveRegion="polite" style={{ fontFamily: fonts.titles, fontSize: big ? size.normal : 15, fontWeight: "500", color: feed.trouble === "waking" ? "#bbb" : WARN, textAlign: "center" }}>
            {line(feed.trouble, feed.host)}
          </Text>
        </View>
      ) : null}
    </View>
  );
}

/**
 * The room camera, live. A book fold keeps it on the right half and a tabletop fold above the
 * hinge, so nothing sits on the crease; a tap shows it full screen, back or the cross closes that.
 */
export function Camera() {
  const { c, dark } = useTheme();
  const insets = useSafeAreaInsets();
  const { width, height } = useWindowDimensions();
  const layout = useLayout(false);
  const feed = useCameraFeed();
  const [full, setFull] = useState(false);
  const [area, setArea] = useState({ width: 0, height: 0 });
  const fold = layout.posture.fold;
  const region: Rect =
    layout.mode === "book" && fold
      ? { x: fold.right, y: 0, width: width - fold.right, height }
      : layout.seam
        ? { x: 0, y: 0, width, height: layout.seam.top }
        : { x: 0, y: 0, width, height };
  const last = useRef(region);
  const was = last.current;
  if (was.x !== region.x || was.width !== region.width || was.height !== region.height) glide();
  last.current = region;

  const pad = sp(4);
  const bottomInset = layout.seam ? 0 : insets.bottom;
  const box = fit(area.width - pad * 2, area.height - pad - bottomInset, feed.ratio);
  const fullBox = fit(region.width, region.height, feed.ratio);
  const below = layout.seam ? { top: layout.seam.bottom, height: height - layout.seam.bottom } : null;

  return (
    <View style={{ flex: 1, backgroundColor: c.bg }}>
      <StatusBar style={dark ? "light" : "dark"} hidden={full} />
      <View style={{ position: "absolute", left: region.x, top: region.y, width: region.width, height: region.height }}>
        <View style={{ paddingTop: insets.top, flexDirection: "row", alignItems: "center", gap: sp(2), paddingHorizontal: sp(2), minHeight: 56 + insets.top }}>
          <IconButton icon="back" label={T.back} onPress={() => (router.canGoBack() ? router.back() : router.replace("/"))} />
          <Big style={{ fontSize: 22 }}>{T.title}</Big>
        </View>
        <View style={{ flex: 1, alignItems: "center", justifyContent: "center" }} onLayout={(e) => setArea({ width: e.nativeEvent.layout.width, height: e.nativeEvent.layout.height })}>
          {box.width > 0 ? (
            <Pressable
              onPress={() => setFull(true)}
              accessibilityRole="imagebutton"
              accessibilityLabel={T.full}
              style={{ width: box.width, height: box.height, marginBottom: bottomInset, backgroundColor: "#000", borderWidth: 1, borderColor: c.line }}
            >
              {full ? null : <Frames feed={feed} />}
            </Pressable>
          ) : null}
        </View>
      </View>
      <Modal visible={full} animationType="fade" statusBarTranslucent navigationBarTranslucent supportedOrientations={["portrait", "landscape"]} onRequestClose={() => setFull(false)}>
        <Pressable onPress={() => setFull(false)} accessibilityLabel={T.close} style={{ flex: 1, backgroundColor: "#000" }}>
          <View style={{ position: "absolute", left: region.x + (region.width - fullBox.width) / 2, top: region.y + (region.height - fullBox.height) / 2, width: fullBox.width, height: fullBox.height }}>
            <Frames feed={feed} big />
          </View>
          <View
            pointerEvents="box-none"
            style={
              below
                ? { position: "absolute", left: 0, right: 0, top: below.top, height: below.height, alignItems: "center", justifyContent: "center" }
                : { position: "absolute", top: insets.top + sp(3), left: region.x + region.width - 44 - sp(3) - insets.right }
            }
          >
            <Pressable
              onPress={() => setFull(false)}
              accessibilityRole="button"
              accessibilityLabel={T.close}
              hitSlop={sp(2)}
              style={({ pressed }) => ({ width: 44, height: 44, alignItems: "center", justifyContent: "center", backgroundColor: pressed ? "rgba(255,255,255,0.25)" : "rgba(0,0,0,0.45)" })}
            >
              <Icon name="close" size={24} color="#fff" />
            </Pressable>
          </View>
        </Pressable>
      </Modal>
    </View>
  );
}
