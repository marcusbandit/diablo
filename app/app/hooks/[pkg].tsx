import { router, useLocalSearchParams } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useEffect, useState } from "react";
import { Pressable, ScrollView, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import type { AppHooks, Component } from "../../modules/diablo-phone";
import { useAsks } from "../../src/answers";
import { doing } from "../../src/engine/derive";
import { MAIN } from "../../src/engine/engine";
import { actionId, actionIntent, addPrompt, appFile, componentId, componentIntent, shortcutId, shortcutIntent, shortName, uris, type HookIntent, type HookKind } from "../../src/hooks";
import { useSplit } from "../../src/layout";
import { mood } from "../../src/mood";
import { MoodBlock } from "../../src/MoodBlock";
import { S } from "../../src/strings";
import { color, font, radius, space, state, type } from "../../src/tokens";
import { audits, useAudit } from "../../src/useAudit";
import { engine, useEngine } from "../../src/useEngine";
import { hookNames, useHookNames } from "../../src/useHookNames";
import { recipes, useRecipes } from "../../src/useRecipes";
import { HookRow, type HookAction } from "../../src/ui/HookRow";
import { cause } from "../../src/engine/hubload";

const back = () => (router.canGoBack() ? router.back() : router.replace("/hooks"));
const GREEN = { fill: state.speaking, ink: "#0c1f15" };

type Send = "idle" | "sending" | "sent" | "failed";

const NONE: Record<string, string> = {};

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

type Act = (id: string, title: string, intent: HookIntent | null) => HookAction | null;

function ComponentCard({ c, kind, pkg, first, named, act }: { c: Component; kind: HookKind; pkg: string; first: boolean; named: Record<string, string>; act: Act }) {
  const id = componentId(kind, c);
  const raw = shortName(c.name, pkg);
  const permissions = [c.permission, c.read_permission, c.write_permission].filter((p, i, all): p is string => !!p && all.indexOf(p) === i);
  const has = (kind === "provider" && !!c.authority) || c.filters.length > 0 || permissions.length > 0;
  const detail = has ? (
    <View style={{ gap: space(1) }}>
      {kind === "provider" && c.authority ? <Line text={`content://${c.authority}`} /> : null}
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
      {permissions.map((p) => (
        <Text key={p} selectable style={{ color: color.attention, fontFamily: font.regular, ...type.small }}>
          {S.hooks.needs(p)}
        </Text>
      ))}
    </View>
  ) : null;
  return <HookRow plain={named[id]} raw={raw} first={first} detail={detail} action={act(id, named[id] ?? raw, componentIntent(kind, c, pkg))} />;
}

/** One app's hooks in full, and the button that asks Diablo to add the app. */
export default function AppHooksPage() {
  const insets = useSafeAreaInsets();
  const split = useSplit();
  const { pkg } = useLocalSearchParams<{ pkg: string }>();
  const a = useAudit();
  const s = useEngine((x) => x);
  const asks = useAsks();
  const m = mood(doing(s, false), asks.length, s.link, cause(s.hubWatch, Date.now()));
  const [send, setSend] = useState<Send>("idle");
  const names = useHookNames();
  const added = useRecipes()[pkg ?? ""] ?? NONE;
  const [phase, setPhase] = useState<Record<string, "busy" | "failed">>({});

  useEffect(() => {
    void audits.load();
    void recipes.load();
  }, []);

  const act: Act = (id, title, intent) => {
    if (!intent || !pkg) return null;
    const isAdded = !!added[id];
    return {
      added: isAdded,
      phase: phase[id] ?? "idle",
      toggle: () => {
        if (phase[id] === "busy") return;
        setPhase((p) => ({ ...p, [id]: "busy" }));
        void (isAdded ? recipes.remove(pkg, id) : recipes.add(pkg, id, title, intent)).then((ok) =>
          setPhase(({ [id]: _, ...rest }) => (ok ? rest : { ...rest, [id]: "failed" })),
        );
      },
    };
  };

  const app: AppHooks | undefined = a.audit?.apps.find((x) => x.package === pkg);
  const named = (app && names[app.package]) || NONE;

  useEffect(() => {
    if (app) void hookNames.name(app);
  }, [app]);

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
              <ComponentCard key={c.name} c={c} kind="activity" pkg={app.package} first={i === 0} named={named} act={act} />
            ))}
          </Section>
          <Section kind="service" count={app.services.length}>
            {app.services.map((c, i) => (
              <ComponentCard key={c.name} c={c} kind="service" pkg={app.package} first={i === 0} named={named} act={act} />
            ))}
          </Section>
          <Section kind="receiver" count={app.receivers.length}>
            {app.receivers.map((c, i) => (
              <ComponentCard key={c.name} c={c} kind="receiver" pkg={app.package} first={i === 0} named={named} act={act} />
            ))}
          </Section>
          <Section kind="provider" count={app.providers.length}>
            {app.providers.map((c, i) => (
              <ComponentCard key={c.name} c={c} kind="provider" pkg={app.package} first={i === 0} named={named} act={act} />
            ))}
          </Section>
          <Section kind="shortcut" count={app.shortcuts.length}>
            {app.shortcuts.map((x, i) => {
              const id = shortcutId(x, i);
              const raw = x.long_label ?? x.label ?? x.id ?? "?";
              const lines = x.intents.flatMap((it) => [it.action, it.data, it.class ?? it.package].filter((v): v is string => !!v));
              const detail = lines.length ? (
                <View style={{ gap: space(1) }}>
                  {lines.map((v, k) => (
                    <Line key={`${k}${v}`} text={v} />
                  ))}
                </View>
              ) : null;
              return <HookRow key={`${x.id}-${i}`} plain={named[id]} raw={raw} first={i === 0} detail={detail} action={act(id, named[id] ?? raw, shortcutIntent(x, app.package))} />;
            })}
          </Section>
          <Section kind="action" count={app.capabilities.length}>
            {app.capabilities.map((c, i) => {
              const id = actionId(c, i);
              const raw = c.name ?? "?";
              const rows = c.intents.flatMap((it) => [
                ...[it.action, it.url_template ?? it.data, it.class ?? it.package].filter((v): v is string => !!v).map((v) => ({ text: v, tone: state.listening })),
                ...(it.parameters ?? []).map((p) => ({ text: `${p.name ?? "?"} = {${p.key ?? "?"}}`, tone: color.sub })),
              ]);
              const detail = rows.length ? (
                <View style={{ gap: space(1) }}>
                  {rows.map((r, k) => (
                    <Line key={`${k}${r.text}`} text={r.text} tone={r.tone} />
                  ))}
                </View>
              ) : null;
              return <HookRow key={`${c.name}-${i}`} plain={named[id]} raw={raw} first={i === 0} detail={detail} action={act(id, named[id] ?? raw, actionIntent(c, app.package))} />;
            })}
          </Section>
        </ScrollView>
      ) : null}
    </View>
  );
}
