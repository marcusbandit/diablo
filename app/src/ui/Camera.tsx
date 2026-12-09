import { useState } from "react";
import { ActivityIndicator, Image, Pressable, Text, View } from "react-native";
import Svg, { Circle, Line, Rect } from "react-native-svg";

import { fit, type Feed, type Vision, type Why } from "../camera";
import { BONES, chip, SEEN } from "../cameraState";
import { S } from "../strings";
import { color, font, space, type } from "../tokens";
import { Figure, Power } from "./Icon";

export function troubleLine(why: Why, host: string): string {
  if (why === "away") return S.camera.away(host || S.camera.itsBox);
  if (why === "unplugged") return S.camera.unplugged;
  if (why === "failed") return S.camera.failed;
  if (why === "hub") return S.camera.hub;
  if (why === "off") return S.camera.off;
  return S.camera.waking;
}

/** The two frame layers, the one on show on top; the state over them while frames do not come. */
export function Frames({ feed, fill = false, sight = false }: { feed: Feed; fill?: boolean; sight?: boolean }) {
  if (feed.off) return <Off feed={feed} fill={fill} />;
  const shade = feed.trouble && feed.drawn;
  return (
    <View style={{ flex: 1, backgroundColor: "#000" }}>
      {sight && !feed.trouble ? <Sight vision={feed.vision} ratio={feed.ratio} /> : null}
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
          style={{ position: "absolute", left: 0, top: 0, right: 0, bottom: 0, zIndex: 2, alignItems: "center", justifyContent: "center", gap: space(3), padding: space(5), backgroundColor: shade ? "rgba(0,0,0,0.55)" : "transparent" }}
        >
          {feed.trouble === "waking" ? <ActivityIndicator color={color.sub} /> : null}
          <Text style={{ color: feed.trouble === "waking" ? color.sub : color.attention, fontFamily: font.body, ...(fill ? type.body : type.sub), textAlign: "center" }} accessibilityLiveRegion="polite">
            {troubleLine(feed.trouble, feed.host)}
          </Text>
        </View>
      ) : null}
    </View>
  );
}

/** The camera turned off: no picture, and the one button that turns it back on. */
function Off({ feed, fill }: { feed: Feed; fill: boolean }) {
  const big = fill ? 88 : 72;
  return (
    <View style={{ flex: 1, backgroundColor: "#000", alignItems: "center", justifyContent: "center", gap: space(4), padding: space(5) }}>
      <Pressable
        onPress={() => feed.setOn(true)}
        accessibilityRole="button"
        accessibilityLabel={S.camera.turnOn}
        hitSlop={space(2)}
        style={({ pressed }) => ({ width: big, height: big, borderRadius: big / 2, alignItems: "center", justifyContent: "center", backgroundColor: pressed ? color.sub : color.attention })}
      >
        <Power ink={color.attentionInk} size={fill ? 38 : 32} />
      </Pressable>
      <Text style={{ color: color.sub, fontFamily: font.body, ...(fill ? type.body : type.sub), textAlign: "center" }} accessibilityLiveRegion="polite">
        {S.camera.off}
      </Text>
    </View>
  );
}

/** The round button that turns the room camera off, on the picture's corner. */
export function PowerToggle({ feed, style }: { feed: Feed; style?: object }) {
  if (feed.off) return null;
  return (
    <Pressable
      onPress={() => feed.setOn(false)}
      accessibilityRole="button"
      accessibilityLabel={S.camera.turnOff}
      hitSlop={space(2)}
      style={({ pressed }) => ({ zIndex: 3, width: 44, height: 44, borderRadius: 22, alignItems: "center", justifyContent: "center", backgroundColor: pressed ? "rgba(255,255,255,0.25)" : "rgba(0,0,0,0.45)", ...style })}
    >
      <Power ink="#fff" />
    </Pressable>
  );
}

let sightShown = true;

/** Whether the pose overlay is on; it stays as he left it until the app closes. */
export function useSight(): [boolean, () => void] {
  const [on, setOn] = useState(sightShown);
  return [on, () => setOn((x) => (sightShown = !x))];
}

/** The round button that turns the pose overlay on and off. */
export function SightToggle({ on, onPress, style }: { on: boolean; onPress: () => void; style?: object }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="switch"
      accessibilityState={{ checked: on }}
      aria-checked={on}
      accessibilityLabel={on ? S.camera.overlayOff : S.camera.overlayOn}
      hitSlop={space(2)}
      style={({ pressed }) => ({ zIndex: 3, width: 44, height: 44, borderRadius: 22, alignItems: "center", justifyContent: "center", backgroundColor: pressed ? "rgba(255,255,255,0.25)" : on ? color.attention : "rgba(0,0,0,0.45)", ...style })}
    >
      <Figure ink={on ? color.attentionInk : "#fff"} />
    </Pressable>
  );
}

/** What the detector saw, drawn over the picture: each person's skeleton, a gesture, objects. */
export function Sight({ vision, ratio }: { vision: Vision | null; ratio: number }) {
  const [area, setArea] = useState({ width: 0, height: 0 });
  const box = fit(area.width, area.height, vision?.size ? vision.size[0] / vision.size[1] : ratio);
  const left = (area.width - box.width) / 2;
  const top = (area.height - box.height) / 2;
  const x = (v: number) => v * box.width;
  const y = (v: number) => v * box.height;
  return (
    <View pointerEvents="none" style={{ position: "absolute", left: 0, top: 0, right: 0, bottom: 0, zIndex: 2 }} onLayout={(e) => setArea({ width: e.nativeEvent.layout.width, height: e.nativeEvent.layout.height })}>
      {vision && box.width > 0 ? (
        <View style={{ position: "absolute", left, top, width: box.width, height: box.height }}>
          <Svg width={box.width} height={box.height}>
            {vision.objects.map((o, i) => (
              <Rect key={`o${i}`} x={x(o.box[0])} y={y(o.box[1])} width={x(o.box[2] - o.box[0])} height={y(o.box[3] - o.box[1])} stroke={color.sub} strokeOpacity={0.7} strokeWidth={1.5} strokeDasharray="4 4" fill="none" />
            ))}
            {vision.people.map((p) =>
              BONES.filter(([a, b]) => p.keypoints[a]?.[2] >= SEEN && p.keypoints[b]?.[2] >= SEEN).map(([a, b]) => (
                <Line key={`${p.id}-${a}-${b}`} x1={x(p.keypoints[a][0])} y1={y(p.keypoints[a][1])} x2={x(p.keypoints[b][0])} y2={y(p.keypoints[b][1])} stroke={color.attention} strokeWidth={3} strokeLinecap="round" />
              )),
            )}
            {vision.people.map((p) =>
              p.keypoints.map((k, i) => (k[2] >= SEEN ? <Circle key={`${p.id}-k${i}`} cx={x(k[0])} cy={y(k[1])} r={3.5} fill={color.text} stroke="#000" strokeOpacity={0.5} strokeWidth={1} /> : null)),
            )}
          </Svg>
          {vision.objects.map((o, i) => (
            <Text key={`l${i}`} numberOfLines={1} style={{ position: "absolute", left: x(o.box[0]) + 4, top: y(o.box[1]) + 2, color: color.sub, fontFamily: font.body, fontSize: 11 }}>
              {o.label}
            </Text>
          ))}
          {vision.people.map((p) => {
            const g = chip(p.gestures);
            if (!g) return null;
            return (
              <View key={`g${p.id}`} style={{ position: "absolute", left: x(p.box[0]), top: Math.max(0, y(p.box[1]) - 30), paddingHorizontal: space(2), paddingVertical: space(1), borderRadius: 12, backgroundColor: color.attention }}>
                <Text style={{ color: color.attentionInk, fontFamily: font.body, fontSize: 13 }}>{S.camera.gestures[g] ?? g}</Text>
              </View>
            );
          })}
        </View>
      ) : null}
    </View>
  );
}
