import { type ComponentRef, useEffect, useMemo, useRef, useState } from "react";
import { Linking, Pressable, Text, View, type LayoutChangeEvent } from "react-native";
import { ScrollView } from "react-native-gesture-handler";

import { distanceWords, parsePlaces, type Place } from "../places";
import { S } from "../strings";
import { color, font, radius, space, type } from "../tokens";
import { Chip } from "./Ask";
import { PlacesMap } from "./PlacesMap";

const small = { color: color.sub, fontFamily: font.medium, ...type.small } as const;
const WIDE = 560;
const MAP_NARROW = 240;
const MAP_WIDE = 360;
const GAP = space(3);
const CARD_MAX = 320;

const open = (url: string) => void Linking.openURL(url).catch(() => undefined);

function Badge({ n, on }: { n: number; on: boolean }) {
  return (
    <View style={{ width: 26, height: 26, borderRadius: 13, alignItems: "center", justifyContent: "center", backgroundColor: on ? color.attention : color.press }}>
      <Text style={{ color: on ? color.attentionInk : color.text, fontFamily: font.heavy, ...type.small, lineHeight: 16 }}>{n}</Text>
    </View>
  );
}

function Meta({ p }: { p: Place }) {
  const parts = [distanceWords(p), p.price, p.hours].filter(Boolean);
  if (!parts.length) return null;
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", columnGap: space(3), rowGap: space(0.5) }}>
      {parts.map((t, i) => (
        <Text key={i} style={{ color: i === 0 && distanceWords(p) ? color.text : color.sub, fontFamily: font.medium, ...type.sub }}>
          {t}
        </Text>
      ))}
    </View>
  );
}

function Card({ p, n, on, width, onPress }: { p: Place; n: number; on: boolean; width?: number; onPress: () => void }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={S.places.pin(n, p.name)}
      accessibilityState={{ selected: on }}
      style={{
        width,
        backgroundColor: color.raised,
        borderRadius: radius.card,
        borderWidth: 1.5,
        borderColor: on ? color.attention : color.hisLine,
        padding: space(3.5),
        gap: space(2.5),
      }}
    >
      <View style={{ flexDirection: "row", alignItems: "center", gap: space(2.5) }}>
        <Badge n={n} on={on} />
        <Text numberOfLines={2} style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.heavy, ...type.body }}>
          {p.name}
        </Text>
      </View>
      {p.kind ? (
        <View style={{ flexDirection: "row" }}>
          <View style={{ backgroundColor: color.press, borderRadius: radius.control, paddingHorizontal: space(2.5), paddingVertical: space(0.75) }}>
            <Text style={{ color: color.sub, fontFamily: font.medium, ...type.small }}>{p.kind}</Text>
          </View>
        </View>
      ) : null}
      {p.note ? (
        <Text numberOfLines={2} style={{ color: color.sub, fontFamily: font.regular, ...type.sub }}>
          {p.note}
        </Text>
      ) : null}
      <Meta p={p} />
      <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: space(2), marginTop: "auto" }}>
        <Chip label={S.places.open} onBubble onPress={() => open(p.mapsUrl)} />
        {p.site ? (
          <Pressable onPress={() => open(p.site)} accessibilityRole="link" hitSlop={space(2)}>
            <Text style={{ ...small, color: color.text, textDecorationLine: "underline" }}>{S.places.website}</Text>
          </Pressable>
        ) : null}
      </View>
    </Pressable>
  );
}

/** Where to go: one map with a pin per place, and a card per place tied to it. Tapping either highlights the other. */
export function PlacesCard({ b }: { b: Record<string, unknown> }) {
  const data = useMemo(() => parsePlaces(b), [b]);
  const [width, setWidth] = useState(0);
  const [selected, setSelected] = useState(0);
  const strip = useRef<ComponentRef<typeof ScrollView>>(null);
  const list = useRef<ComponentRef<typeof ScrollView>>(null);
  const rows = useRef<number[]>([]);
  const { places, origin, title } = data;
  const mapped = places.some((p) => p.point) || origin != null;
  const wide = width >= WIDE;
  const cardWidth = Math.min(CARD_MAX, Math.max(220, Math.round(width * 0.8)));

  useEffect(() => {
    setSelected(0);
  }, [places.length]);

  const pick = (i: number, scroll: boolean) => {
    setSelected(i);
    if (!scroll) return;
    if (wide) list.current?.scrollTo({ y: Math.max(0, (rows.current[i] ?? 0) - space(1)), animated: true });
    else strip.current?.scrollTo({ x: i * (cardWidth + GAP), animated: true });
  };

  if (!places.length) return null;
  const map = mapped ? <PlacesMap places={places} origin={origin} selected={selected} onSelect={(i) => pick(i, true)} height={wide ? MAP_WIDE : MAP_NARROW} /> : null;
  const cards = places.map((p, i) => <Card key={i} p={p} n={i + 1} on={i === selected} width={wide || !mapped ? undefined : cardWidth} onPress={() => pick(i, false)} />);

  return (
    <View onLayout={(e: LayoutChangeEvent) => setWidth(Math.round(e.nativeEvent.layout.width))} style={{ gap: space(3), width: "100%", maxWidth: 720, minWidth: 0 }}>
      {title ? <Text style={{ color: color.text, fontFamily: font.display, ...type.title }}>{title}</Text> : null}
      {width === 0 ? null : wide && map ? (
        <View style={{ flexDirection: "row", gap: GAP, alignItems: "flex-start" }}>
          <View style={{ flex: 11, minWidth: 0 }}>{map}</View>
          <ScrollView ref={list} style={{ flex: 9, minWidth: 0, height: MAP_WIDE }} nestedScrollEnabled showsVerticalScrollIndicator={false} contentContainerStyle={{ gap: GAP }}>
            {places.map((p, i) => (
              <View key={i} onLayout={(e: LayoutChangeEvent) => (rows.current[i] = e.nativeEvent.layout.y)}>
                <Card p={p} n={i + 1} on={i === selected} onPress={() => pick(i, false)} />
              </View>
            ))}
          </ScrollView>
        </View>
      ) : map ? (
        <>
          {map}
          <ScrollView
            ref={strip}
            horizontal
            showsHorizontalScrollIndicator={false}
            snapToInterval={cardWidth + GAP}
            decelerationRate="fast"
            contentContainerStyle={{ gap: GAP, paddingRight: GAP }}
            onMomentumScrollEnd={(e) => setSelected(Math.min(places.length - 1, Math.round(e.nativeEvent.contentOffset.x / (cardWidth + GAP))))}
          >
            {cards}
          </ScrollView>
        </>
      ) : (
        <View style={{ gap: GAP }}>{cards}</View>
      )}
    </View>
  );
}
