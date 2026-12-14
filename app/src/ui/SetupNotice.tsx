import { useEffect, useState } from "react";
import { ActivityIndicator, BackHandler, Platform, Pressable, Text, View } from "react-native";

import { opener } from "../opener";
import { S } from "../strings";
import { color, font, radius, space, type } from "../tokens";
import type { Setup } from "../usage";
import { Chip } from "./Ask";
import { Chevron } from "./Icon";

export function SetupNotice({ problem, onCheck }: { problem: Setup; onCheck: () => Promise<boolean> }) {
  const [open, setOpen] = useState(false);
  const [checking, setChecking] = useState(false);
  const [failed, setFailed] = useState(false);
  const steps = problem.steps.length > 0;
  const shown = steps ? open : true;

  useEffect(() => {
    if (!open || Platform.OS === "web") return;
    const sub = BackHandler.addEventListener("hardwareBackPress", () => (setOpen(false), true));
    return () => sub.remove();
  }, [open]);

  const check = () => {
    setChecking(true);
    setFailed(false);
    void onCheck().then((ok) => {
      setChecking(false);
      setFailed(!ok);
    });
  };
  const message = <Text style={{ flex: 1, minWidth: 0, color: color.attention, fontFamily: font.medium, ...type.body }}>{problem.message}</Text>;

  return (
    <View style={{ gap: space(3) }}>
      {steps ? (
        <Pressable
          onPress={() => setOpen(!open)}
          accessibilityRole="button"
          accessibilityState={{ expanded: open }}
          accessibilityHint={S.usage.howTo}
          style={({ pressed }) => ({ flexDirection: "row", alignItems: "center", gap: space(3), minHeight: 44, opacity: pressed ? 0.7 : 1 })}
        >
          {message}
          <View style={{ transform: [{ rotate: open ? "90deg" : "0deg" }] }}>
            <Chevron ink={color.sub} />
          </View>
        </Pressable>
      ) : (
        <View style={{ flexDirection: "row" }}>{message}</View>
      )}
      {shown ? (
        <View style={{ gap: space(3) }}>
          {problem.steps.map((step, i) => (
            <View key={step} style={{ flexDirection: "row", gap: space(3) }}>
              <View style={{ width: type.body.lineHeight, height: type.body.lineHeight, borderRadius: radius.control, alignItems: "center", justifyContent: "center", backgroundColor: color.press }}>
                <Text style={{ color: color.text, fontFamily: font.medium, ...type.sub }}>{i + 1}</Text>
              </View>
              <Text selectable style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.regular, ...type.body }}>
                {step}
              </Text>
            </View>
          ))}
          <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: space(2) }}>
            {problem.link ? <Chip strong label={problem.link.label} onPress={() => opener().go(problem.link!.url)} /> : null}
            <Chip label={S.usage.check} onPress={check} disabled={checking} />
            {checking ? <ActivityIndicator color={color.dim} /> : null}
          </View>
          {failed ? <Text style={{ color: color.attention, fontFamily: font.regular, ...type.sub }}>{S.usage.checkFailed}</Text> : null}
        </View>
      ) : null}
    </View>
  );
}
