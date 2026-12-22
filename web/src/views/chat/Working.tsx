import { clock } from "../../lib/format";
import { Markdown } from "../../ui/Markdown";
import { turnWords, workOf, type Turn } from "../turns";
import { useTurnText } from "../useTurns";
import { nameOf } from "./Quote";
import { Steps, WorkList } from "./Steps";

const SHOWN = 12;
/** A table's first line is only pipes until the line under it is there too. */
const TABLE_BEGUN = /(^|\n)\|[^\n]*(\n\|?[-:| ]*)?$/;

/** A reply on its way: what he is doing, or once he writes, his words in the place the stored reply takes. */
export function Working({ turn }: { turn: Turn }) {
  const text = useTurnText(turn.id);
  const work = workOf(turn.steps, turn.notes);
  return (
    <article className={`msg assistant live ${text ? "" : "working"} ${turn.persona === "milim" ? "milim" : ""}`}>
      <div className="gutter">
        {text ? <span className="who">{nameOf({ id: 0, role: "assistant", text: "", ts: 0, meta: { persona: turn.persona } })}</span> : null}
        <time>{clock(turn.since)}</time>
      </div>
      <div className="msgbody">
        {text ? (
          <>
            <Markdown source={text.replace(TABLE_BEGUN, "")} />
            <Steps steps={turn.steps} notes={turn.notes} />
          </>
        ) : (
          <div className="workcard" aria-live="polite">
            <div className="workhead">
              <span className="pulse" />
              <span>{turnWords(turn)}</span>
            </div>
            {work.length ? <WorkList className="worksteps" work={work.slice(-SHOWN)} now={turn.state === "doing"} /> : null}
          </div>
        )}
      </div>
    </article>
  );
}
