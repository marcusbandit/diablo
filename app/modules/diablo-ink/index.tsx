import { requireNativeView, requireOptionalNativeModule } from "expo";
import type { ComponentType, ReactNode } from "react";
import { Platform, View, type ViewProps } from "react-native";

type Props = ViewProps & { live: boolean; still: boolean; children?: ReactNode };

const native = Platform.OS === "android" ? requireOptionalNativeModule<{ drawn(): boolean }>("DiabloInk") : null;
const NativeInk = native ? (requireNativeView("DiabloInk") as ComponentType<Props>) : null;

export function Ink({ live, still, children, ...rest }: Props) {
  if (!NativeInk) return <View {...rest}>{children}</View>;
  return (
    <NativeInk {...rest} live={live} still={still}>
      {children}
    </NativeInk>
  );
}

export const reportDrawn = () => void native?.drawn();
