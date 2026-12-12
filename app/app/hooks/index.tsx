import { router, useLocalSearchParams } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useDeferredValue, useEffect, useMemo, useState } from "react";
import { FlatList, Pressable, Text, TextInput, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { phone } from "../../modules/diablo-phone";
import { search, type AppRow } from "../../src/hooks";
import { useAsks } from "../../src/answers";
import { doing } from "../../src/engine/derive";
import { mood } from "../../src/mood";
import { MoodBlock } from "../../src/MoodBlock";
import { S } from "../../src/strings";
import { color, font, radius, space, state, type } from "../../src/tokens";
import { AppIcon } from "../../src/ui/AppIcon";
import { Chevron } from "../../src/ui/Icon";
import { audits, useAudit } from "../../src/useAudit";
import { useEngine } from "../../src/useEngine";
import { hookNames, useHookNames } from "../../src/useHookNames";
import { cause } from "../../src/engine/hubload";

const back = () => (router.canGoBack() ? router.back() : router.replace("/settings/app"));

function Pill({ label, onPress, disabled }: { label: string; onPress: () => void; disabled?: boolean }) {
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="button"
      style={({ pressed }) => ({ backgroundColor: pressed ? color.press : color.raised, borderRadius: radius.control, paddingHorizontal: space(3.5), paddingVertical: space(2), opacity: disabled ? 0.5 : 1 })}
    >
      <Text style={{ color: color.text, fontFamily: font.medium, ...type.sub }}>{label}</Text>
    </Pressable>
  );
}

function AppLine({ row }: { row: AppRow }) {
  return (
    <Pressable
      onPress={() => router.push({ pathname: "/hooks/[pkg]", params: { pkg: row.app.package } })}
      accessibilityRole="button"
      accessibilityLabel={`${row.app.label}, ${S.hooks.hooks(row.count)}`}
      style={({ pressed }) => ({ flexDirection: "row", alignItems: "center", gap: space(3.5), paddingHorizontal: space(3), paddingVertical: space(2.5), backgroundColor: pressed ? color.press : "transparent", borderRadius: radius.field })}
    >
      <AppIcon pkg={row.app.package} label={row.app.label} />
      <Text style={{ flex: 1, minWidth: 0, color: color.text, fontFamily: font.regular, ...type.row }}>{row.app.label}</Text>
      <Text style={{ color: row.count ? color.sub : color.dim, fontFamily: font.regular, ...type.sub }}>{S.hooks.hooks(row.count)}</Text>
      <Chevron ink={color.dim} />
    </Pressable>
  );
}

/**
 * Every installed app, one line each with its icon and how many hooks it has: exported activities,
 * services, receivers and providers with their intent filters, shortcuts and App Actions. An app's
 * page lists its hooks under plain names and hands it to Diablo to add. Searchable by app or hook,
 * shared as JSON, and sent to the hub, where Diablo reads it.
 */
export default function Hooks() {
  const insets = useSafeAreaInsets();
  const { run } = useLocalSearchParams<{ run?: string }>();
  const a = useAudit();
  const s = useEngine((x) => x);
  const asks = useAsks();
  const m = mood(doing(s, false), asks.length, s.link, cause(s.hubWatch, Date.now()));
  const [query, setQuery] = useState("");
  const deferred = useDeferredValue(query);
  const names = useHookNames();
  const shown = useMemo(() => search(a.rows, deferred, names), [a.rows, deferred, names]);

  useEffect(() => {
    if (run === "1") void audits.run();
    else void audits.load();
    void hookNames.load();
  }, [run]);

  const reading = a.phase === "reading";
  const upload = { idle: null, sending: S.hooks.sending, sent: S.hooks.sent, failed: S.hooks.notSent }[a.upload];
  const summary = a.audit ? [S.hooks.apps(a.audit.apps.length), upload].filter(Boolean).join(" · ") : null;

  return (
    <View style={{ flex: 1, backgroundColor: color.bg }}>
      <StatusBar style={m.fill === color.attention ? "dark" : "light"} />
      <MoodBlock mood={{ ...m, headline: S.hooks.title }} label={S.hooks.label} height={118} inset={insets.top} onBack={back} backLabel={S.back} />
      <View style={{ paddingHorizontal: space(3.5), paddingTop: space(3), gap: space(3) }}>
        <TextInput
          value={query}
          onChangeText={setQuery}
          placeholder={S.hooks.search}
          placeholderTextColor={color.dim}
          autoCapitalize="none"
          autoCorrect={false}
          returnKeyType="search"
          style={{ backgroundColor: color.raised, borderRadius: radius.field, paddingHorizontal: space(4), paddingVertical: space(3), color: color.text, fontFamily: font.regular, ...type.body }}
        />
        <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: space(2) }}>
          {summary ? <Text style={{ flexGrow: 1, flexShrink: 1, minWidth: 0, color: a.upload === "failed" ? color.attention : color.sub, fontFamily: font.regular, ...type.sub }}>{summary}</Text> : <View style={{ flexGrow: 1 }} />}
          {a.upload === "failed" ? <Pill label={S.hooks.send} onPress={() => void audits.upload()} /> : null}
          <Pill label={S.hooks.export} onPress={() => phone.shareAudit()} disabled={!a.audit || reading} />
          <Pill label={S.hooks.save} onPress={() => void phone.saveAudit(`hooks-${new Date().toISOString().slice(0, 10)}.json`)} disabled={!a.audit || reading} />
          <Pill label={a.audit ? S.hooks.again : S.hooks.run} onPress={() => void audits.run()} disabled={reading} />
        </View>
        {reading ? (
          <View style={{ gap: space(2), paddingTop: space(2) }}>
            <Text style={{ color: color.sub, fontFamily: font.regular, ...type.body }}>{S.hooks.reading(a.done, a.total)}</Text>
            <View style={{ height: 4, borderRadius: 2, backgroundColor: color.raised, overflow: "hidden" }}>
              <View style={{ height: 4, width: `${a.total ? Math.round((a.done / a.total) * 100) : 0}%`, backgroundColor: state.listening }} />
            </View>
          </View>
        ) : a.phase === "failed" ? (
          <Text style={{ color: color.attention, fontFamily: font.regular, ...type.body }}>{S.hooks.failed}</Text>
        ) : null}
      </View>
      {reading ? null : (
        <FlatList
          data={shown}
          keyExtractor={(r) => r.key}
          renderItem={({ item }) => <AppLine row={item} />}
          initialNumToRender={30}
          maxToRenderPerBatch={40}
          windowSize={15}
          keyboardShouldPersistTaps="handled"
          keyboardDismissMode="on-drag"
          contentContainerStyle={{ paddingHorizontal: space(2), paddingTop: space(2), paddingBottom: space(6) + insets.bottom }}
          ListEmptyComponent={a.audit && query ? <Text style={{ color: color.sub, fontFamily: font.regular, ...type.body, paddingTop: space(4) }}>{S.hooks.none}</Text> : undefined}
        />
      )}
    </View>
  );
}
