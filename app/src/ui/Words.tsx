import { createContext, useContext, useMemo } from "react";
import { type GestureResponderEvent, Platform, Text, type TextStyle } from "react-native";

import type { Piece } from "../furigana";
import { type Cut, splitPieces } from "../lookup";
import type { Colour } from "../paint";
import { colourOfCut } from "../practiceWords";
import { color, learned } from "../tokens";
import { useWordColours } from "../usePracticeWords";
import { popup } from "../useWords";
import { Ruby } from "./Ruby";
import { Runs } from "./Runs";

const NONE = new Map<string, Colour>();
const DOT: Record<Colour, string> = { ...learned, new: color.dim };
/** One of his learned words marked in a text: underlined in its colour. Android draws an underline only in the text's own
 * colour, so there the word gets a faint wash of its colour in place of the line. */
const marked = (colour: Colour): TextStyle =>
  Platform.OS === "android" ? { backgroundColor: `${DOT[colour]}2e` } : { textDecorationLine: "underline", textDecorationColor: DOT[colour], textDecorationStyle: "solid" };

/** The pieces of a text, those of a practice word in the ink of its colour. */
export function Pieces({ pieces, style, onPress }: { pieces: Piece[]; style: TextStyle; onPress?: (e: GestureResponderEvent) => void }) {
  return (
    <>
      {pieces.map((p, k) => ("base" in p ? <Ruby key={k} {...p} style={style} onPress={onPress} /> : <Runs key={k} runs={[p]} />))}
    </>
  );
}

/** Text a person is selecting is not a tap: a click that ends a drag over words must not open one. */
const selecting = () => Platform.OS === "web" && typeof window !== "undefined" && !!window.getSelection?.()?.toString();

function Word({ cut, pieces, style, colour }: { cut: Cut; pieces: Piece[]; style: TextStyle; colour: Colour | null }) {
  const open = (e: GestureResponderEvent) => {
    if (selecting()) return;
    const n = e.nativeEvent;
    popup.open(cut, { x: n.pageX ?? n.locationX ?? 0, y: n.pageY ?? n.locationY ?? 0 });
  };
  return (
    <Text onPress={open} suppressHighlighting style={colour ? marked(colour) : undefined}>
      <Pieces pieces={pieces} style={style} onPress={Platform.OS === "web" ? undefined : open} />
    </Text>
  );
}

/** Whether his learned words are marked in their colour here: everywhere but the practice room, whose own cards say it. */
export const MarkWords = createContext(true);

/** The pieces of a text, with each word that can be opened a tap target. Without the words it is the pieces. painted says the hub gave
 * the text its colours, so his list adds none. */
export function Parts({ pieces, cuts, painted, style }: { pieces: Piece[]; cuts: Cut[] | null; painted?: boolean; style: TextStyle }) {
  const groups = useMemo(() => splitPieces(pieces, cuts), [pieces, cuts]);
  const mark = useContext(MarkWords);
  const all = useWordColours();
  const colours = mark && !painted ? all : NONE;
  return (
    <>
      {groups.map((g, i) =>
        g.cut ? <Word key={i} cut={g.cut} pieces={g.pieces} style={style} colour={g.cut.kind === "word" ? colourOfCut(colours, g.cut) : null} /> : <Pieces key={i} pieces={g.pieces} style={style} />,
      )}
    </>
  );
}
