import { clock } from "../../lib/format";
import type { Outgoing } from "../../lib/outbox";
import { Icon } from "../../ui/Icon";
import { SentFiles } from "../attach/Sent";
import { WORDS } from "./words";

/** A line of his that the hub has not answered yet and does not show. */
export function PendingRow({ line, onRetry, onDrop }: { line: Pick<Outgoing, "text" | "ts" | "state" | "error" | "files">; onRetry: () => void; onDrop: () => void }) {
  const failed = line.state === "failed";
  return (
    <article className={`msg user pending ${line.state}`}>
      <span className="gutter">
        <span className="who">You</span>
        {clock(line.ts)}
      </span>
      <div className="msgbody">
        <div className="you">{line.text}</div>
        <SentFiles files={line.files ?? []} />
        {failed ? (
          <div className="sendfail" role="status">
            <span title={line.error}>{line.error === "restarted" ? WORDS.restarted : WORDS.notSent}</span>
            <button type="button" className="button small" onClick={onRetry}>
              <Icon name="retry" size={14} /> {WORDS.retry}
            </button>
            <button type="button" className="ghost small" onClick={onDrop}>
              {WORDS.drop}
            </button>
          </div>
        ) : null}
      </div>
    </article>
  );
}
