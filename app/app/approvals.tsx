import { router, useFocusEffect } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { Fragment, useCallback, useState } from "react";
import { ScrollView, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useAsks } from "../src/answers";
import { doing } from "../src/engine/derive";
import type { ApprovalRule } from "../src/engine/wire";
import { mood } from "../src/mood";
import { MoodBlock } from "../src/MoodBlock";
import { S } from "../src/strings";
import { color, font, space, type } from "../src/tokens";
import { Chip } from "../src/ui/Ask";
import { engine, useEngine } from "../src/useEngine";
import { cause } from "../src/engine/hubload";

const back = () => (router.canGoBack() ? router.back() : router.replace("/"));

function Hairline() {
  return <View style={{ height: 1, backgroundColor: color.line }} />;
}

/** One standing yes: what it lets the hub approve, since when and how often, and Revoke. */
function Rule({ rule, busy, error, onRevoke }: { rule: ApprovalRule; busy: boolean; error?: string; onRevoke: () => void }) {
  const facts = [S.rules.since(rule.since), rule.uses ? S.rules.used(rule.uses) : ""].filter(Boolean).join(" · ");
  return (
    <View style={{ gap: space(1.5) }}>
      <View style={{ flexDirection: "row", alignItems: "flex-start", gap: space(3) }}>
        <View style={{ flex: 1, minWidth: 0, gap: space(1) }}>
          <Text style={{ color: color.text, fontFamily: font.medium, fontSize: 16, lineHeight: 21 }}>{rule.label}</Text>
          <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub }}>{facts}</Text>
        </View>
        <Chip label={S.rules.revoke} disabled={busy} onPress={onRevoke} />
      </View>
      {error ? <Text style={{ color: color.attention, fontFamily: font.regular, ...type.sub }}>{error}</Text> : null}
    </View>
  );
}

/**
 * Every standing approval the hub keeps: what he said Always to, each with Revoke. The hub owns
 * the list and its words; the page draws them. A rule leaves the list once the hub has revoked
 * it; if the hub refuses, the reason shows under it.
 */
export default function Approvals() {
  const insets = useSafeAreaInsets();
  const s = useEngine((x) => x);
  const asks = useAsks();
  const m = mood(doing(s, false), asks.length, s.link, cause(s.hubWatch, Date.now()));
  const [rules, setRules] = useState<ApprovalRule[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState<ReadonlySet<number>>(new Set());
  const [errors, setErrors] = useState<Record<number, string>>({});

  useFocusEffect(
    useCallback(() => {
      let live = true;
      void engine.rules().then((r) => {
        if (!live) return;
        setRules(r);
        setFailed(r == null);
      });
      return () => {
        live = false;
      };
    }, [s.link]),
  );

  const revoke = async (rule: ApprovalRule) => {
    setBusy((b) => new Set(b).add(rule.id));
    setErrors(({ [rule.id]: _, ...rest }) => rest);
    const error = await engine.revokeRule(rule.id);
    setBusy((b) => {
      const next = new Set(b);
      next.delete(rule.id);
      return next;
    });
    if (error) {
      setErrors((e) => ({ ...e, [rule.id]: error }));
      return;
    }
    setRules((list) => (list ?? []).filter((r) => r.id !== rule.id));
  };

  return (
    <View style={{ flex: 1, backgroundColor: color.bg }}>
      <StatusBar style={m.fill === color.attention ? "dark" : "light"} />
      <MoodBlock mood={{ ...m, headline: S.rules.title }} label={S.rules.label} height={118} inset={insets.top} onBack={back} backLabel={S.back} />
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: space(3.5), paddingTop: space(5), paddingBottom: space(4) + insets.bottom, gap: space(4) }}>
        {rules == null ? (
          failed || s.link !== "online" ? <Text style={{ color: color.sub, fontFamily: font.regular, ...type.body }}>{S.rules.offline}</Text> : null
        ) : rules.length ? (
          rules.map((r, i) => (
            <Fragment key={r.id}>
              {i ? <Hairline /> : null}
              <Rule rule={r} busy={busy.has(r.id)} error={errors[r.id]} onRevoke={() => void revoke(r)} />
            </Fragment>
          ))
        ) : (
          <Text style={{ color: color.sub, fontFamily: font.regular, ...type.body }}>{S.rules.none}</Text>
        )}
      </ScrollView>
    </View>
  );
}
