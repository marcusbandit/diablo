import { Text, View } from "react-native";

import { S } from "../strings";
import { color, font, radius, space, type } from "../tokens";
import type { UpdateState } from "../update";
import { updates } from "../useUpdate";
import { Chip } from "./Ask";

/** Whether the den offers the update: a newer build, not put away with Later in this run. */
export function offered(u: UpdateState): boolean {
  if (!u.release || u.dismissed) return false;
  return u.phase === "available" || u.phase === "downloading" || u.phase === "ready" || u.phase === "allow" || u.phase === "failed";
}

function Bar({ progress }: { progress: number }) {
  const known = progress >= 0;
  return (
    <View style={{ height: 4, borderRadius: radius.control, backgroundColor: color.line, overflow: "hidden" }}>
      <View style={{ width: `${Math.round((known ? progress : 0.15) * 100)}%`, height: "100%", borderRadius: radius.control, backgroundColor: color.text }} />
    </View>
  );
}

/**
 * A newer build of the app: its version and one tap to download it and hand it to Android's
 * installer, the download's progress, and Android's yes when it wants one. `later` adds Later.
 */
export function UpdateOffer({ u, later = false }: { u: UpdateState; later?: boolean }) {
  const release = u.release;
  if (!release) return null;
  const v = release.version;
  const line =
    u.phase === "downloading"
      ? S.update.downloading(v, u.progress >= 0 ? Math.round(u.progress * 100) : null)
      : u.phase === "ready"
        ? S.update.ready(v)
        : u.phase === "allow"
          ? S.update.allow
          : u.phase === "failed" && u.failure
            ? S.update.failed[u.failure]
            : S.update.available(v);
  const action =
    u.phase === "available"
      ? { label: S.update.update, run: () => void updates.update() }
      : u.phase === "ready"
        ? { label: S.update.install, run: () => void updates.update() }
        : u.phase === "allow"
          ? { label: S.update.openSettings, run: () => updates.allow() }
          : u.phase === "failed" && (u.failure === "download" || u.failure === "install")
            ? { label: S.update.again, run: () => void updates.update() }
            : null;
  return (
    <View style={{ gap: space(2.5) }}>
      <Text style={{ color: u.phase === "failed" ? color.attention : color.text, fontFamily: font.medium, ...type.body }}>{line}</Text>
      {u.phase === "downloading" ? <Bar progress={u.progress} /> : null}
      {action || later ? (
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(3) }}>
          {action ? <Chip label={action.label} onPress={action.run} /> : null}
          {later && u.phase !== "downloading" ? <Chip label={S.update.later} onPress={() => updates.dismiss()} /> : null}
        </View>
      ) : null}
    </View>
  );
}
