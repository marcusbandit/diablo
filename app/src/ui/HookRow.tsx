import { useEffect, useState, type ReactNode } from "react";
import { Modal, Pressable, Text, useWindowDimensions, View } from "react-native";
import Animated, { Easing, useAnimatedStyle, useReducedMotion, useSharedValue, withTiming } from "react-native-reanimated";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useSplit } from "../layout";
import { S } from "../strings";
import { color, font, motion, radius, space, state, type } from "../tokens";
import { Chevron } from "./Icon";

const EASE = Easing.bezier(0.2, 0.8, 0.2, 1);

export type HookAction = { added: boolean; phase: "idle" | "busy" | "failed"; toggle: () => void };

/** Height and fade that follow `open`; the content is measured once and mounted the first time it opens. */
function Expand({ open, children }: { open: boolean; children: ReactNode }) {
  const reduce = useReducedMotion();
  const [mounted, setMounted] = useState(open);
  const full = useSharedValue(0);
  const shown = useSharedValue(open ? 1 : 0);

  useEffect(() => {
    if (open) setMounted(true);
    shown.value = withTiming(open ? 1 : 0, { duration: reduce ? 0 : motion.glide, easing: EASE });
  }, [open, reduce, shown]);

  const style = useAnimatedStyle(() => ({ height: full.value * shown.value, opacity: shown.value }));

  if (!mounted) return null;
  return (
    <Animated.View
      style={[{ overflow: "hidden" }, style]}
      pointerEvents={open ? "auto" : "none"}
      importantForAccessibility={open ? "auto" : "no-hide-descendants"}
      accessibilityElementsHidden={!open}
    >
      <View style={{ position: "absolute", left: 0, right: 0, top: 0 }} onLayout={(e) => (full.value = e.nativeEvent.layout.height)}>
        {children}
      </View>
    </Animated.View>
  );
}

function Turn({ open }: { open: boolean }) {
  const reduce = useReducedMotion();
  const turn = useSharedValue(open ? 1 : 0);
  useEffect(() => {
    turn.value = withTiming(open ? 1 : 0, { duration: reduce ? 0 : motion.glide, easing: EASE });
  }, [open, reduce, turn]);
  const style = useAnimatedStyle(() => ({ transform: [{ rotate: `${turn.value * 90}deg` }] }));
  return (
    <Animated.View style={style}>
      <Chevron ink={color.dim} />
    </Animated.View>
  );
}

function label(a: HookAction): string {
  const h = S.hooks.hook;
  if (a.phase === "busy") return a.added ? h.removing : h.adding;
  if (a.phase === "failed") return a.added ? h.removeFailed : h.addFailed;
  return a.added ? h.remove : h.add;
}

function ActionButton({ action, onDone }: { action: HookAction; onDone?: () => void }) {
  const failed = action.phase === "failed";
  return (
    <Pressable
      onPress={() => {
        action.toggle();
        onDone?.();
      }}
      disabled={action.phase === "busy"}
      accessibilityRole="button"
      style={({ pressed }) => ({
        alignSelf: "flex-start",
        backgroundColor: failed ? color.attention : pressed ? color.press : action.added ? color.raised : state.speaking,
        borderRadius: radius.control,
        paddingHorizontal: space(3.5),
        paddingVertical: space(2),
        opacity: action.phase === "busy" ? 0.6 : 1,
        borderWidth: action.added && !failed ? 1 : 0,
        borderColor: color.line,
      })}
    >
      <Text style={{ color: failed ? color.attentionInk : action.added ? color.text : "#0c1f15", fontFamily: font.medium, ...type.sub }}>{label(action)}</Text>
    </Pressable>
  );
}

/**
 * One hook: its plain name and raw name, folded. A tap unfolds the raw detail and the add button,
 * a long press opens the same action in a sheet.
 */
export function HookRow({ plain, raw, first, action, detail }: { plain?: string; raw: string; first: boolean; action: HookAction | null; detail: ReactNode | null }) {
  const insets = useSafeAreaInsets();
  const { width } = useWindowDimensions();
  const split = useSplit();
  const [open, setOpen] = useState(false);
  const [sheet, setSheet] = useState(false);
  const expandable = detail != null || action != null;

  return (
    <View style={{ borderTopWidth: first ? 0 : 1, borderTopColor: color.line }}>
      <Pressable
        onPress={expandable ? () => setOpen((v) => !v) : undefined}
        onLongPress={action ? () => setSheet(true) : undefined}
        accessibilityRole={expandable ? "button" : "text"}
        accessibilityState={expandable ? { expanded: open } : undefined}
        style={({ pressed }) => ({ flexDirection: "row", alignItems: "center", gap: space(3), paddingHorizontal: space(4), paddingVertical: space(3), backgroundColor: pressed && expandable ? color.press : "transparent" })}
      >
        <View style={{ flex: 1, minWidth: 0, gap: space(0.5) }}>
          <Text style={{ color: color.text, fontFamily: plain ? font.medium : font.regular, ...type.body }}>{plain ?? raw}</Text>
          {plain ? <Text style={{ color: color.dim, fontFamily: font.regular, ...type.small }}>{raw}</Text> : null}
        </View>
        {action?.added ? <Text style={{ color: state.speaking, fontFamily: font.medium, ...type.small }}>{S.hooks.hook.tag}</Text> : null}
        {expandable ? <Turn open={open} /> : null}
      </Pressable>
      {expandable ? (
        <Expand open={open}>
          <View style={{ paddingHorizontal: space(4), paddingBottom: space(3), gap: space(2) }}>
            {detail}
            {action ? <ActionButton action={action} /> : null}
          </View>
        </Expand>
      ) : null}
      {action ? (
        <Modal visible={sheet} transparent animationType="fade" onRequestClose={() => setSheet(false)} statusBarTranslucent navigationBarTranslucent>
          <Pressable onPress={() => setSheet(false)} style={{ flex: 1, justifyContent: "flex-end", backgroundColor: "rgba(0,0,0,0.5)" }}>
            <Pressable style={{ alignSelf: split ? "flex-start" : "center", width: split ? width / 2 : "100%", maxWidth: 480, backgroundColor: color.surface, borderTopLeftRadius: radius.card, borderTopRightRadius: radius.card, padding: space(4), paddingBottom: space(4) + insets.bottom, gap: space(3) }}>
              <Text style={{ color: color.text, fontFamily: font.medium, ...type.body }}>{plain ?? raw}</Text>
              <ActionButton action={action} onDone={() => setSheet(false)} />
            </Pressable>
          </Pressable>
        </Modal>
      ) : null}
    </View>
  );
}
