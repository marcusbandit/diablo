import { ActivityIndicator, Image, Text, View } from "react-native";

import type { Feed, Why } from "../camera";
import { S } from "../strings";
import { color, font, space, type } from "../tokens";

export function troubleLine(why: Why, host: string): string {
  if (why === "away") return S.camera.away(host || S.camera.itsBox);
  if (why === "unplugged") return S.camera.unplugged;
  if (why === "failed") return S.camera.failed;
  if (why === "hub") return S.camera.hub;
  return S.camera.waking;
}

/** The two frame layers, the one on show on top; the state over them while frames do not come. */
export function Frames({ feed, fill = false }: { feed: Feed; fill?: boolean }) {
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
