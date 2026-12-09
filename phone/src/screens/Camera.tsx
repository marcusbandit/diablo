import { router } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useRef, useState } from "react";
import { ActivityIndicator, Image, LayoutAnimation, Modal, Pressable, Text, View, useWindowDimensions } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import Svg, { Circle, Line, Rect as Box } from "react-native-svg";

import { fit, useCameraFeed, type Feed, type Vision, type Why } from "../camera";
import { BONES, chip, SEEN } from "../cameraState";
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
  overlayOn: "Show pose overlay",
  overlayOff: "Hide pose overlay",
  gestures: {
    hand_up_left: "Left hand up",
    hand_up_right: "Right hand up",
    both_hands_up: "Both hands up",
    wave_left: "Waving left hand",
    wave_right: "Waving right hand",
  } as Record<string, string>,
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

let sightShown = true;

/** What the detector saw, drawn over the picture: each person's skeleton, a gesture, objects. */
function Sight({ vision, ratio, accent }: { vision: Vision | null; ratio: number; accent: string }) {
  const [area, setArea] = useState({ width: 0, height: 0 });
  const box = fit(area.width, area.height, vision?.size ? vision.size[0] / vision.size[1] : ratio);
  const x = (v: number) => v * box.width;
  const y = (v: number) => v * box.height;
  return (
    <View pointerEvents="none" style={{ position: "absolute", left: 0, top: 0, right: 0, bottom: 0, zIndex: 2 }} onLayout={(e) => setArea({ width: e.nativeEvent.layout.width, height: e.nativeEvent.layout.height })}>
      {vision && box.width > 0 ? (
        <View style={{ position: "absolute", left: (area.width - box.width) / 2, top: (area.height - box.height) / 2, width: box.width, height: box.height }}>
          <Svg width={box.width} height={box.height}>
            {vision.objects.map((o, i) => (
              <Box key={`o${i}`} x={x(o.box[0])} y={y(o.box[1])} width={x(o.box[2] - o.box[0])} height={y(o.box[3] - o.box[1])} stroke="#bbb" strokeOpacity={0.7} strokeWidth={1.5} strokeDasharray="4 4" fill="none" />
            ))}
            {vision.people.map((p) =>
              BONES.filter(([a, b]) => p.keypoints[a]?.[2] >= SEEN && p.keypoints[b]?.[2] >= SEEN).map(([a, b]) => (
                <Line key={`${p.id}-${a}-${b}`} x1={x(p.keypoints[a][0])} y1={y(p.keypoints[a][1])} x2={x(p.keypoints[b][0])} y2={y(p.keypoints[b][1])} stroke={accent} strokeWidth={3} strokeLinecap="round" />
              )),
            )}
            {vision.people.map((p) =>
              p.keypoints.map((k, i) => (k[2] >= SEEN ? <Circle key={`${p.id}-k${i}`} cx={x(k[0])} cy={y(k[1])} r={3.5} fill="#fff" stroke="#000" strokeOpacity={0.5} strokeWidth={1} /> : null)),
            )}
          </Svg>
          {vision.objects.map((o, i) => (
            <Text key={`l${i}`} numberOfLines={1} style={{ position: "absolute", left: x(o.box[0]) + 4, top: y(o.box[1]) + 2, color: "#bbb", fontFamily: fonts.titles, fontSize: 11 }}>
              {o.label}
            </Text>
          ))}
          {vision.people.map((p) => {
            const g = chip(p.gestures);
            if (!g) return null;
            return (
              <View key={`g${p.id}`} style={{ position: "absolute", left: x(p.box[0]), top: Math.max(0, y(p.box[1]) - 30), paddingHorizontal: sp(2), paddingVertical: sp(1), backgroundColor: accent }}>
                <Text style={{ color: "#fff", fontFamily: fonts.titles, fontSize: 13, fontWeight: "500" }}>{T.gestures[g] ?? g}</Text>
              </View>
            );
          })}
        </View>
      ) : null}
    </View>
  );
}

/** The button that turns the pose overlay on and off. */
function SightToggle({ on, onPress, accent }: { on: boolean; onPress: () => void; accent: string }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="switch"
      accessibilityState={{ checked: on }}
      aria-checked={on}
      accessibilityLabel={on ? T.overlayOff : T.overlayOn}
      hitSlop={sp(2)}
      style={({ pressed }) => ({ width: 44, height: 44, alignItems: "center", justifyContent: "center", backgroundColor: pressed ? "rgba(255,255,255,0.25)" : on ? accent : "rgba(0,0,0,0.45)" })}
    >
      <Icon name="pose" size={24} color="#fff" />
    </Pressable>
  );
}

/** The two frame layers, the one on show on top; the state over them while frames do not come. */
function Frames({ feed, big = false, sight = false, accent = "#fff" }: { feed: Feed; big?: boolean; sight?: boolean; accent?: string }) {
  const shade = feed.trouble && feed.drawn;
  return (
    <View style={{ flex: 1, backgroundColor: "#000" }}>
      {sight && !feed.trouble ? <Sight vision={feed.vision} ratio={feed.ratio} accent={accent} /> : null}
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
  const [sight, setSight] = useState(sightShown);
  const toggleSight = () => setSight((x) => (sightShown = !x));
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
              {full ? null : <Frames feed={feed} sight={sight} accent={c.accent} />}
              {full ? null : (
                <View style={{ position: "absolute", top: sp(2), right: sp(2), zIndex: 3 }}>
                  <SightToggle on={sight} onPress={toggleSight} accent={c.accent} />
                </View>
              )}
            </Pressable>
          ) : null}
        </View>
      </View>
      <Modal visible={full} animationType="fade" statusBarTranslucent navigationBarTranslucent supportedOrientations={["portrait", "landscape"]} onRequestClose={() => setFull(false)}>
        <Pressable onPress={() => setFull(false)} accessibilityLabel={T.close} style={{ flex: 1, backgroundColor: "#000" }}>
          <View style={{ position: "absolute", left: region.x + (region.width - fullBox.width) / 2, top: region.y + (region.height - fullBox.height) / 2, width: fullBox.width, height: fullBox.height }}>
            <Frames feed={feed} big sight={sight} accent={c.accent} />
          </View>
          <View
            pointerEvents="box-none"
            style={
              below
                ? { position: "absolute", left: 0, right: 0, top: below.top, height: below.height, alignItems: "center", justifyContent: "center" }
                : { position: "absolute", top: insets.top + sp(3), left: region.x + region.width - 88 - sp(5) - insets.right }
            }
          >
            <View style={{ flexDirection: "row", gap: below ? sp(3) : sp(2) }}>
              <SightToggle on={sight} onPress={toggleSight} accent={c.accent} />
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
          </View>
        </Pressable>
      </Modal>
    </View>
  );
}
