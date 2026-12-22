import { Fragment } from "react";
import { day, fullDate, sameDay } from "../../lib/format";
import type { Row } from "../../lib/versions";
import { WORDS } from "../../lib/words";
import type { OnMessage } from "./Actions";
import { Entry } from "./Entry";

/** The stored messages with a line between days, and one above what is new to him. */
export function Rows({ rows, busy, on, newFrom }: { rows: Row[]; busy: boolean; on: OnMessage; newFrom: number | null }) {
  return rows.map((row, i) => {
    const prev = rows[i - 1];
    return (
      <Fragment key={row.root}>
        {!prev || !sameDay(prev.ts, row.ts) ? (
          <div className="daysep">
            <span title={fullDate(row.ts)}>{day(row.ts)}</span>
          </div>
        ) : null}
        {row.root === newFrom ? (
          <div className="newsep">
            <span>{WORDS.notifications.new_line}</span>
          </div>
        ) : null}
        <Entry row={row} busy={busy} on={on} />
      </Fragment>
    );
  });
}
