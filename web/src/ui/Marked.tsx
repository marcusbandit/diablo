import { pieces } from "../lib/find";

/** Text with the searched words marked. */
export function Marked({ text, words }: { text: string; words: string[] }) {
  return (
    <>
      {pieces(text, words).map((p, i) => (p.hit ? <mark key={i}>{p.text}</mark> : p.text))}
    </>
  );
}
