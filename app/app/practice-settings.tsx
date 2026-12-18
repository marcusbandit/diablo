import { router } from "expo-router";
import { useCallback, useEffect, useRef, useState } from "react";
import { Platform, Switch, Text, View } from "react-native";

import { readPractice } from "../src/practice";
import { roomTitle } from "../src/practiceLabels";
import { type PracticeSettings, readPracticeSettings, type SettingsChange, toggleKind, withChange } from "../src/practiceSettings";
import { S } from "../src/strings";
import { color, font, radius, space, type } from "../src/tokens";
import { Group, Line, SettingsPage } from "../src/ui/SettingsRows";
import { Tip } from "../src/ui/Tip";
import { engine, useEngine } from "../src/useEngine";

const T = S.practiceSettings;
// Only the browser's switch knows this one; without it the thumb is teal there.
const WEB_THUMB = Platform.OS === "web" ? { activeThumbColor: color.text } : null;
const back = () => (router.canGoBack() ? router.back() : router.replace("/practice"));

/** One choice among a few, as a pill: filled when it is the one picked. */
function Pill({ label, on, onPress, tip }: { label: string; on: boolean; onPress: () => void; tip?: string }) {
  return (
    <Tip
      onPress={onPress}
      selected={on}
      label={label}
      tip={tip}
      tint={false}
      style={({ pressed, hovered }) => ({
        minHeight: 40,
        minWidth: 44,
        alignItems: "center",
        justifyContent: "center",
        paddingHorizontal: space(3.5),
        borderRadius: radius.control,
        borderWidth: 1,
        borderColor: on ? color.text : hovered ? color.hisLine : color.line,
        backgroundColor: on ? color.text : pressed || hovered ? color.press : "transparent",
      })}
    >
      <Text numberOfLines={1} style={{ color: on ? color.bg : color.text, fontFamily: on ? font.heavy : font.medium, ...type.body }}>
        {label}
      </Text>
    </Tip>
  );
}

/** A setting whose choices sit under its name, in a card of their own. */
function Choices({ title, value, children }: { title: string; value?: string; children: React.ReactNode }) {
  return (
    <View style={{ gap: space(3), padding: space(4), borderRadius: radius.card, backgroundColor: color.raised }}>
      <View style={{ flexDirection: "row", alignItems: "baseline", justifyContent: "space-between", gap: space(3) }}>
        <Text style={{ color: color.text, fontFamily: font.regular, ...type.row }}>{title}</Text>
        {value ? <Text style={{ color: color.dim, fontFamily: font.regular, ...type.sub }}>{value}</Text> : null}
      </View>
      {children}
    </View>
  );
}

const Row = ({ children }: { children: React.ReactNode }) => <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(2) }}>{children}</View>;

/** Practice settings, reached from the practice room: the language, the level, how long a session is, which questions, and
 * where else practice shows. */
export default function PracticeSettingsPage() {
  const online = useEngine((s) => s.link === "online");
  const [now, setNow] = useState<PracticeSettings | null>(null);
  const [language, setLanguage] = useState("");
  const [failed, setFailed] = useState<"load" | "save" | null>(null);
  const turn = useRef(0);

  useEffect(() => {
    let live = true;
    void engine.practiceSettings().then((raw) => {
      if (!live) return;
      const got = readPracticeSettings(raw);
      setNow(got);
      setFailed(got ? null : "load");
    });
    void engine.practice().then((raw) => live && setLanguage(roomTitle(readPractice(raw)?.language ?? null)));
    return () => {
      live = false;
    };
  }, [online]);

  const change = useCallback(
    (what: SettingsChange) => {
      if (!now) return;
      const before = now;
      const mine = ++turn.current;
      setNow(withChange(now, what));
      setFailed(null);
      void engine.setPracticeSettings(what).then((raw) => {
        if (mine !== turn.current) return;
        const got = readPracticeSettings(raw);
        if (got) setNow(got);
        else {
          setNow(before);
          setFailed("save");
        }
      });
    },
    [now],
  );

  const name = now?.language.options.find((o) => o.value === now.language.value)?.name || language || S.rooms.practice;
  const sample = now ? now.level.samples[now.level.value] : "";
  return (
    <SettingsPage title={T.title} label={name} onBack={back}>
      {failed ? <Text style={{ color: color.attention, fontFamily: font.regular, ...type.body, paddingHorizontal: space(4) }}>{failed === "load" ? T.offline : T.saveFailed}</Text> : null}
      {now ? (
        <>
          {now.language.options.length > 1 ? (
            <Choices title={T.language}>
              <Row>
                {now.language.options.map((o) => (
                  <Pill key={o.value} label={o.name} on={o.value === now.language.value} onPress={() => change({ language: o.value })} />
                ))}
              </Row>
            </Choices>
          ) : null}
          <Choices title={T.level} value={T.levelOf(now.level.value, now.level.max)}>
            <Row>
              {Array.from({ length: now.level.max + 1 }, (_, n) => (
                <Pill key={n} label={String(n)} on={n === now.level.value} tip={now.level.samples[n]} onPress={() => change({ level: n })} />
              ))}
            </Row>
            {sample ? (
              <View style={{ paddingLeft: space(3), borderLeftWidth: 3, borderLeftColor: color.hisLine }}>
                <Text style={{ color: color.text, fontFamily: font.regular, ...type.chat }}>{sample}</Text>
              </View>
            ) : null}
          </Choices>
          {now.length.options.length ? (
            <Choices title={T.length}>
              <Row>
                {now.length.options.map((n) => (
                  <Pill key={n} label={n ? String(n) : T.lengthOf(0)} tip={T.lengthOf(n)} on={n === now.length.value} onPress={() => change({ length: n })} />
                ))}
              </Row>
            </Choices>
          ) : null}
          {now.kinds.options.length ? (
            <Choices title={T.kinds}>
              <Row>
                {now.kinds.options.map((k) => (
                  <Pill
                    key={k.value}
                    label={k.name}
                    on={now.kinds.value.includes(k.value)}
                    onPress={() => change({ kinds: toggleKind(now.kinds.value, k.value, now.kinds.options.map((o) => o.value)) })}
                  />
                ))}
              </Row>
            </Choices>
          ) : null}
          <Group>
            <Line
              label={T.coach}
              right={<Switch value={now.coach} onValueChange={(on) => change({ coach: on })} trackColor={{ false: color.press, true: color.dim }} thumbColor={now.coach ? color.text : color.sub} {...WEB_THUMB} accessibilityLabel={T.coach} />}
              onPress={() => change({ coach: !now.coach })}
            />
            <Line
              label={T.mix(name)}
              right={<Switch value={now.mix} onValueChange={(on) => change({ mix: on })} trackColor={{ false: color.press, true: color.dim }} thumbColor={now.mix ? color.text : color.sub} {...WEB_THUMB} accessibilityLabel={T.mix(name)} />}
              onPress={() => change({ mix: !now.mix })}
            />
          </Group>
        </>
      ) : null}
    </SettingsPage>
  );
}
