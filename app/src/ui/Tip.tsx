import { type ReactNode, useState } from "react";
import { Platform, Pressable, type StyleProp, Text, View, type ViewStyle } from "react-native";

import { color, font, radius, space, type } from "../tokens";
import { Float } from "./Float";

const WEB = Platform.OS === "web";

/** A small label over a thing while the pointer is on it, in the browser. */
export function Bubble({ text, below }: { text: string; below?: boolean }) {
  return (
    <Float below={below} gap={space(1.5)}>
      <View
        style={{
          paddingHorizontal: space(2.5),
          paddingVertical: space(1),
          borderRadius: radius.field / 2,
          backgroundColor: color.press,
          borderWidth: 1,
          borderColor: color.hisLine,
        }}
      >
        <Text numberOfLines={1} style={{ color: color.text, fontFamily: font.medium, ...type.small, ...(WEB ? ({ whiteSpace: "nowrap" } as object) : null) }}>
          {text}
        </Text>
      </View>
    </Float>
  );
}

/**
 * Anything that answers the pointer: a tint while it is over it, and its tip above it. With onPress it is a button;
 * without, a piece of data that names itself on hover. On a phone it is the plain thing.
 */
export function Tip({
  tip,
  onPress,
  label,
  role,
  selected,
  disabled,
  below,
  tint = true,
  style,
  children,
}: {
  tip?: string | null;
  onPress?: () => void;
  label?: string;
  role?: "button" | "switch";
  selected?: boolean;
  disabled?: boolean;
  below?: boolean;
  tint?: boolean;
  style?: StyleProp<ViewStyle> | ((state: { pressed: boolean; hovered: boolean }) => StyleProp<ViewStyle>);
  children: ReactNode | ((state: { hovered: boolean }) => ReactNode);
}) {
  const [over, setOver] = useState(false);
  const hovered = WEB && over && !disabled;
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      onHoverIn={() => setOver(true)}
      onHoverOut={() => setOver(false)}
      // Plain data is not a stop of its own for a screen reader or the Tab key, so what is inside it stays reachable.
      accessible={!!onPress}
      focusable={!!onPress}
      accessibilityRole={onPress ? (role ?? "button") : undefined}
      accessibilityLabel={label ?? (onPress ? (tip ?? undefined) : undefined)}
      accessibilityState={selected === undefined ? undefined : role === "switch" ? { checked: selected, disabled } : { selected, disabled }}
      style={({ pressed }) => {
        const own = typeof style === "function" ? style({ pressed, hovered }) : style;
        return [{ ...(WEB && !onPress ? ({ cursor: "default" } as object) : null) }, own, hovered && tint && !pressed ? { opacity: 0.88 } : null];
      }}
    >
      {typeof children === "function" ? children({ hovered }) : children}
      {hovered && tip ? <Bubble text={tip} below={below} /> : null}
    </Pressable>
  );
}
