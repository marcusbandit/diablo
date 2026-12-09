import { router, useLocalSearchParams } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { Fragment, useEffect, useState } from "react";
import { Pressable, ScrollView, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import type { AppHooks, Component } from "../../modules/diablo-phone";
import { useAsks } from "../../src/answers";
import { doing } from "../../src/engine/derive";
import { MAIN } from "../../src/engine/engine";
import { addPrompt, appFile, shortName, uris, type HookKind } from "../../src/hooks";
import { useSplit } from "../../src/layout";
import { mood } from "../../src/mood";
import { MoodBlock } from "../../src/MoodBlock";
import { S } from "../../src/strings";
import { color, font, radius, space, state, type } from "../../src/tokens";
import { audits, useAudit } from "../../src/useAudit";
import { engine, useEngine } from "../../src/useEngine";

const back = () => (router.canGoBack() ? router.back() : router.replace("/hooks"));
const GREEN = { fill: state.speaking, ink: "#0c1f15" };

type Send = "idle" | "sending" | "sent" | "failed";

function Section({ kind, children, count }: { kind: HookKind; count: number; children: React.ReactNode }) {
  if (!count) return null;
  return (
    <View style={{ gap: space(2) }}>
      <Text style={{ color: color.sub, fontFamily: font.medium, ...type.sub, paddingHorizontal: space(1) }}>{`${S.hooks.kinds[kind]} · ${count}`}</Text>
      <View style={{ backgroundColor: color.raised, borderRadius: radius.card, overflow: "hidden" }}>{children}</View>
    </View>
  );
}

function Line({ text, tone = color.sub }: { text: string; tone?: string }) {
  return (
    <Text selectable style={{ color: tone, fontFamily: font.regular, ...type.sub }}>
      {text}
    </Text>
  );
}

function ComponentCard({ c, pkg, first, provider }: { c: Component; pkg: string; first: boolean; provider?: boolean }) {
  return (
    <View style={{ paddingHorizontal: space(4), paddingVertical: space(3), gap: space(1), borderTopWidth: first ? 0 : 1, borderTopColor: color.line }}>
      <Text selectable style={{ color: color.text, fontFamily: font.regular, ...type.body }}>
        {shortName(c.name, pkg)}
      </Text>
      {provider && c.authority ? <Line text={`content://${c.authority}`} /> : null}
      {c.filters.map((f, i) => (
        <View key={i} style={{ gap: space(0.5), paddingTop: space(1) }}>
          {f.actions.map((x) => (
            <Line key={`a${x}`} text={x} tone={color.text} />
          ))}
          {f.categories.map((x) => (
            <Line key={`c${x}`} text={x} />
          ))}
          {uris(f).map((x) => (
            <Line key={`d${x}`} text={x} tone={state.listening} />
          ))}
        </View>
      ))}
      {[c.permission, c.read_permission, c.write_permission]
        .filter((p, i, all): p is string => !!p && all.indexOf(p) === i)
        .map((p) => (
          <Text key={p} style={{ color: color.attention, fontFamily: font.regular, ...type.small }}>
            {S.hooks.needs(p)}
          </Text>
        ))}
    </View>
  );
}

/** One app's hooks in full, and the button that asks Diablo to add the app. */
export default function AppHooksPage() {
  const insets = useSafeAreaInsets();
  const split = useSplit();
  const { pkg } = useLocalSearchParams<{ pkg: string }>();
  const a = useAudit();
  const s = useEngine((x) => x);
  const asks = useAsks();
  const m = mood(doing(s, false), asks.length, s.link);
  const [send, setSend] = useState<Send>("idle");

  useEffect(() => {
    void audits.load();
  }, []);

  const app: AppHooks | undefined = a.audit?.apps.find((x) => x.package === pkg);

  const add = async () => {
    if (!a.audit || !app || send === "sending") return;
    setSend("sending");
    try {
      const file = appFile(a.audit, app);
      const attached = await engine.upload(file.name, "application/json", file.text);
      await engine.send(addPrompt(app), MAIN, undefined, [attached]);
      setSend("sent");
      if (!split) router.dismissTo("/");
    } catch {
      setSend("failed");
    }
  };

  const label = { idle: S.hooks.add, sending: S.hooks.adding, sent: S.hooks.added, failed: S.hooks.addFailed }[send];
  const meta = app ? [app.version ? S.hooks.version(app.version) : null, app.system ? S.hooks.system : null].filter(Boolean).join(" · ") : "";

  return (
    <View style={{ flex: 1, backgroundColor: color.bg }}>
      <StatusBar style={m.fill === color.attention ? "dark" : "light"} />
      <MoodBlock mood={{ ...m, headline: app?.label ?? pkg ?? "" }} label={pkg ?? S.hooks.title} height={118} inset={insets.top} onBack={back} backLabel={S.back} />
      {app ? (
        <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: space(3.5), paddingBottom: space(6) + insets.bottom, gap: space(5) }}>
          <View style={{ gap: space(2) }}>
            {meta ? <Text style={{ color: color.sub, fontFamily: font.regular, ...type.sub }}>{meta}</Text> : null}
            <Pressable
              onPress={() => void add()}
              disabled={send === "sending" || send === "sent"}
              accessibilityRole="button"
              style={({ pressed }) => ({ backgroundColor: send === "failed" ? color.attention : GREEN.fill, borderRadius: radius.field, paddingVertical: space(3), alignItems: "center", opacity: pressed || send === "sending" ? 0.85 : 1 })}
            >
              <Text style={{ color: send === "failed" ? color.attentionInk : GREEN.ink, fontFamily: font.heavy, ...type.body }}>{label}</Text>
            </Pressable>
          </View>
          <Section kind="activity" count={app.activities.length}>
            {app.activities.map((c, i) => (
              <ComponentCard key={c.name} c={c} pkg={app.package} first={i === 0} />
            ))}
          </Section>
          <Section kind="service" count={app.services.length}>
            {app.services.map((c, i) => (
              <ComponentCard key={c.name} c={c} pkg={app.package} first={i === 0} />
            ))}
          </Section>
          <Section kind="receiver" count={app.receivers.length}>
            {app.receivers.map((c, i) => (
              <ComponentCard key={c.name} c={c} pkg={app.package} first={i === 0} />
            ))}
          </Section>
          <Section kind="provider" count={app.providers.length}>
            {app.providers.map((c, i) => (
              <ComponentCard key={c.name} c={c} pkg={app.package} first={i === 0} provider />
            ))}
          </Section>
          <Section kind="shortcut" count={app.shortcuts.length}>
            {app.shortcuts.map((x, i) => (
              <View key={`${x.id}-${i}`} style={{ paddingHorizontal: space(4), paddingVertical: space(3), gap: space(1), borderTopWidth: i ? 1 : 0, borderTopColor: color.line }}>
                <Text selectable style={{ color: color.text, fontFamily: font.regular, ...type.body }}>
                  {x.long_label ?? x.label ?? x.id}
                </Text>
                {x.intents.map((it, j) => (
                  <Fragment key={j}>
                    {[it.action, it.data, it.class ?? it.package].filter((v): v is string => !!v).map((v) => (
                      <Line key={v} text={v} />
                    ))}
                  </Fragment>
                ))}
              </View>
            ))}
          </Section>
          <Section kind="action" count={app.capabilities.length}>
            {app.capabilities.map((c, i) => (
              <View key={`${c.name}-${i}`} style={{ paddingHorizontal: space(4), paddingVertical: space(3), gap: space(1), borderTopWidth: i ? 1 : 0, borderTopColor: color.line }}>
                <Text selectable style={{ color: color.text, fontFamily: font.regular, ...type.body }}>
                  {c.name}
                </Text>
                {c.intents.map((it, j) => (
                  <Fragment key={j}>
                    {[it.action, it.url_template ?? it.data, it.class ?? it.package].filter((v): v is string => !!v).map((v) => (
                      <Line key={v} text={v} tone={state.listening} />
                    ))}
                    {(it.parameters ?? []).map((p, k) => (
                      <Line key={`p${k}`} text={`${p.name ?? "?"} = {${p.key ?? "?"}}`} />
                    ))}
                  </Fragment>
                ))}
              </View>
            ))}
          </Section>
        </ScrollView>
      ) : null}
    </View>
  );
}
