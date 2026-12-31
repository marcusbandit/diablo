import { useState } from "react";
import { Text, View } from "react-native";

import type { Example } from "../practice";
import { S } from "../strings";
import { color, font, radius, space, type } from "../tokens";
import { Speaker, Stop } from "./Icon";
import { RubyText } from "./Markdown";
import { Tip } from "./Tip";

const T = S.practice;
const TALL = 48;

/** The hub's recordings on a screen, each known by its path: the one that plays, the one that just would not, and what a tap does. */
export type Clips = { playing: string | null; failed: string | null; play: (path: string) => void };

/** Play and Slower for a recording. The one that plays is filled, and a tap on it stops it. */
export function ClipButtons({ text, of: { audio, slow }, clips }: { text: string; of: { audio: string; slow: string }; clips: Clips }) {
  const fill = (path: string) => ({ pressed, hovered }: { pressed: boolean; hovered: boolean }) =>
    ({ height: TALL, minWidth: TALL, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: space(1.5), borderRadius: TALL / 2, backgroundColor: clips.playing === path ? color.text : pressed || hovered ? color.hisLine : color.press }) as const;
  const named = (path: string, label: string) => (clips.playing === path ? T.replayStop : label);
  return (
    <View style={{ flexDirection: "row", gap: space(1.5) }}>
      {audio ? (
        <Tip onPress={() => clips.play(audio)} label={named(audio, T.play(text))} tint={false} style={fill(audio)}>
          {clips.playing === audio ? <Stop ink={color.bg} /> : <Speaker ink={color.sub} />}
        </Tip>
      ) : null}
      {slow ? (
        <Tip onPress={() => clips.play(slow)} label={named(slow, T.playSlower(text))} tint={false} style={(at) => ({ ...fill(slow)(at), paddingHorizontal: space(3.5) })}>
          {clips.playing === slow ? <Stop ink={color.bg} /> : null}
          <Text style={{ color: clips.playing === slow ? color.bg : color.sub, fontFamily: font.medium, ...type.sub }}>{T.slower}</Text>
        </Tip>
      ) : null}
    </View>
  );
}

/** Whether one of a thing's recordings just would not play. */
export const wouldNot = ({ audio, slow }: { audio: string; slow: string }, clips: Clips | null) => clips?.failed != null && (clips.failed === audio || clips.failed === slow);

export const CouldNot = () => <Text accessibilityLiveRegion="polite" style={{ color: color.attention, fontFamily: font.regular, ...type.sub }}>{T.replayFailed}</Text>;

/** A sentence in the colours of its words, its English under it and its recordings beside that. covered holds the English back. */
function One({ x, clips, covered }: { x: Example; clips: Clips | null; covered: boolean }) {
  const said = clips && (x.audio || x.slow) ? clips : null;
  const english = covered ? "" : x.meaning;
  return (
    <View>
      <RubyText text={x.sentence} paint={x.paint} style={{ color: color.text, fontFamily: font.medium, fontSize: 18, lineHeight: 25 }} />
      {said || english ? (
        <View style={{ flexDirection: "row", alignItems: "center", gap: space(3) }}>
          <View style={{ flex: 1, minWidth: 0 }}>
            {wouldNot(x, clips) ? <CouldNot /> : english ? <Text style={{ color: color.sub, fontFamily: font.regular, ...type.body }}>{english}</Text> : null}
          </View>
          {said ? <ClipButtons text={x.sentence} of={x} clips={said} /> : null}
        </View>
      ) : null}
    </View>
  );
}

/** The sentences a word stands in. With few it shows that many, the others behind a tap. */
export function Examples({ list, clips, covered = false, few }: { list: Example[]; clips: Clips | null; covered?: boolean; few?: number }) {
  const [all, setAll] = useState(few == null);
  if (!list.length) return null;
  const shown = all ? list : list.slice(0, few);
  const more = list.length - shown.length;
  return (
    <View style={{ gap: space(3) }}>
      {shown.map((x) => (
        <One key={x.sentence} x={x} clips={clips} covered={covered} />
      ))}
      {more > 0 ? (
        <Tip
          onPress={() => setAll(true)}
          label={T.examples}
          tint={false}
          style={({ pressed, hovered }) => ({ alignSelf: "flex-start", minHeight: TALL, justifyContent: "center", paddingHorizontal: space(3.5), borderRadius: radius.control, backgroundColor: pressed || hovered ? color.hisLine : color.press })}
        >
          <Text style={{ color: color.text, fontFamily: font.medium, ...type.sub }}>{`${T.examples} +${more}`}</Text>
        </Tip>
      ) : null}
    </View>
  );
}
