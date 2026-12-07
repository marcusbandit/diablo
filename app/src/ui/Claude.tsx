import { router } from "expo-router";
import { Text, View } from "react-native";

import type { ClaudeAuth } from "../engine/wire";
import { S } from "../strings";
import { color, font, space, type } from "../tokens";
import { Chip } from "./Ask";

/** Whether the den shows the notice: the hub said Claude's login ran out. */
export function claudeOut(auth: ClaudeAuth | null): boolean {
  return Boolean(auth?.needed);
}

/** The den's notice while Claude needs a new sign-in: what it means, and one tap to the sign-in page. */
export function ClaudeNotice() {
  return (
    <View style={{ gap: space(2.5) }}>
      <Text style={{ color: color.text, fontFamily: font.medium, ...type.body }}>{S.claude.notice}</Text>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(3) }}>
        <Chip label={S.claude.signIn} strong onPress={() => router.push("/claude")} />
      </View>
    </View>
  );
}
