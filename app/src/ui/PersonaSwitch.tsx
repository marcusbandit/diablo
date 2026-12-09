import { Pressable, Text, View } from "react-native";

import { choosePersona, type Persona, PERSONAS, useChosenPersona } from "../persona";
import { S } from "../strings";
import { color, font, radius, space, type } from "../tokens";

export function PersonaSwitch() {
  const who = useChosenPersona();
  const options: (Persona | null)[] = [null, ...PERSONAS];
  return (
    <View accessibilityRole="tablist" accessibilityLabel={S.persona.filter} style={{ flexDirection: "row", padding: 3, borderRadius: radius.control, backgroundColor: color.raised }}>
      {options.map((p) => {
        const on = who === p;
        const label = p ? S.persona.name[p] : S.persona.everyone;
        return (
          <Pressable
            key={p ?? "everyone"}
            onPress={() => choosePersona(p)}
            accessibilityRole="tab"
            accessibilityState={{ selected: on }}
            style={({ pressed }) => ({ flex: 1, height: 32, alignItems: "center", justifyContent: "center", borderRadius: radius.control - 3, backgroundColor: on ? color.press : pressed ? color.line : "transparent" })}
          >
            <Text numberOfLines={1} style={{ color: on ? color.text : color.dim, fontFamily: font.medium, ...type.sub, paddingHorizontal: space(2) }}>
              {label}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}
