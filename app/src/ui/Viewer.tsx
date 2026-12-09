import { type ComponentRef, createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import {
  Animated,
  Easing,
  type GestureResponderEvent,
  Image,
  type ImageURISource,
  Modal,
  PanResponder,
  type PanResponderGestureState,
  Platform,
  Pressable,
  StatusBar,
  View,
  type ViewStyle,
  useWindowDimensions,
} from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { S } from "../strings";
import { Cross } from "./Icon";

const WEB = Platform.OS === "web";
const NATIVE = !WEB;
const MAX = 5;
const TAP_ZOOM = 2.5;
const SLOP = 6;

type T = { s: number; x: number; y: number };
type Box = { w: number; h: number };

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

/** The picture's size once fitted to the box at scale 1. */
function fitted(box: Box, ratio: number): Box {
  return box.w / box.h > ratio ? { w: box.h * ratio, h: box.h } : { w: box.w, h: box.w / ratio };
}

/** How far the picture may move each way at scale s before an edge comes inside the box. */
function reach(box: Box, ratio: number, s: number) {
  const f = fitted(box, ratio);
  return { x: Math.max(0, (f.w * s - box.w) / 2), y: Math.max(0, (f.h * s - box.h) / 2) };
}

function inside(box: Box, ratio: number, t: T): T {
  const s = clamp(t.s, 1, MAX);
  const r = reach(box, ratio, s);
  return { s, x: clamp(t.x, -r.x, r.x), y: clamp(t.y, -r.y, r.y) };
}

/** Scale to s about a point in the box (from its centre) and keep that point of the picture under it. */
function about(from: T, s: number, px: number, py: number, to = { x: px, y: py }): T {
  const k = s / from.s;
  return { s, x: to.x - (px - from.x) * k, y: to.y - (py - from.y) * k };
}

const rubber = (v: number, lim: number) => (v > lim ? lim + (v - lim) * 0.35 : v < -lim ? -lim + (v + lim) * 0.35 : v);

/**
 * A picture over everything on a black backdrop, fitted to the screen. Pinch or double tap to
 * zoom, drag to look around once zoomed, swipe down, back or the cross to close. In a browser a
 * click zooms in and out, the wheel zooms about the pointer and Escape closes.
 */
export function Viewer({ source, label, ratio: known, onClose }: { source: ImageURISource; label?: string; ratio?: number; onClose: () => void }) {
  const win = useWindowDimensions();
  const insets = useSafeAreaInsets();
  const [box, setBox] = useState<Box>({ w: win.width, h: win.height });
  const [ratio, setRatio] = useState(known && known > 0 ? known : 1);
  const live = useRef({ box, ratio });
  live.current = { box, ratio };

  const scale = useRef(new Animated.Value(1)).current;
  const tx = useRef(new Animated.Value(0)).current;
  const ty = useRef(new Animated.Value(0)).current;
  const drop = useRef(new Animated.Value(0)).current;
  const fade = useRef(new Animated.Value(1)).current;
  const now = useRef<T>({ s: 1, x: 0, y: 0 });
  const closing = useRef(false);
  const done = useRef(onClose);
  done.current = onClose;
  const flight = useRef<{ from: T; to: T; at: number; ms: number } | null>(null);
  const [zoomed, setZoomed] = useState(false);

  const put = useCallback(
    (t: T) => {
      flight.current = null;
      now.current = t;
      setZoomed(t.s > 1.01);
      scale.setValue(t.s);
      tx.setValue(t.x);
      ty.setValue(t.y);
    },
    [scale, tx, ty],
  );
  const glide = useCallback(
    (t: T, ms = 220) => {
      flight.current = { from: now.current, to: t, at: Date.now(), ms };
      now.current = t;
      setZoomed(t.s > 1.01);
      const go = (v: Animated.Value, to: number) => Animated.timing(v, { toValue: to, duration: ms, easing: Easing.out(Easing.cubic), useNativeDriver: NATIVE });
      Animated.parallel([go(scale, t.s), go(tx, t.x), go(ty, t.y), go(drop, 0)]).start();
    },
    [scale, tx, ty, drop],
  );

  const close = useCallback(
    (down = 0) => {
      if (closing.current) return;
      closing.current = true;
      const h = live.current.box.h;
      const ms = 180;
      const steps = [Animated.timing(fade, { toValue: 0, duration: ms, easing: Easing.in(Easing.quad), useNativeDriver: NATIVE })];
      if (down) steps.push(Animated.timing(ty, { toValue: down * h, duration: ms, easing: Easing.in(Easing.quad), useNativeDriver: NATIVE }));
      Animated.parallel(steps).start(() => done.current());
    },
    [fade, ty],
  );

  const held = useCallback((): T => {
    const f = flight.current;
    if (!f) return now.current;
    const k = Math.min(1, (Date.now() - f.at) / f.ms);
    if (k >= 1) return now.current;
    const p = 1 - Math.pow(1 - k, 3);
    const mix = (a: number, b: number) => a + (b - a) * p;
    return { s: mix(f.from.s, f.to.s), x: mix(f.from.x, f.to.x), y: mix(f.from.y, f.to.y) };
  }, []);

  const catchUp = useCallback(() => {
    if (!flight.current) return;
    const t = held();
    [scale, tx, ty, drop].forEach((v) => v.stopAnimation());
    put(t);
  }, [held, put, scale, tx, ty, drop]);

  useEffect(() => {
    const { box: b, ratio: r } = live.current;
    catchUp();
    put(inside(b, r, now.current));
  }, [box.w, box.h, ratio, catchUp, put, glide]);

  const toggle = useCallback(
    (px: number, py: number) => {
      const { box: b, ratio: r } = live.current;
      const t = now.current;
      if (t.s > 1.01) glide({ s: 1, x: 0, y: 0 });
      else glide(inside(b, r, about(t, TAP_ZOOM, px - b.w / 2, py - b.h / 2)));
    },
    [glide],
  );

  const area = useRef<ComponentRef<typeof View>>(null);
  const origin = useRef({ x: 0, y: 0 });
  const local = (e: GestureResponderEvent | { pageX: number; pageY: number }) => {
    const p = "nativeEvent" in e ? e.nativeEvent : e;
    return { x: p.pageX - origin.current.x, y: p.pageY - origin.current.y };
  };

  const pan = useMemo(() => {
    type Mode = "pan" | "pinch" | "dismiss" | "none" | null;
    let mode: Mode = null;
    let base: T = { s: 1, x: 0, y: 0 };
    let from = { dx: 0, dy: 0 };
    let pinch = { d: 1, cx: 0, cy: 0, t: base };
    let lastTap = { at: 0, x: 0, y: 0 };
    const centre = () => ({ x: live.current.box.w / 2, y: live.current.box.h / 2 });
    const settle = () => {
      const { box: b, ratio: r } = live.current;
      glide(inside(b, r, now.current));
    };
    return PanResponder.create({
      onStartShouldSetPanResponder: () => true,
      onMoveShouldSetPanResponder: () => true,
      onPanResponderTerminationRequest: () => false,
      onPanResponderGrant: () => {
        catchUp();
        mode = null;
        base = now.current;
      },
      onPanResponderMove: (e, g: PanResponderGestureState) => {
        if (closing.current) return;
        const touches = e.nativeEvent.touches;
        if (touches.length >= 2) {
          const [a, b] = touches;
          const c = centre();
          const d = Math.hypot(a.pageX - b.pageX, a.pageY - b.pageY) || 1;
          const m = local({ pageX: (a.pageX + b.pageX) / 2, pageY: (a.pageY + b.pageY) / 2 });
          const fx = m.x - c.x;
          const fy = m.y - c.y;
          if (mode !== "pinch") {
            const t = now.current;
            mode = "pinch";
            drop.setValue(0);
            pinch = { d, cx: fx, cy: fy, t };
          }
          const s = clamp((pinch.t.s * d) / pinch.d, 0.6, MAX * 1.25);
          put(about(pinch.t, s, pinch.cx, pinch.cy, { x: fx, y: fy }));
          return;
        }
        if (mode === "pinch") {
          mode = "pan";
          base = now.current;
          from = { dx: g.dx, dy: g.dy };
          return;
        }
        if (!mode) {
          if (Math.hypot(g.dx, g.dy) < SLOP) return;
          mode = base.s > 1.01 ? "pan" : Math.abs(g.dy) > Math.abs(g.dx) ? "dismiss" : "none";
          from = { dx: g.dx, dy: g.dy };
        }
        if (mode === "pan") {
          const { box: b, ratio: r } = live.current;
          const lim = reach(b, r, base.s);
          put({ s: base.s, x: rubber(base.x + g.dx - from.dx, lim.x), y: rubber(base.y + g.dy - from.dy, lim.y) });
        } else if (mode === "dismiss") {
          const y = g.dy - from.dy;
          put({ s: 1, x: 0, y });
          drop.setValue(Math.abs(y));
        }
      },
      onPanResponderRelease: (e, g) => {
        if (closing.current) return;
        if (mode === "dismiss") {
          const y = now.current.y;
          if (Math.abs(y) > 110 || (Math.abs(g.vy) > 0.8 && Math.abs(y) > 24)) close(Math.sign(y || g.vy));
          else glide({ s: 1, x: 0, y: 0 });
          return;
        }
        if (mode === "pan" || mode === "pinch") return settle();
        if (mode === "none") return;
        const p = local(e);
        if (WEB) return toggle(p.x, p.y);
        const at = Date.now();
        if (at - lastTap.at < 300 && Math.hypot(p.x - lastTap.x, p.y - lastTap.y) < 40) {
          lastTap = { at: 0, x: 0, y: 0 };
          toggle(p.x, p.y);
        } else lastTap = { at, x: p.x, y: p.y };
      },
      onPanResponderTerminate: () => settle(),
    });
  }, [put, glide, close, toggle, drop, catchUp]);

  useEffect(() => {
    if (!WEB) return;
    const node = area.current as unknown as HTMLElement | null;
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      const { box: b, ratio: r } = live.current;
      const rect = node!.getBoundingClientRect();
      const px = e.clientX - rect.left - b.w / 2;
      const py = e.clientY - rect.top - b.h / 2;
      const step = e.deltaMode === 1 ? 0.06 : 0.0025;
      const t = now.current;
      const s = clamp(t.s * Math.exp(-e.deltaY * step), 1, MAX);
      put(s <= 1 ? { s: 1, x: 0, y: 0 } : inside(b, r, about(t, s, px, py)));
    };
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") close();
    };
    node?.addEventListener("wheel", wheel, { passive: false });
    document.addEventListener("keydown", key);
    return () => {
      node?.removeEventListener("wheel", wheel);
      document.removeEventListener("keydown", key);
    };
  }, [put, close]);

  const dim = drop.interpolate({ inputRange: [0, Math.max(1, box.h * 0.5)], outputRange: [1, 0.15], extrapolate: "clamp" });

  return (
    <Modal visible transparent animationType="fade" statusBarTranslucent navigationBarTranslucent onRequestClose={() => close()}>
      <StatusBar hidden />
      <Animated.View style={{ flex: 1, opacity: fade }}>
        <Animated.View style={{ position: "absolute", top: 0, left: 0, right: 0, bottom: 0, backgroundColor: "#000", opacity: dim }} />
        <View
          ref={area}
          style={{ flex: 1, overflow: "hidden", ...(WEB ? ({ cursor: zoomed ? "zoom-out" : "zoom-in" } as unknown as ViewStyle) : null) }}
          onLayout={(e) => {
            const { width, height } = e.nativeEvent.layout;
            if (width > 0 && height > 0) setBox({ w: width, h: height });
            area.current?.measure?.((_x, _y, _w, _h, px, py) => (origin.current = { x: px ?? 0, y: py ?? 0 }));
          }}
          {...pan.panHandlers}
        >
          <Animated.View style={{ width: box.w, height: box.h, transform: [{ translateX: tx }, { translateY: ty }, { scale }] }}>
            <Image
              source={source}
              style={{ width: "100%", height: "100%" }}
              resizeMode="contain"
              onLoad={(e) => {
                const { width, height } = e.nativeEvent.source ?? {};
                if (width && height) setRatio(width / height);
              }}
              accessibilityLabel={label}
              accessibilityIgnoresInvertColors
            />
          </Animated.View>
        </View>
        <Pressable
          onPress={() => close()}
          accessibilityRole="button"
          accessibilityLabel={S.picture.close}
          hitSlop={12}
          style={({ pressed }) => ({
            position: "absolute",
            top: insets.top + 12,
            right: insets.right + 12,
            width: 44,
            height: 44,
            borderRadius: 22,
            alignItems: "center",
            justifyContent: "center",
            backgroundColor: pressed ? "rgba(255,255,255,0.28)" : "rgba(255,255,255,0.14)",
          })}
        >
          <Cross ink="#fff" size={16} />
        </Pressable>
      </Animated.View>
    </Modal>
  );
}

type Shown = { source: ImageURISource; label?: string; ratio?: number };

const Show = createContext<(picture: Shown) => void>(() => undefined);

/** Opens a picture full screen from anywhere below it. */
export const useViewer = () => useContext(Show);

/**
 * Holds the open picture above every layout, so a turn or a fold that moves the conversation to
 * another pane keeps it open.
 */
export function ViewerHost({ children }: { children: ReactNode }) {
  const [shown, setShown] = useState<Shown | null>(null);
  const close = useCallback(() => setShown(null), []);
  return (
    <Show.Provider value={setShown}>
      {children}
      {shown ? <Viewer source={shown.source} label={shown.label} ratio={shown.ratio} onClose={close} /> : null}
    </Show.Provider>
  );
}
