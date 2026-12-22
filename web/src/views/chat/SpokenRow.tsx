import { clock } from "../../lib/format";
import type { Spoken } from "../../lib/messages";

/** What he is saying at his desk right now. */
export function SpokenRow({ line }: { line: Spoken }) {
  return (
    <article className="msg user">
      <span className="gutter">
        <span className="who">You</span>
        {clock(line.ts)}
      </span>
      <div className="msgbody">
        <div className="you">{line.text}</div>
      </div>
    </article>
  );
}
