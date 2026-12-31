import type { Paint } from "@diablo/hub";

/** A stretch of a text in one colour, with its reading when it is a kanji the hub read. */
export type Piece = { text: string; ruby: string; colour: string };

/** Cuts a text where the hub's readings and colours begin and end. A kanji that is only partly in a word takes that word's colour. */
export function painted(text: string, paint: Paint | null | undefined): Piece[] {
  const out: Piece[] = [];
  const marks = paint?.marks ?? [];
  const add = (from: number, to: number) => {
    while (from < to) {
      const mark = marks.find((one) => one[1] > from);
      const inside = mark && mark[0] <= from ? mark : null;
      const end = Math.min(to, inside ? inside[1] : (mark?.[0] ?? to));
      out.push({ text: text.slice(from, end), ruby: "", colour: inside?.[2] ?? "" });
      from = end;
    }
  };
  let at = 0;
  for (const [base, ruby] of paint?.ruby ?? []) {
    const start = text.indexOf(base, at);
    if (!base || start < 0) continue;
    add(at, start);
    at = start + base.length;
    out.push({ text: base, ruby, colour: marks.find((one) => one[0] < at && start < one[1])?.[2] ?? "" });
  }
  add(at, text.length);
  return out;
}
