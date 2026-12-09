import { useEffect, useState } from "react";
import { Image, Text, View } from "react-native";

import { phone } from "../../modules/diablo-phone";
import { color, font } from "../tokens";

const known = new Map<string, string | null>();

/** An installed app's own icon; its first letter on a plain tile while that loads or where there is none. */
export function AppIcon({ pkg, label, size = 40 }: { pkg: string; label: string; size?: number }) {
  const [uri, setUri] = useState<string | null>(known.get(pkg) ?? null);

  useEffect(() => {
    if (known.has(pkg)) {
      setUri(known.get(pkg) ?? null);
      return;
    }
    let live = true;
    phone.appIcon(pkg).then(
      (got) => {
        known.set(pkg, got);
        if (live) setUri(got);
      },
      () => undefined,
    );
    return () => {
      live = false;
    };
  }, [pkg]);

  if (uri) return <Image source={{ uri }} style={{ width: size, height: size }} accessibilityIgnoresInvertColors />;
  return (
    <View style={{ width: size, height: size, borderRadius: size / 2, backgroundColor: color.press, alignItems: "center", justifyContent: "center" }}>
      <Text style={{ color: color.sub, fontFamily: font.medium, fontSize: size * 0.42 }}>{(label.trim()[0] ?? "?").toUpperCase()}</Text>
    </View>
  );
}
