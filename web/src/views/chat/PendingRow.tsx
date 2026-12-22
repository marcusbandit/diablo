import type { UploadedFile } from "@diablo/hub";
import { clock } from "../../lib/format";
import { Icon } from "../../ui/Icon";
import { SentFiles } from "../attach/Sent";

/** A line of his that the hub has not stored yet. */
export type Pending = { clientId: string; text: string; ts: number; state: "sending" | "failed"; error?: string; attachments?: UploadedFile[] };

export function PendingRow({ line, onRetry, onDrop }: { line: Pending; onRetry: () => void; onDrop: () => void }) {
  return (
    <article className={`msg user pending ${line.state}`}>
      <span className="gutter">
        <span className="who">You</span>
        {clock(line.ts)}
      </span>
      <div className="msgbody">
        <div className="you">{line.text}</div>
        <SentFiles files={line.attachments ?? []} />
        {line.state === "failed" ? (
          <div className="sendfail">
            <span>{line.error}</span>
            <button type="button" className="button small" onClick={onRetry}>
              <Icon name="retry" size={14} /> Send again
            </button>
            <button type="button" className="ghost small" onClick={onDrop}>
              Drop
            </button>
          </div>
        ) : null}
      </div>
    </article>
  );
}
