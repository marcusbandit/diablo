import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Image, Platform, Pressable, Text, View } from "react-native";
import { Gesture, GestureDetector } from "react-native-gesture-handler";
import Animated, { runOnJS, useAnimatedStyle, useReducedMotion, useSharedValue, withTiming } from "react-native-reanimated";
import Svg, { Path } from "react-native-svg";

import { attribution, clampZoom, fit, keep, reveal, tilesFor, unit, zoomAbout, type Place, type Point, type View as MapView } from "../places";
import { S } from "../strings";
import { color, font, motion, radius, space, state, type } from "../tokens";

const PIN = 28;
const PIN_SELECTED = 34;
const ORIGIN = 18;
const PAD = 44;
const WEB = Platform.OS === "web";
const HALO = "rgba(127,179,212,0.28)";

type Props = {
  places: Place[];
  origin: (Point & { label: string }) | null;
  selected: number | null;
  onSelect: (index: number) => void;
  height: number;
};

function Icon({ d, size = 18 }: { d: string; size?: number }) {
  return (
    <Svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color.text} strokeWidth={2.2} strokeLinecap="round" strokeLinejoin="round">
      <Path d={d} />
    </Svg>
  );
}

function Tool({ label, d, onPress }: { label: string; d: string; onPress: () => void }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={label}
      style={({ pressed }) => ({ width: 36, height: 36, borderRadius: radius.control, backgroundColor: color.raised, borderWidth: 1, borderColor: color.hisLine, alignItems: "center", justifyContent: "center", opacity: pressed ? 0.7 : 1 })}
    >
      <Icon d={d} />
    </Pressable>
  );
}

type Pinned = { index: number; place: Place; u: { x: number; y: number } };

function PinView({ item, cx, cy, zoom, w, h, selected, onSelect }: { item: Pinned; cx: { value: number }; cy: { value: number }; zoom: { value: number }; w: number; h: number; selected: boolean; onSelect: (i: number) => void }) {
  const place = useAnimatedStyle(() => {
    const size = 256 * 2 ** zoom.value;
    return { transform: [{ translateX: (item.u.x - cx.value) * size + w / 2 }, { translateY: (item.u.y - cy.value) * size + h / 2 }] };
  });
  const r = selected ? PIN_SELECTED : PIN;
  return (
    <Animated.View style={[{ position: "absolute", left: 0, top: 0, width: 0, height: 0, zIndex: selected ? 3 : 2 }, place]}>
      <Pressable
        onPress={() => onSelect(item.index)}
        accessibilityRole="button"
        accessibilityLabel={S.places.pin(item.index + 1, item.place.name)}
        accessibilityState={{ selected }}
        hitSlop={8}
        style={{
          position: "absolute",
          left: -r / 2,
          top: -r / 2,
          width: r,
          height: r,
          borderRadius: r / 2,
          alignItems: "center",
          justifyContent: "center",
          backgroundColor: selected ? color.attention : color.raised,
          borderWidth: 2,
          borderColor: selected ? color.attentionInk : color.text,
        }}
      >
        <Text style={{ color: selected ? color.attentionInk : color.text, fontFamily: font.heavy, ...type.small, lineHeight: 16 }}>{item.index + 1}</Text>
      </Pressable>
    </Animated.View>
  );
}

function OriginView({ u, cx, cy, zoom, w, h, label }: { u: { x: number; y: number }; cx: { value: number }; cy: { value: number }; zoom: { value: number }; w: number; h: number; label: string }) {
  const place = useAnimatedStyle(() => {
    const size = 256 * 2 ** zoom.value;
    return { transform: [{ translateX: (u.x - cx.value) * size + w / 2 }, { translateY: (u.y - cy.value) * size + h / 2 }] };
  });
  return (
    <Animated.View pointerEvents="none" accessible accessibilityLabel={label || S.places.you} style={[{ position: "absolute", left: 0, top: 0, width: 0, height: 0, zIndex: 1 }, place]}>
      <View style={{ position: "absolute", left: -ORIGIN * 1.2, top: -ORIGIN * 1.2, width: ORIGIN * 2.4, height: ORIGIN * 2.4, borderRadius: ORIGIN * 1.2, backgroundColor: HALO }} />
      <View style={{ position: "absolute", left: -ORIGIN / 2, top: -ORIGIN / 2, width: ORIGIN, height: ORIGIN, borderRadius: ORIGIN / 2, backgroundColor: state.listening, borderWidth: 3, borderColor: color.text }} />
    </Animated.View>
  );
}

/** A map of numbered pins on dark tiles: drag to pan, pinch to zoom, double tap to zoom in. A selected place is kept in view. */
export function PlacesMap({ places, origin, selected, onSelect, height }: Props) {
  const reduce = useReducedMotion();
  const [size, setSize] = useState({ w: 0, h: 0 });
  const [view, setView] = useState<MapView | null>(null);
  const cx = useSharedValue(0.5);
  const cy = useSharedValue(0.5);
  const zoom = useSharedValue(3);
  const bx = useSharedValue(0.5);
  const by = useSharedValue(0.5);
  const bz = useSharedValue(3);
  const sx = useSharedValue(0);
  const sy = useSharedValue(0);
  const sz = useSharedValue(0);
  const sux = useSharedValue(0);
  const suy = useSharedValue(0);
  const live = useRef<MapView | null>(null);
  const box = useRef<HTMLElement | null>(null);

  const points = useMemo(() => {
    const out: Point[] = places.flatMap((p) => (p.point ? [p.point] : []));
    if (origin) out.push(origin);
    return out;
  }, [places, origin]);
  const pins = useMemo<Pinned[]>(() => places.flatMap((place, index) => (place.point ? [{ index, place, u: unit(place.point) }] : [])), [places]);
  const home = useMemo(() => (origin ? unit(origin) : null), [origin]);
  const pointsKey = points.map((p) => `${p.lat},${p.lon}`).join("|");

  const set = useCallback(
    (v: MapView) => {
      live.current = v;
      cx.value = v.cx;
      cy.value = v.cy;
      zoom.value = v.zoom;
      bx.value = v.cx;
      by.value = v.cy;
      bz.value = v.zoom;
      setView(v);
    },
    [bx, by, bz, cx, cy, zoom],
  );

  useEffect(() => {
    if (size.w > 0 && size.h > 0) set(fit(points, size.w, size.h, PAD));
  }, [pointsKey, size.w, size.h]);

  const commit = useCallback(
    (x: number, y: number, z: number) => {
      set(keep({ cx: x, cy: y, zoom: clampZoom(z) }));
    },
    [set],
  );

  useLayoutEffect(() => {
    if (!view) return;
    bx.value = view.cx;
    by.value = view.cy;
    bz.value = view.zoom;
  }, [view, bx, by, bz]);

  const glide = useCallback(
    (to: MapView) => {
      const done = (finished?: boolean) => {
        "worklet";
        if (finished) runOnJS(commit)(to.cx, to.cy, to.zoom);
      };
      if (reduce) {
        commit(to.cx, to.cy, to.zoom);
        return;
      }
      const timing = { duration: motion.glide };
      cx.value = withTiming(to.cx, timing);
      cy.value = withTiming(to.cy, timing);
      zoom.value = withTiming(to.zoom, timing, done);
    },
    [commit, cx, cy, reduce, zoom],
  );

  const now = (): MapView => live.current ?? { cx: cx.value, cy: cy.value, zoom: zoom.value };

  useEffect(() => {
    if (selected == null || !view || !size.w) return;
    const p = places[selected]?.point;
    if (!p) return;
    const next = reveal(now(), p, size.w, size.h, PAD);
    if (next !== now()) glide(next);
  }, [selected]);

  const step = (steps: number) => glide(keep(zoomAbout(now(), steps, size.w / 2, size.h / 2, size.w, size.h)));
  const refit = () => glide(fit(points, size.w, size.h, PAD));

  useEffect(() => {
    if (!WEB) return;
    const el = box.current;
    if (!el) return;
    const wheel = (e: WheelEvent) => {
      if (!e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      const r = el.getBoundingClientRect();
      const dir = e.deltaY < 0 ? 1 : -1;
      glide(keep(zoomAbout(now(), dir, e.clientX - r.left, e.clientY - r.top, size.w, size.h)));
    };
    el.addEventListener("wheel", wheel, { passive: false });
    return () => el.removeEventListener("wheel", wheel);
  }, [size.w, size.h, glide]);

  const w = size.w;
  const h = size.h;
  const gesture = useMemo(() => {
    const pan = Gesture.Pan()
      .maxPointers(1)
      .minDistance(3)
      .onBegin(() => {
        sx.value = cx.value;
        sy.value = cy.value;
      })
      .onUpdate((e) => {
        const s = 256 * 2 ** zoom.value;
        cx.value = sx.value - e.translationX / s;
        cy.value = sy.value - e.translationY / s;
      })
      .onEnd(() => {
        runOnJS(commit)(cx.value, cy.value, zoom.value);
      });
    const pinch = Gesture.Pinch()
      .onBegin((e) => {
        sz.value = zoom.value;
        const s = 256 * 2 ** zoom.value;
        sux.value = cx.value + (e.focalX - w / 2) / s;
        suy.value = cy.value + (e.focalY - h / 2) / s;
      })
      .onUpdate((e) => {
        const z = Math.max(3, Math.min(17, sz.value + Math.log2(e.scale)));
        const s = 256 * 2 ** z;
        zoom.value = z;
        cx.value = sux.value - (e.focalX - w / 2) / s;
        cy.value = suy.value - (e.focalY - h / 2) / s;
      })
      .onEnd(() => {
        runOnJS(commit)(cx.value, cy.value, zoom.value);
      });
    const twice = Gesture.Tap()
      .numberOfTaps(2)
      .onEnd((e) => {
        const to = zoomAbout({ cx: cx.value, cy: cy.value, zoom: zoom.value }, 1, e.x, e.y, w, h);
        runOnJS(glide)(keep(to));
      });
    return Gesture.Simultaneous(pan, pinch, twice);
  }, [w, h, commit, glide, cx, cy, zoom, sx, sy, sz, sux, suy]);

  const layer = useAnimatedStyle(() => {
    const k = 2 ** (zoom.value - bz.value);
    const s = 256 * 2 ** zoom.value;
    return { transform: [{ translateX: (bx.value - cx.value) * s }, { translateY: (by.value - cy.value) * s }, { scale: k }] };
  });

  const tiles = view && w > 0 ? tilesFor(view, w, height) : [];

  return (
    <View
      ref={(node) => {
        box.current = node as unknown as HTMLElement | null;
      }}
      onLayout={(e) => setSize({ w: Math.round(e.nativeEvent.layout.width), h: Math.round(e.nativeEvent.layout.height) })}
      style={{ height, borderRadius: radius.field, overflow: "hidden", backgroundColor: color.surface, borderWidth: 1, borderColor: color.hisLine, ...(WEB ? ({ touchAction: "none", userSelect: "none" } as object) : null) }}
    >
      <GestureDetector gesture={gesture}>
        <View style={{ flex: 1 }} collapsable={false}>
          <Animated.View pointerEvents="none" style={[{ position: "absolute", left: 0, top: 0, width: w, height }, layer]}>
            {tiles.map((t) => (
              <Image key={t.key} source={{ uri: t.url }} fadeDuration={0} style={{ position: "absolute", left: t.left, top: t.top, width: t.size + 0.5, height: t.size + 0.5 }} />
            ))}
          </Animated.View>
          {view && w > 0 ? (
            <>
              {home ? <OriginView u={home} cx={cx} cy={cy} zoom={zoom} w={w} h={height} label={origin?.label ?? ""} /> : null}
              {pins.map((item) => (
                <PinView key={item.index} item={item} cx={cx} cy={cy} zoom={zoom} w={w} h={height} selected={item.index === selected} onSelect={onSelect} />
              ))}
            </>
          ) : null}
        </View>
      </GestureDetector>
      <View style={{ position: "absolute", right: space(2), top: space(2), gap: space(1.5), zIndex: 4 }}>
        {WEB ? <Tool label={S.places.zoomIn} d="M12 5v14M5 12h14" onPress={() => step(1)} /> : null}
        {WEB ? <Tool label={S.places.zoomOut} d="M5 12h14" onPress={() => step(-1)} /> : null}
        {points.length > 1 ? <Tool label={S.places.fit} d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" onPress={refit} /> : null}
      </View>
      <Text pointerEvents="none" style={{ position: "absolute", left: space(2), bottom: space(1), color: color.dim, fontFamily: font.regular, fontSize: 10, lineHeight: 14 }}>
        {attribution}
      </Text>
    </View>
  );
}
