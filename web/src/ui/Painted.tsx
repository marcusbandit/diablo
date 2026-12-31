import type { Paint } from "@diablo/hub";
import { painted } from "../lib/paint";

/** A Japanese text with its furigana, every word in the colour he has it. */
export function Painted({ text, paint }: { text: string; paint?: Paint | null }) {
  return (
    <span lang="ja">
      {painted(text, paint).map((one, at) => {
        const ink = one.colour ? `learned-${one.colour}` : undefined;
        return one.ruby ? (
          <ruby key={at} className={ink}>
            {one.text}
            <rp>(</rp>
            <rt>{one.ruby}</rt>
            <rp>)</rp>
          </ruby>
        ) : (
          <span key={at} className={ink}>{one.text}</span>
        );
      })}
    </span>
  );
}
