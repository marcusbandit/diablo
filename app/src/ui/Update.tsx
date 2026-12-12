import { useFocusEffect } from "expo-router";
import { useCallback } from "react";
import { Pressable, Text, View } from "react-native";

import { linesBetween } from "../changes";
import { S } from "../strings";
import { color, font, radius, space, type } from "../tokens";
import type { UpdateState } from "../update";
import { updates } from "../useUpdate";
import { closeWhatChanged, seenWhatChanged } from "../useWhatChanged";
import { Chip } from "./Ask";
import { Cross } from "./Icon";

/** How long the What changed card stands on screen before it counts as seen. */
const SEEN_MS = 2000;

/** Whether the den offers the update: a newer build, not put away with Later in this run. */
export function offered(u: UpdateState): boolean {
  if (!u.release || u.dismissed) return false;
  return u.phase !== "idle" && u.phase !== "current" && u.phase !== "offline";
}

function Bar({ progress }: { progress: number }) {
  const known = progress >= 0;
  return (
    <View style={{ height: 4, borderRadius: radius.control, backgroundColor: color.line, overflow: "hidden" }}>
      <View style={{ width: `${Math.round((known ? progress : 0.15) * 100)}%`, height: "100%", borderRadius: radius.control, backgroundColor: color.text }} />
    </View>
  );
}

function Changes({ lines }: { lines: string[] }) {
  return (
    <View style={{ gap: space(1) }}>
      {lines.map((line) => (
        <View key={line} style={{ flexDirection: "row", gap: space(2) }}>
          <Text style={{ color: color.dim, fontFamily: font.regular, ...type.body }}>•</Text>
          <Text style={{ flex: 1, minWidth: 0, color: color.sub, fontFamily: font.regular, ...type.body }}>{line}</Text>
        </View>
      ))}
    </View>
  );
}

/** What the version just opened for the first time changed, with a cross to close it. */
export function WhatChanged({ lines }: { lines: string[] }) {
  // Seen only once it has stood uncovered for a moment: an introduction may open over it.
  useFocusEffect(
    useCallback(() => {
      const wait = setTimeout(seenWhatChanged, SEEN_MS);
      return () => clearTimeout(wait);
    }, []),
  );
  return (
    <View style={{ gap: space(1.5) }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space(3) }}>
        <Text style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.medium, ...type.body }}>{S.update.changed}</Text>
        <Pressable onPress={closeWhatChanged} accessibilityRole="button" accessibilityLabel={S.update.close} style={({ pressed }) => ({ width: 44, height: 44, margin: -space(3), alignItems: "center", justifyContent: "center", opacity: pressed ? 0.5 : 1 })}>
          <Cross ink={color.sub} />
        </Pressable>
      </View>
      <Changes lines={lines} />
    </View>
  );
}

/**
 * A newer build of the app: its version and one tap to download it and hand it to Android's
 * installer, what changed since the installed one, the download's progress, and Android's yes when it wants one. `later` adds Later.
 */
export function UpdateOffer({ u, later = false }: { u: UpdateState; later?: boolean }) {
  const release = u.release;
  if (!release) return null;
  const v = release.version;
  const changes = u.installed ? linesBetween(release.changes, u.installed.name, v) : [];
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
      {changes.length ? (
        <View style={{ gap: space(1.5) }}>
          <Text style={{ color: color.text, fontFamily: font.medium, ...type.body }}>{S.update.changed}</Text>
          <Changes lines={changes} />
        </View>
      ) : null}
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
