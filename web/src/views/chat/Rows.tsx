import { Fragment } from "react";
import { day, fullDate, sameDay } from "../../lib/format";
import type { Row } from "../../lib/versions";
import type { OnMessage } from "./Actions";
import { Entry } from "./Entry";

/** The stored messages with a line between days. */
export function Rows({ rows, busy, on }: { rows: Row[]; busy: boolean; on: OnMessage }) {
  return rows.map((row, i) => {
    const m = row.message;
    const prev = rows[i - 1]?.message;
    return (
      <Fragment key={row.root}>
        {!prev || !sameDay(prev.ts, m.ts) ? (
          <div className="daysep">
            <span title={fullDate(m.ts)}>{day(m.ts)}</span>
          </div>
        ) : null}
        <Entry row={row} busy={busy} on={on} />
      </Fragment>
    );
  });
}
